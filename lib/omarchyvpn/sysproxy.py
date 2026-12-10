import os
import re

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
    proc = run([GSETTINGS, "get", schema, key], timeout=5)
    if proc.returncode != 0:
        return fallback
    return (proc.stdout or "").strip()


def _set(schema, key, value):
    proc = run([GSETTINGS, "set", schema, key, value], timeout=5)
    return proc.returncode == 0


def _env():
    proc = run(["systemctl", "--user", "show-environment"], timeout=5)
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
    return {
        "mode": _get("org.gnome.system.proxy", "mode", "'none'"),
        "http_host": _get("org.gnome.system.proxy.http", "host", "''"),
        "http_port": _get("org.gnome.system.proxy.http", "port", "8080"),
        "https_host": _get("org.gnome.system.proxy.https", "host", "''"),
        "https_port": _get("org.gnome.system.proxy.https", "port", "8080"),
        "socks_host": _get("org.gnome.system.proxy.socks", "host", "''"),
        "socks_port": _get("org.gnome.system.proxy.socks", "port", "8080"),
        "ignore_hosts": _get("org.gnome.system.proxy", "ignore-hosts", "[]"),
        "use_same_proxy": _get("org.gnome.system.proxy", "use-same-proxy", "true"),
        "env": _env(),
    }


def _hypr_set(key, value):
    run(["hyprctl", "setenv", key, value], timeout=5)


def _systemd_set(values):
    if not values:
        return
    pairs = ["%s=%s" % item for item in values.items()]
    run(["systemctl", "--user", "set-environment"] + pairs, timeout=5)
    try:
        run(["dbus-update-activation-environment", "--systemd"] + pairs, timeout=5)
    except Exception:
        pass


def _systemd_unset(keys):
    if not keys:
        return
    run(["systemctl", "--user", "unset-environment"] + list(keys), timeout=5)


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
    _set("org.gnome.system.proxy", "mode", snap.get("mode", "'none'"))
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
            _set(schema, key, value)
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


def state(port):
    mode = _get("org.gnome.system.proxy", "mode", "'none'").strip("'")
    host = _get("org.gnome.system.proxy.http", "host", "''").strip("'")
    try:
        current_port = int(_get("org.gnome.system.proxy.http", "port", "0") or 0)
    except ValueError:
        current_port = 0
    return {
        "mode": mode,
        "host": host,
        "port": current_port,
        "active": mode == "manual" and host == "127.0.0.1" and current_port == int(port),
    }
