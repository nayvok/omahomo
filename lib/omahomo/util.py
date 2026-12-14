import base64
import ipaddress
import json
import os
import re
import signal
import stat
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any


class CommandError(RuntimeError):
    def __init__(self, argv, code, stdout="", stderr=""):
        self.argv = list(argv)
        self.code = code
        self.stdout = stdout
        self.stderr = stderr
        super().__init__("command failed (%s): %s" % (code, " ".join(map(str, argv))))


MAX_STDOUT_BYTES = 1024 * 1024
MAX_STDERR_BYTES = 256 * 1024
READ_CHUNK = 65536


class _Completed:
    __slots__ = ("returncode", "stdout", "stderr")

    def __init__(self, returncode, stdout, stderr):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _read_bounded(stream, limit, sink, overflow):
    """Drain a pipe into ``sink`` and stop at ``limit`` bytes."""
    try:
        while True:
            chunk = stream.read(READ_CHUNK)
            if not chunk:
                break
            if len(sink) + len(chunk) > limit:
                overflow.set()
                break
            sink.extend(chunk)
    except (OSError, ValueError):
        pass
    finally:
        try:
            stream.close()
        except (OSError, ValueError):
            pass


def _write_input(stream, data):
    try:
        stream.write(data)
        stream.flush()
        stream.close()
    except (OSError, ValueError):
        pass


def run(argv, timeout=15, input_text=None, env=None, check=False):
    """Run a child process with a byte cap on both output streams.

    A producer (mihomo -t, journalctl, a systemctl unit dump) is read
    incrementally, so an unexpectedly large document is never buffered whole.
    On overflow or timeout the whole process group is killed and the call
    fails closed instead of returning a partial result.
    """
    argv = [str(a) for a in argv]
    stdin_data = None
    if input_text is not None:
        stdin_data = (input_text if isinstance(input_text, bytes) else str(input_text).encode("utf-8"))
    try:
        proc = subprocess.Popen(
            argv,
            stdin=subprocess.PIPE if stdin_data is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            start_new_session=True,
        )
    except OSError as exc:
        raise CommandError(argv, -1, "", str(exc)) from exc

    out = bytearray()
    err = bytearray()
    overflow = threading.Event()
    threads = [
        threading.Thread(target=_read_bounded, args=(proc.stdout, MAX_STDOUT_BYTES, out, overflow), daemon=True),
        threading.Thread(target=_read_bounded, args=(proc.stderr, MAX_STDERR_BYTES, err, overflow), daemon=True),
    ]
    if stdin_data is not None:
        threads.append(threading.Thread(target=_write_input, args=(proc.stdin, stdin_data), daemon=True))
    for thread in threads:
        thread.start()

    deadline = time.monotonic() + max(0.1, float(timeout))
    timed_out = False
    while proc.poll() is None:
        if overflow.is_set():
            break
        if time.monotonic() >= deadline:
            timed_out = True
            break
        time.sleep(0.02)
    if proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            try:
                proc.kill()
            except OSError:
                pass
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass
    for thread in threads:
        thread.join(timeout=2)

    if timed_out:
        raise CommandError(argv, -1, "", "timed out")
    if overflow.is_set():
        raise CommandError(argv, -1, "", "output exceeded limit")
    stdout = out.decode("utf-8", "replace")
    stderr = err.decode("utf-8", "replace")
    if check and proc.returncode != 0:
        raise CommandError(argv, proc.returncode, stdout, stderr)
    return _Completed(proc.returncode, stdout, stderr)


def run_ok(argv, timeout=15, input_text=None, env=None):
    proc = run(argv, timeout=timeout, input_text=input_text, env=env)
    return proc.returncode == 0, (proc.stdout or "").strip(), (proc.stderr or "").strip()


def which(name):
    return shutil_which(name)


def shutil_which(name):
    path = os.environ.get("PATH") or "/usr/local/bin:/usr/bin:/bin"
    for part in path.split(os.pathsep):
        if not part:
            continue
        candidate = Path(part) / name
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def atomic_write(path: Path, text: str, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.parent.chmod(0o700)
    except OSError:
        pass
    fd, tmp_name = tempfile.mkstemp(prefix="." + path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_name, mode)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise



def is_local_host(host):
    """Whether a URL hostname resolves to a local or otherwise reserved name."""
    value = str(host or "").strip().rstrip(".").lower()
    if not value:
        return True
    if "%" in value:
        # IPv6 zone IDs (fe80::1%eth0) are not part of the address itself.
        value = value.split("%", 1)[0]
    if value.endswith((".localhost", ".local", ".internal", ".home.arpa")):
        return True
    if value == "localhost" or value == "home.arpa":
        return True
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        if re.fullmatch(r"(?:0x[0-9a-f]+|[0-9]+)(?:\.[0-9]+)*", value, re.IGNORECASE):
            return True
        return False
    return any(
        (
            # ``is_private`` misses shared address space such as 100.64/10
            # on newer Python versions; ``not is_global`` also covers it and
            # every other special-use range that is not reachable publicly.
            not address.is_global,
            address.is_private,
            address.is_loopback,
            address.is_link_local,
            address.is_reserved,
            address.is_multicast,
            address.is_unspecified,
        )
    )


def read_text(path: Path, limit: int | None = None) -> str:
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        if limit is None:
            return handle.read()
        return handle.read(limit)


def read_private_text(path: Path, limit: int) -> str:
    """Read a plugin-owned file without following a planted symlink.

    The plugin's state and profile cache live in a 0700 directory, but another
    process running as the same user can still replace an entry. Open once with
    O_NOFOLLOW, reject anything that is not a regular file owned by this user,
    and read at most ``limit + 1`` bytes from that descriptor.
    """
    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(str(path), flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid():
            raise OSError("refusing to read a non-regular or foreign file")
        if info.st_size > limit:
            raise OSError("file is larger than the limit")
        os.set_blocking(fd, True)
        data = os.read(fd, limit + 1)
        if len(data) > limit:
            raise OSError("file is larger than the limit")
        return data.decode("utf-8", "replace")
    finally:
        os.close(fd)


def load_json(path: Path, fallback=None, private=False, limit=1024 * 1024):
    try:
        if private:
            raw = read_private_text(path, limit)
            return json.loads(raw)
        with open(path, "r", encoding="utf-8") as handle:
            value = json.load(handle)
        return value
    except (OSError, ValueError):
        return fallback


def save_json(path: Path, value: Any, mode: int = 0o600) -> None:
    atomic_write(path, json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", mode)


def now_ts() -> int:
    return int(time.time())


def clamp(value, low, high):
    return max(low, min(high, value))


def decode_b64_text(value: str) -> str:
    value = (value or "").strip()
    if not value:
        return ""
    padded = value + "=" * ((4 - len(value) % 4) % 4)
    try:
        return base64.b64decode(padded, validate=False).decode("utf-8", errors="replace")
    except Exception:
        return ""


def parse_userinfo(raw: str) -> dict:
    result = {}
    for part in (raw or "").split(";"):
        if "=" not in part:
            continue
        key, value = part.split("=", 1)
        key = key.strip().lower()
        value = value.strip()
        if key in ("upload", "download", "total", "expire"):
            try:
                result[key] = int(value)
            except ValueError:
                pass
    return result


def tail(text: str, lines: int = 8, width: int = 400) -> str:
    value = (text or "").strip().splitlines()
    return "\n".join(value[-lines:])[-width:]
