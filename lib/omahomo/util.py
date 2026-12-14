import base64
import ipaddress
import json
import os
import re
import stat
import subprocess
import tempfile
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


def run(argv, timeout=15, input_text=None, env=None, check=False):
    try:
        proc = subprocess.run(
            [str(a) for a in argv],
            input=input_text,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise CommandError(argv, -1, "", str(exc)) from exc
    if check and proc.returncode != 0:
        raise CommandError(argv, proc.returncode, proc.stdout, proc.stderr)
    return proc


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
