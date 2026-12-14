import copy
import fcntl
import os
import secrets
import stat
import time
from contextlib import contextmanager
from pathlib import Path

from . import dns, paths
from .util import load_json, save_json, atomic_write, read_private_text, read_text

CAPTURE_KEYS = ("socks", "system", "tun")

# routing_profiles keeps up to 200 routing documents of 512 KiB each in the
# state file, and JSON escaping can roughly double a document. The old 1 MiB
# read limit made a legitimate state look corrupt: load() fell back to
# DEFAULT_STATE and the next save replaced the user's profiles and settings.
MAX_STATE_BYTES = 256 * 1024 * 1024

DEFAULT_LAYERS = {"socks": True, "system": False, "tun": False}

DEFAULT_STATE = {
    "version": 8,
    "subscription": None,
    "profiles": [],
    "active_profile": "",
    "routing_profiles": [],
    "routing_builtin": {},
    "settings": {
        "port": 7890,
        "capture": dict(DEFAULT_LAYERS),
        "mode": "socks",
        "connect_on_login": False,
        "routing": "builtin:global",
        "last_node": "AUTO",
        "tun_stack": "gvisor",
        "tun_mtu": 1500,
        "tun_strict_route": True,
        "dns": copy.deepcopy(dns.DEFAULT),
        "ipv6": True,
    },
    "runtime": {
        "enabled": False,
        "layers": dict(DEFAULT_LAYERS),
        "mode": "socks",
        "selected": "AUTO",
        "manager": "process",
        "boot_id": "",
    },
    "sysproxy": None,
    "meta": {
        "last_error": "",
        "last_error_at": 0,
        "exit_ip": "",
        "exit_ip_at": 0,
        "routing_error": "",
        "startup_refresh_boot": "",
    },
}


class LockBusy(RuntimeError):
    pass


def boot_id():
    """Return the kernel boot identifier used to separate reboots.

    The kernel exposes a stable UUID for the current boot.  It lets a service
    restart within one session restore the connection while a real reboot
    starts from the user's ``connect_on_login`` preference.
    """
    try:
        return read_text(Path("/proc/sys/kernel/random/boot_id"), 64).strip()
    except (OSError, ValueError):
        return ""


def _dict(value):
    return value if isinstance(value, dict) else {}


def _text(value, default="", limit=4096):
    if not isinstance(value, (str, int, float)):
        return default
    text = str(value).strip()
    if not text:
        return default
    return text[:limit]


def _node_text(value, default="AUTO", limit=300):
    """Keep a server name exactly: providers may use meaningful spaces."""
    if not isinstance(value, str):
        return default
    if not value.strip():
        return default
    return value[:limit]


def _bool(value, default=False):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return default


def _int(value, default, low=None, high=None):
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if low is not None:
        number = max(low, number)
    if high is not None:
        number = min(high, number)
    return number


def normalize_state(st):
    """Make every state section safe for the rest of the helper.

    ``state.json`` is a user file: it can be hand-edited, truncated or left over
    from an older build. Every consumer assumes the sections are mappings and
    lists of mappings, so normalise them once here instead of adding guards to
    dozens of call sites (a wrong type used to crash every command).
    """
    if not isinstance(st, dict):
        return

    try:
        st["version"] = max(1, int(st.get("version") or 1))
    except (TypeError, ValueError, OverflowError):
        st["version"] = 1

    settings = _dict(st.get("settings"))
    mode = _text(settings.get("mode"), "socks", 16)
    capture = normalize_layers(settings.get("capture"), mode or "socks")
    settings["port"] = _int(settings.get("port"), 7890, 1024, 65535)
    settings["capture"] = capture
    settings["mode"] = primary_mode(capture)
    settings["connect_on_login"] = _bool(settings.get("connect_on_login"))
    settings["routing"] = _text(settings.get("routing"), "builtin:global", 80) or "builtin:global"
    settings.pop("routing_switch", None)
    settings.pop("routing_suggestion", None)
    settings["last_node"] = _node_text(settings.get("last_node"), "AUTO", 300)
    stack = _text(settings.get("tun_stack"), "gvisor", 16).lower()
    settings["tun_stack"] = stack if stack in ("gvisor", "mixed", "system", "mips") else "gvisor"
    settings["tun_mtu"] = _int(settings.get("tun_mtu"), 1500, 1280, 9000)
    settings["tun_strict_route"] = _bool(settings.get("tun_strict_route"), True)
    settings["dns"] = dns.normalize(settings.get("dns"))
    settings["ipv6"] = _bool(settings.get("ipv6"), True)
    st["settings"] = settings

    runtime = _dict(st.get("runtime"))
    layers = normalize_layers(runtime.get("layers"), capture)
    runtime["enabled"] = _bool(runtime.get("enabled"))
    runtime["layers"] = layers
    runtime["mode"] = primary_mode(layers)
    runtime["selected"] = _node_text(runtime.get("selected"), settings["last_node"], 300)
    runtime["manager"] = _text(runtime.get("manager"), "process", 16) or "process"
    runtime["boot_id"] = _text(runtime.get("boot_id"), "", 64)
    st["runtime"] = runtime

    profiles = st.get("profiles")
    if not isinstance(profiles, list):
        profiles = []
    clean_profiles = []
    for profile in profiles:
        if not isinstance(profile, dict):
            continue
        profile["id"] = _text(profile.get("id"), "", 80)
        profile["kind"] = _text(profile.get("kind"), "subscription", 20) or "subscription"
        profile["name"] = _text(profile.get("name"), "", 200)
        profile["provider"] = _text(profile.get("provider"), "", 200)
        profile["url"] = _text(profile.get("url"), "", 4096)
        profile["last_node"] = _node_text(profile.get("last_node"), "AUTO", 300)
        profile["node_count"] = _int(profile.get("node_count"), 0, 0, 5000)
        if profile["kind"] == "manual":
            nodes = profile.get("nodes")
            if not isinstance(nodes, list):
                nodes = []
            profile["nodes"] = [
                node
                for node in nodes[:1000]
                if isinstance(node, dict)
                and _text(node.get("id"), "", 80)
                and _text(node.get("name"), "", 200)
            ]
            profile["node_count"] = len(profile["nodes"])
        clean_profiles.append(profile)
        if len(clean_profiles) >= 500:
            break
    st["profiles"] = clean_profiles
    st["active_profile"] = _text(st.get("active_profile"), "", 80)

    routes = st.get("routing_profiles")
    if not isinstance(routes, list):
        routes = []
    clean_routes = []
    for route in routes:
        if not isinstance(route, dict):
            continue
        route["id"] = _text(route.get("id"), "", 80)
        route["name"] = _text(route.get("name"), "", 120)
        route["source"] = _text(route.get("source"), "", 40)
        route["source_profile"] = _text(route.get("source_profile"), "", 80)
        route["source_name"] = _text(route.get("source_name"), "", 200)
        route["url"] = _text(route.get("url"), "", 4096)
        route["error"] = _text(route.get("error"), "", 400)
        route["last_updated"] = _int(route.get("last_updated"), 0, 0, 4102444800)
        route["updated_at"] = _int(route.get("updated_at"), 0, 0, 4102444800)
        route["auto"] = _bool(route.get("auto"))
        if "data" in route and not isinstance(route.get("data"), dict):
            route["data"] = {}
        clean_routes.append(route)
        if len(clean_routes) >= 200:
            break
    st["routing_profiles"] = clean_routes
    st["routing_builtin"] = _dict(st.get("routing_builtin"))

    meta = _dict(st.get("meta"))
    meta["last_error"] = _text(meta.get("last_error"), "", 600)
    meta["last_error_at"] = _int(meta.get("last_error_at"), 0, 0)
    meta["exit_ip"] = _text(meta.get("exit_ip"), "", 64)
    meta["exit_ip_at"] = _int(meta.get("exit_ip_at"), 0, 0)
    meta["routing_error"] = _text(meta.get("routing_error"), "", 400)
    meta["startup_refresh_boot"] = _text(meta.get("startup_refresh_boot"), "", 64)
    st["meta"] = meta

    sysproxy = st.get("sysproxy")
    if not isinstance(sysproxy, dict):
        st["sysproxy"] = None
    else:
        env = sysproxy.get("env")
        if not isinstance(env, dict):
            sysproxy["env"] = {}
        else:
            sysproxy["env"] = {
                str(key)[:80]: str(value)[:2048]
                for key, value in list(env.items())[:32]
                if isinstance(key, str)
            }
        for key in ("mode", "http_host", "https_host", "socks_host", "ignore_hosts", "use_same_proxy"):
            if key in sysproxy and not isinstance(sysproxy[key], str):
                sysproxy[key] = str(sysproxy[key])[:1024]
        st["sysproxy"] = sysproxy

    subscription = st.get("subscription")
    if subscription is not None and not isinstance(subscription, dict):
        st["subscription"] = None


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


def needs_migration(st):
    """Whether the on-disk shape still needs the schema-8 DNS migration."""
    if not isinstance(st, dict):
        return False
    try:
        version = int(st.get("version") or 1)
    except (TypeError, ValueError):
        version = 1
    settings = st.get("settings") if isinstance(st.get("settings"), dict) else {}
    return (
        version < 8
        or "use_provider_dns" in settings
        or dns.needs_normalize(settings.get("dns"))
    )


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

    raw_mode = raw_settings.get("mode") if isinstance(raw_settings.get("mode"), str) else ""
    if version >= 2:
        # The merge with DEFAULT_STATE fills an explicitly empty capture dict;
        # take the raw values when the file has them so an empty set can still
        # fall back to the legacy mode.
        if "capture" in raw_settings:
            settings["capture"] = copy.deepcopy(raw_settings.get("capture"))
        if "layers" in raw_runtime:
            runtime["layers"] = copy.deepcopy(raw_runtime.get("layers"))
    capture = normalize_layers(settings.get("capture"), raw_mode or settings.get("mode") or "socks")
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

    legacy = raw_settings.get("use_provider_dns")
    if legacy is None and "use_provider_dns" in settings:
        # A hand-edited file may carry the legacy key after the upgrade.
        legacy = settings.get("use_provider_dns")
    if legacy is not None and not isinstance(raw_settings.get("dns"), dict):
        candidate = dict(settings.get("dns") or {})
        candidate["mode"] = "auto" if _bool(legacy, True) else "managed"
        settings["dns"] = dns.normalize(candidate)
    if "use_provider_dns" in settings:
        settings.pop("use_provider_dns", None)
        changed = True
    if version < 8:
        st["version"] = 8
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
    lock_flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_CLOEXEC", 0)
    lock_flags |= getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(str(paths.lock_file()), lock_flags, 0o600)
    handle = os.fdopen(fd, "r+", encoding="utf-8")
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
    raw = load_json(paths.state_file(), {}, private=True, limit=MAX_STATE_BYTES)
    state = _merge(DEFAULT_STATE, raw if isinstance(raw, dict) else {})
    # Normalise before migrate: the migration code and every reader expect
    # mappings and lists, and the file may have been edited by hand.
    normalize_state(state)
    migrate(state, raw if isinstance(raw, dict) else {})
    normalize_state(state)
    return state


def disk_version():
    raw = load_json(paths.state_file(), {}, private=True, limit=MAX_STATE_BYTES)
    try:
        return int((raw or {}).get("version") or 0)
    except (TypeError, ValueError, AttributeError):
        return 0


def _backup_before_upgrade(new_version):
    path = paths.state_file()
    try:
        disk = load_json(path, {}, private=True, limit=MAX_STATE_BYTES)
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
        atomic_write(backup, read_private_text(path, MAX_STATE_BYTES), 0o600)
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
    """Record an error without waiting behind a long-running mutation.

    The failing command usually no longer holds the lock, but autoconnect or a
    slow refresh may. Reporting the error must not turn a failure into a
    visible hang; the next writer will persist it.
    """
    def mutate(state):
        meta = state.get("meta")
        if not isinstance(meta, dict):
            meta = {}
            state["meta"] = meta
        meta["last_error"] = str(message or "")[:600]
        meta["last_error_at"] = int(time.time())

    try:
        with locked(blocking=False):
            state = load()
            mutate(state)
            save(state)
    except LockBusy:
        pass


def clear_error():
    def mutate(state):
        meta = state.get("meta")
        if not isinstance(meta, dict):
            meta = {}
            state["meta"] = meta
        meta["last_error"] = ""
        meta["last_error_at"] = 0

    try:
        with locked(blocking=False):
            state = load()
            mutate(state)
            save(state)
    except LockBusy:
        pass


def _read_secret(path):
    """Read the controller secret without following a planted symlink.

    Another process running as the same user can replace the file between
    calls. O_NOFOLLOW and an owner/type check keep a symlink from turning a
    user file into the API secret; an invalid entry is replaced later by the
    atomic create path.
    """
    flags = os.O_RDONLY
    flags |= getattr(os, "O_NOFOLLOW", 0)
    flags |= getattr(os, "O_CLOEXEC", 0)
    # A FIFO planted at the secret path must not block the helper forever.
    flags |= getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(str(path), flags)
    except OSError:
        return ""
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid():
            return ""
        data = os.read(fd, 129)
        if len(data) > 128:
            return ""
        return data.decode("utf-8", "replace").strip()
    except OSError:
        return ""
    finally:
        os.close(fd)


def secret():
    paths.ensure_dirs()
    path = paths.secret_file()
    value = _read_secret(path)
    if value:
        return value
    value = secrets.token_hex(24)
    # Two bar instances may create the secret at the same time. Create it
    # atomically and let the loser read the winner's value, so the config and
    # the controller always agree on one secret.
    try:
        fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        existing = _read_secret(path)
        if existing:
            return existing
        atomic_write(path, value + "\n", 0o600)
        return value
    except OSError:
        atomic_write(path, value + "\n", 0o600)
        return value
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(value + "\n")
            handle.flush()
            os.fsync(handle.fileno())
    except Exception:
        try:
            os.unlink(path)
        except OSError:
            pass
        raise
    return value


def pid():
    try:
        value = int(read_private_text(paths.pid_file(), 32).strip())
    except (OSError, ValueError, OverflowError):
        return 0
    return value if 1 <= value <= 2**31 - 1 else 0


def write_pid(value):
    atomic_write(paths.pid_file(), str(int(value)) + "\n", 0o600)


def clear_pid():
    try:
        os.unlink(paths.pid_file())
    except OSError:
        pass
