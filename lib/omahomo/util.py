import base64
import json
import os
import re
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


def read_text(path: Path, limit: int | None = None) -> str:
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        if limit is None:
            return handle.read()
        return handle.read(limit)


def load_json(path: Path, fallback=None):
    try:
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


def format_gib(value) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return ""
    return "%.2f" % (number / (1024.0 ** 3))


def safe_username(name: str) -> str:
    return name if re.match(r"^[a-z_][a-z0-9_-]*$", name or "") else ""


def tail(text: str, lines: int = 8, width: int = 400) -> str:
    value = (text or "").strip().splitlines()
    return "\n".join(value[-lines:])[-width:]
