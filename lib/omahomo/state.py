import copy
import fcntl
import os
import secrets
import time
from contextlib import contextmanager

from . import paths
from .util import load_json, save_json, atomic_write, read_text

CAPTURE_KEYS = ("socks", "system", "tun")

DEFAULT_LAYERS = {"socks": True, "system": False, "tun": False}

DEFAULT_STATE = {
    "version": 3,
    "subscription": None,
    "profiles": [],
    "active_profile": "",
    "routing_profiles": [],
    "settings": {
        "port": 7890,
        "capture": dict(DEFAULT_LAYERS),
        "mode": "socks",
        "connect_on_login": False,
        "routing": "builtin:roscomvpn",
        "last_node": "AUTO",
    },
    "runtime": {
        "enabled": False,
        "layers": dict(DEFAULT_LAYERS),
        "mode": "socks",
        "selected": "AUTO",
        "manager": "process",
    },
    "sysproxy": None,
    "meta": {
        "last_error": "",
        "last_error_at": 0,
        "exit_ip": "",
        "exit_ip_at": 0,
        "routing_error": "",
    },
}


class LockBusy(RuntimeError):
    pass


def layers_from_mode(mode):
    """Map a legacy single capture mode to the independent layer set."""
    value = str(mode or "socks").strip().lower()
    if value == "system":
        return {"socks": True, "system": True, "tun": False}
    if value == "tun":
        return {"socks": True, "system": False, "tun": True}
    return {"socks": True, "system": False, "tun": False}


def normalize_layers(value, fallback=None):
    """Return a complete layer dict from a dict, list or ``socks,tun`` string.

    Unknown keys are ignored, ``system`` implies ``socks`` and an empty set
    falls back when a fallback is given.
    """
    result = {key: False for key in CAPTURE_KEYS}
    tokens = []
    if isinstance(value, dict):
        tokens = [key for key in CAPTURE_KEYS if value.get(key)]
    elif isinstance(value, str):
        tokens = [part.strip() for part in value.split(",") if part.strip()]
    elif isinstance(value, (list, tuple)):
        tokens = [str(part).strip() for part in value if str(part).strip()]
    for token in tokens:
        if token in result:
            result[token] = True
    if result["system"]:
        result["socks"] = True
    if not any(result.values()) and fallback is not None:
        if isinstance(fallback, str) and "," not in fallback:
            return layers_from_mode(fallback)
        return normalize_layers(fallback)
    return result


def capture_summary(layers):
    value = normalize_layers(layers)
    parts = [key for key in CAPTURE_KEYS if value.get(key)]
    return "+".join(parts)


def primary_mode(layers):
    value = normalize_layers(layers)
    if value["tun"]:
        return "tun"
    if value["system"]:
        return "system"
    return "socks"


def migrate(st, raw=None):
    """Upgrade the state in memory. Returns True when something changed."""
    changed = False
    source = raw if isinstance(raw, dict) else {}
    raw_settings = source.get("settings") if isinstance(source.get("settings"), dict) else {}
    raw_runtime = source.get("runtime") if isinstance(source.get("runtime"), dict) else {}
    settings = st.setdefault("settings", {})
    runtime = st.setdefault("runtime", {})
    try:
        version = int(st.get("version") or 1)
    except (TypeError, ValueError):
        version = 1

    if version < 2:
        settings["capture"] = layers_from_mode(raw_settings.get("mode") or settings.get("mode") or "socks")
        runtime["layers"] = layers_from_mode(
            raw_runtime.get("mode") or raw_settings.get("mode") or settings.get("mode") or "socks"
        )
        st["version"] = 2
        changed = True

    if version >= 2:
        # The merge with DEFAULT_STATE fills an explicitly empty capture dict;
        # take the raw values when the file has them so an empty set can still
        # fall back to the legacy mode.
        if "capture" in raw_settings:
            settings["capture"] = copy.deepcopy(raw_settings.get("capture"))
        if "layers" in raw_runtime:
            runtime["layers"] = copy.deepcopy(raw_runtime.get("layers"))
    capture = normalize_layers(settings.get("capture"), settings.get("mode") or "socks")
    if capture != settings.get("capture"):
        settings["capture"] = capture
        changed = True
    layers = normalize_layers(runtime.get("layers"), capture)
    if layers != runtime.get("layers"):
        runtime["layers"] = layers
        changed = True

    primary = primary_mode(capture)
    if settings.get("mode") != primary:
        settings["mode"] = primary
        changed = True
    runtime_primary = primary_mode(runtime.get("layers"))
    if runtime.get("mode") != runtime_primary:
        runtime["mode"] = runtime_primary
        changed = True
    return changed


def _merge(base, incoming):
    result = copy.deepcopy(base)
    if not isinstance(incoming, dict):
        return result
    for key, value in incoming.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _merge(result[key], value)
        else:
            result[key] = value
    return result


@contextmanager
def locked(blocking=True):
    paths.ensure_dirs()
    handle = open(paths.lock_file(), "a+", encoding="utf-8")
    try:
        flags = fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB)
        try:
            fcntl.flock(handle.fileno(), flags)
        except BlockingIOError as exc:
            raise LockBusy("another omahomo command is running") from exc
        yield
    finally:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


# Backwards-compatible private alias used by older call sites.
_locked = locked


def load():
    raw = load_json(paths.state_file(), {})
    state = _merge(DEFAULT_STATE, raw)
    migrate(state, raw)
    return state


def disk_version():
    raw = load_json(paths.state_file(), {})
    try:
        return int((raw or {}).get("version") or 0)
    except (TypeError, ValueError, AttributeError):
        return 0


def _backup_before_upgrade(new_version):
    path = paths.state_file()
    try:
        disk = load_json(path, {})
    except OSError:
        return
    if not isinstance(disk, dict):
        return
    try:
        old_version = int(disk.get("version") or 0)
    except (TypeError, ValueError):
        old_version = 0
    if old_version <= 0 or new_version <= old_version:
        return
    backup = path.with_name("state.json.v%d.bak" % old_version)
    try:
        if backup.exists():
            return
        atomic_write(backup, read_text(path), 0o600)
    except OSError:
        pass


def save(state):
    _backup_before_upgrade(int(state.get("version") or 0))
    save_json(paths.state_file(), state, 0o600)


def update(mutator):
    with locked():
        state = load()
        result = mutator(state)
        save(state)
        return result if result is not None else state


def set_error(message):
    def mutate(state):
        state["meta"]["last_error"] = str(message or "")[:600]
        state["meta"]["last_error_at"] = int(time.time())

    with locked():
        state = load()
        mutate(state)
        save(state)


def clear_error():
    def mutate(state):
        state["meta"]["last_error"] = ""
        state["meta"]["last_error_at"] = 0

    with locked():
        state = load()
        mutate(state)
        save(state)


def secret():
    paths.ensure_dirs()
    path = paths.secret_file()
    try:
        value = read_text(path, 128).strip()
        if value:
            return value
    except OSError:
        pass
    value = secrets.token_hex(24)
    atomic_write(path, value + "\n", 0o600)
    return value


def pid():
    try:
        return int(read_text(paths.pid_file(), 32).strip())
    except (OSError, ValueError):
        return 0


def write_pid(value):
    atomic_write(paths.pid_file(), str(int(value)) + "\n", 0o600)


def clear_pid():
    try:
        os.unlink(paths.pid_file())
    except OSError:
        pass
