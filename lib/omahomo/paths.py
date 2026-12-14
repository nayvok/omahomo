import os
import re
import stat
from pathlib import Path

APP = "omarchy-vpn"


def home() -> Path:
    return Path(os.environ.get("HOME") or Path.home())


def config_root() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME")
    return (Path(base) if base else home() / ".config") / APP


def state_root() -> Path:
    base = os.environ.get("XDG_STATE_HOME")
    return (Path(base) if base else home() / ".local" / "state") / APP


def cache_root() -> Path:
    base = os.environ.get("XDG_CACHE_HOME")
    return (Path(base) if base else home() / ".cache") / APP


def runtime_dir() -> Path:
    return config_root() / "mihomo"


def config_file() -> Path:
    return runtime_dir() / "config.yaml"


def check_file() -> Path:
    return runtime_dir() / "config.check.yaml"


def socket_file() -> Path:
    return runtime_dir() / "ctrl.sock"


def secret_file() -> Path:
    return runtime_dir() / "secret"


def state_file() -> Path:
    return config_root() / "state.json"


def lock_file() -> Path:
    return config_root() / ".lock"


def pid_file() -> Path:
    return state_root() / "mihomo.pid"


def log_file() -> Path:
    return state_root() / "mihomo.log"


def profiles_dir() -> Path:
    return cache_root() / "profiles"


PROFILE_ID = re.compile(r"^[a-z0-9][a-z0-9-]*$")


def profile_file(profile_id) -> Path:
    value = str(profile_id or "")
    if not PROFILE_ID.match(value):
        raise ValueError("invalid profile id")
    return profiles_dir() / (value + ".yaml")


def source_file() -> Path:
    return cache_root() / "subscription.yaml"


def _repair_private_file(path: Path) -> None:
    """Tighten a file left by an older release through a no-follow descriptor."""
    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(str(path), flags)
    except OSError:
        return
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid():
            return
        os.fchmod(fd, 0o600)
    except OSError:
        pass
    finally:
        os.close(fd)


def _ensure_private_dir(path: Path) -> None:
    """Create or verify one plugin-owned directory without accepting a symlink."""
    path.mkdir(parents=True, exist_ok=True)
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
    flags |= getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(str(path), flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid():
            raise OSError("refusing a state directory owned by another user: %s" % path)
        os.fchmod(fd, 0o700)
    finally:
        os.close(fd)


def ensure_dirs() -> None:
    for path in (config_root(), runtime_dir(), state_root(), cache_root(), profiles_dir()):
        _ensure_private_dir(path)
    # Repairs files created by releases that did not set a mode at creation;
    # the directory check alone never fixes entries that are already there.
    for path in (
        config_root() / "state.json",
        config_root() / "state.json.v1.bak",
        config_root() / "state.json.v2.bak",
        config_root() / "state.json.v3.bak",
        config_file(),
        check_file(),
        secret_file(),
        source_file(),
        state_root() / "mihomo.log",
        state_root() / "mihomo.log.1",
        state_root() / "mihomo.pid",
    ):
        _repair_private_file(path)
    for pattern in (config_root() / "state.json*.bak", profiles_dir() / "*.yaml"):
        try:
            entries = list(pattern.parent.glob(pattern.name))
        except OSError:
            continue
        for path in entries:
            _repair_private_file(path)
