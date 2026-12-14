from .util import run

GSETTINGS = "gsettings"
ENV_KEYS = (
    "http_proxy",
    "https_proxy",
    "all_proxy",
    "no_proxy",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "NO_PROXY",
)
NO_PROXY = "localhost,127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,.local"
IGNORE_HOSTS = "['localhost', '127.0.0.0/8', '::1', '10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '.local']"


def _get(schema, key, fallback=""):
    try:
        proc = run([GSETTINGS, "get", schema, key], timeout=5)
    except Exception:
        return fallback
    if proc.returncode != 0:
        return fallback
    return (proc.stdout or "").strip()


def _all_settings():
    """Read the whole proxy schema with one gsettings call.

    ``status`` runs every five seconds; eight separate ``gsettings get``
    invocations were the most expensive part of a poll. ``list-recursively``
    prints the parent schema and its children, so one process is enough. A
    missing key falls back to the old per-key read below.
    """
    try:
        proc = run([GSETTINGS, "list-recursively", "org.gnome.system.proxy"], timeout=5)
    except Exception:
        return None
    if proc.returncode != 0:
        return None
    result = {}
    for line in (proc.stdout or "").splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and parts[0].startswith("org.gnome.system.proxy"):
            result[(parts[0], parts[1])] = parts[2].strip()
    return result or None


def _read(table, schema, key, fallback=""):
    if table is None:
        return _get(schema, key, fallback)
    return table.get((schema, key), fallback)


def _set(schema, key, value):
    try:
        proc = run([GSETTINGS, "set", schema, key, value], timeout=5)
    except Exception:
        return False
    return proc.returncode == 0


def _env():
    try:
        proc = run(["systemctl", "--user", "show-environment"], timeout=5)
    except Exception:
        return {}
    result = {}
    if proc.returncode != 0:
        return result
    for line in (proc.stdout or "").splitlines():
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key in ENV_KEYS:
            result[key] = value
    return result


def snapshot():
    table = _all_settings()
    return {
        "mode": _read(table, "org.gnome.system.proxy", "mode", "'none'"),
        "http_host": _read(table, "org.gnome.system.proxy.http", "host", "''"),
        "http_port": _read(table, "org.gnome.system.proxy.http", "port", "8080"),
        "https_host": _read(table, "org.gnome.system.proxy.https", "host", "''"),
        "https_port": _read(table, "org.gnome.system.proxy.https", "port", "8080"),
        "socks_host": _read(table, "org.gnome.system.proxy.socks", "host", "''"),
        "socks_port": _read(table, "org.gnome.system.proxy.socks", "port", "8080"),
        "ignore_hosts": _read(table, "org.gnome.system.proxy", "ignore-hosts", "[]"),
        "use_same_proxy": _read(table, "org.gnome.system.proxy", "use-same-proxy", "true"),
        "env": _env(),
    }


def _hypr_set(key, value):
    try:
        run(["hyprctl", "setenv", key, value], timeout=5)
    except Exception:
        pass


def _systemd_set(values):
    if not values:
        return
    pairs = ["%s=%s" % item for item in values.items()]
    try:
        run(["systemctl", "--user", "set-environment"] + pairs, timeout=5)
        run(["dbus-update-activation-environment", "--systemd"] + pairs, timeout=5)
    except Exception:
        pass


def _systemd_unset(keys):
    if not keys:
        return
    try:
        run(["systemctl", "--user", "unset-environment"] + list(keys), timeout=5)
    except Exception:
        pass


def enable(port, previous=None):
    snap = previous or snapshot()
    _set("org.gnome.system.proxy", "mode", "'manual'")
    _set("org.gnome.system.proxy", "use-same-proxy", "true")
    _set("org.gnome.system.proxy.http", "host", "'127.0.0.1'")
    _set("org.gnome.system.proxy.http", "port", str(port))
    _set("org.gnome.system.proxy.https", "host", "'127.0.0.1'")
    _set("org.gnome.system.proxy.https", "port", str(port))
    _set("org.gnome.system.proxy.socks", "host", "'127.0.0.1'")
    _set("org.gnome.system.proxy.socks", "port", str(port))
    _set("org.gnome.system.proxy", "ignore-hosts", IGNORE_HOSTS)

    values = {
        "http_proxy": "http://127.0.0.1:%d" % port,
        "https_proxy": "http://127.0.0.1:%d" % port,
        "all_proxy": "socks5://127.0.0.1:%d" % port,
        "no_proxy": NO_PROXY,
        "HTTP_PROXY": "http://127.0.0.1:%d" % port,
        "HTTPS_PROXY": "http://127.0.0.1:%d" % port,
        "ALL_PROXY": "socks5://127.0.0.1:%d" % port,
        "NO_PROXY": NO_PROXY,
    }
    for key, value in values.items():
        _hypr_set(key, value)
    _systemd_set(values)
    return snap


def disable(snap):
    if not snap:
        return
    failed = []

    def restore(schema, key, value):
        if not _set(schema, key, value):
            failed.append(key)

    restore("org.gnome.system.proxy", "mode", snap.get("mode", "'none'"))
    for schema, key, snapshot_key in (
        ("org.gnome.system.proxy.http", "host", "http_host"),
        ("org.gnome.system.proxy.http", "port", "http_port"),
        ("org.gnome.system.proxy.https", "host", "https_host"),
        ("org.gnome.system.proxy.https", "port", "https_port"),
        ("org.gnome.system.proxy.socks", "host", "socks_host"),
        ("org.gnome.system.proxy.socks", "port", "socks_port"),
        ("org.gnome.system.proxy", "ignore-hosts", "ignore_hosts"),
        ("org.gnome.system.proxy", "use-same-proxy", "use_same_proxy"),
    ):
        value = snap.get(snapshot_key, None)
        if value:
            restore(schema, key, value)
    _systemd_unset(ENV_KEYS)
    for key, value in (snap.get("env") or {}).items():
        _hypr_set(key, value)
    _systemd_set(snap.get("env") or {})
    # Hyprland has no unsetenv in this release; an empty value keeps child
    # processes from treating the variable as a proxy while preserving the
    # compositor's environment entry.
    for key in ENV_KEYS:
        if key not in (snap.get("env") or {}):
            _hypr_set(key, "")
    if failed:
        # A desktop still pointing at a closed local port has no internet;
        # report the failure so disconnect keeps the snapshot and the state
        # says the VPN is still on instead of claiming a clean teardown.
        raise RuntimeError("could not restore system proxy settings: %s" % ", ".join(failed))


def state(port):
    table = _all_settings()
    mode = _read(table, "org.gnome.system.proxy", "mode", "'none'").strip("'")
    host = _read(table, "org.gnome.system.proxy.http", "host", "''").strip("'")
    try:
        current_port = int(_read(table, "org.gnome.system.proxy.http", "port", "0") or 0)
    except ValueError:
        current_port = 0
    return {
        "mode": mode,
        "host": host,
        "port": current_port,
        "active": mode == "manual" and host == "127.0.0.1" and current_port == int(port),
    }
