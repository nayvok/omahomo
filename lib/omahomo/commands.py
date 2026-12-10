import copy
import json
import os
import time

from . import config, manager, paths, state, subscription, sysproxy
from .util import atomic_write, read_text, run, tail

VALID_MODES = ("socks", "system", "tun")
CAPTURE_KEYS = state.CAPTURE_KEYS


class CommandFailure(RuntimeError):
    pass


def _settings(st):
    return st.setdefault("settings", {})


def _runtime(st):
    return st.setdefault("runtime", {})


def _port(st):
    try:
        value = int(_settings(st).get("port", 7890))
    except (TypeError, ValueError):
        value = 7890
    return min(65535, max(1024, value))


def _layers(st):
    settings = _settings(st)
    return state.normalize_layers(settings.get("capture"), settings.get("mode") or "socks")


def _mode(st):
    """Legacy single-mode view of the desired layers."""
    return state.primary_mode(_layers(st))


def _capture_active(st, configs=None):
    port = _port(st)
    result = {"socks": False, "system": False, "tun": False}
    try:
        result["tun"] = bool(manager.tun_iface())
    except Exception:
        pass
    try:
        result["system"] = bool(sysproxy.state(port).get("active"))
    except Exception:
        pass
    if configs is not None:
        try:
            result["socks"] = int(configs.get("mixed-port", 0) or 0) == port
        except (TypeError, ValueError):
            pass
    else:
        try:
            if manager.controller_up():
                result["socks"] = int(manager.api().configs().get("mixed-port", 0) or 0) == port
        except Exception:
            pass
    return result


def _sub_public(st):
    sub = st.get("subscription")
    if not sub:
        return None
    return {
        "provider": sub.get("provider") or "VPN",
        "format": sub.get("format") or "",
        "interval_hours": sub.get("interval_hours") or 6,
        "userinfo": sub.get("userinfo") or {},
        "node_count": sub.get("node_count") or 0,
        "updated_at": sub.get("updated_at") or 0,
        "sha256": sub.get("sha256") or "",
    }


def _source():
    try:
        return read_text(paths.source_file())
    except OSError:
        return ""


def _node_section(name):
    if name in ("AUTO",):
        return "auto"
    if "Белый список" in name or "Белые списки" in name:
        return "whitelist"
    if name.startswith("🚀") or "Авто" in name or "Осталось трафика" in name:
        return "service"
    return "countries"


def _clean_label(name):
    return str(name or "").strip()


def _node_rows(st, names, delays, selected, selected_kind, auto_now=""):
    rows = [
        {
            "name": "AUTO",
            "label": "Auto",
            "kind": "auto",
            "section": "auto",
            "delay": int(delays.get(auto_now, 0) or 0) if selected_kind == "auto" else 0,
            "current": selected_kind == "auto",
        }
    ]
    for name in names:
        if name == "AUTO":
            continue
        rows.append(
            {
                "name": name,
                "label": _clean_label(name),
                "kind": "node",
                "section": _node_section(name),
                "delay": int(delays.get(name, 0) or 0),
                "current": selected_kind == "node" and selected == name,
            }
        )
    return rows


def _select_existing(st, api_obj):
    wanted = str(_settings(st).get("last_node") or "AUTO")
    names = manager.node_names() if api_obj else []
    if wanted != "AUTO" and wanted not in names:
        wanted = "AUTO"
    manager.select_node(wanted)
    _settings(st)["last_node"] = wanted
    _runtime(st)["selected"] = wanted
    return wanted


def _disable_system(st, port):
    snap = st.get("sysproxy")
    if snap:
        sysproxy.disable(snap)
    else:
        current = sysproxy.state(port)
        if current.get("active"):
            sysproxy.disable({"mode": "'none'"})
    st["sysproxy"] = None


def _enable_system(st, port):
    current = sysproxy.state(port)
    if current.get("active"):
        if not st.get("sysproxy"):
            st["sysproxy"] = {"mode": "'none'"}
        return
    snap = st.get("sysproxy")
    if snap:
        sysproxy.enable(port, previous=snap)
    else:
        st["sysproxy"] = sysproxy.enable(port)
    if not sysproxy.state(port).get("active"):
        raise CommandFailure("system proxy could not be enabled")


def _revert_capture(st, previous, snapshot):
    """Best-effort return to the previously applied layer set."""
    port = _port(st)
    previous = state.normalize_layers(previous)
    try:
        listener = previous["socks"] or previous["system"]
        manager.set_mixed_port(port if listener else 0)
    except Exception:
        pass
    try:
        if previous["tun"]:
            if not manager.tun_iface() and manager.cap_effective():
                manager.set_tun(True)
        elif manager.tun_iface():
            manager.set_tun(False)
    except Exception:
        pass
    st["sysproxy"] = copy.deepcopy(snapshot)
    try:
        if previous["system"]:
            _enable_system(st, port)
        else:
            if sysproxy.state(port).get("active"):
                _disable_system(st, port)
            st["sysproxy"] = copy.deepcopy(snapshot)
    except Exception:
        pass
    _runtime(st)["layers"] = previous


def _apply_capture(st, layers, previous=None, snapshot=None):
    """Apply a layer set: listener, then system proxy, TUN last.

    On failure the previously applied set is restored best effort and the
    exception is re-raised, so the caller can report ``ok: false`` without
    leaving a half-configured stack behind.
    """
    layers = state.normalize_layers(layers)
    if not any(layers.values()):
        raise CommandFailure("at least one capture layer must stay enabled")
    if layers["tun"] and not manager.cap_effective():
        raise CommandFailure("TUN needs CAP_NET_ADMIN; run the service setup")
    if previous is None:
        previous = _capture_active(st)
    if snapshot is None:
        snapshot = copy.deepcopy(st.get("sysproxy"))
    port = _port(st)
    try:
        if not layers["tun"]:
            try:
                if manager.tun_iface():
                    manager.set_tun(False)
            except Exception:
                pass
        if not layers["system"]:
            _disable_system(st, port)
        if layers["socks"] or layers["system"]:
            manager.set_mixed_port(port)
        else:
            manager.set_mixed_port(0)
        if layers["system"]:
            _enable_system(st, port)
        if layers["tun"]:
            try:
                manager.set_tun(True)
            except Exception as exc:
                raise CommandFailure("TUN could not be enabled: %s" % exc) from exc
    except Exception:
        try:
            _revert_capture(st, previous, snapshot)
        except Exception:
            pass
        raise
    _runtime(st)["layers"] = layers
    _settings(st)["capture"] = layers
    _settings(st)["mode"] = state.primary_mode(layers)
    _runtime(st)["mode"] = _settings(st)["mode"]
    return layers


def _teardown(st):
    try:
        if manager.tun_iface():
            manager.set_tun(False)
    except Exception:
        pass
    try:
        _disable_system(st, _port(st))
    except Exception:
        pass
    try:
        if manager.controller_up():
            manager.set_mixed_port(0)
    except Exception:
        pass


def _reapply_runtime(st):
    if not st.get("runtime", {}).get("enabled"):
        return
    api_obj = manager.api()
    if not api_obj.is_up():
        return
    manager.set_rule_mode()
    _select_existing(st, api_obj)
    _apply_capture(st, _layers(st))


def _ensure_ready(st):
    sub = st.get("subscription")
    if not sub or not sub.get("url"):
        raise CommandFailure("no subscription configured")
    source = _source()
    if not source:
        raise CommandFailure("subscription cache is missing; refresh the subscription")
    if not paths.config_file().exists():
        config.commit(source, state.secret(), paths.socket_file(), manager.mihomo_bin())
    binary = manager.mihomo_bin()
    if not binary:
        raise CommandFailure("mihomo is not installed")
    manager_state = manager.ensure_running()
    _runtime(st)["manager"] = manager_state


def _finish_error(message):
    state.set_error(message)
    return {"ok": False, "error": str(message)}


def _clear(st):
    st.setdefault("meta", {})["last_error"] = ""
    st["meta"]["last_error_at"] = 0


def _status(st=None):
    st = st or state.load()
    settings = _settings(st)
    runtime = _runtime(st)
    port = _port(st)
    desired = _layers(st)
    api_up = manager.controller_up()
    configs = {}
    delays = {}
    names = []
    selected = str(runtime.get("selected") or settings.get("last_node") or "AUTO")
    selected_kind = "auto" if selected == "AUTO" else "node"
    auto_now = ""
    if api_up:
        try:
            configs = manager.api().configs()
            delays = manager.node_delays()
            names = manager.node_names()
            now, auto_now = manager.current_node()
            if now == "AUTO":
                selected_kind = "auto"
                selected = "AUTO"
            elif now:
                selected_kind = "node"
                selected = now
        except Exception:
            api_up = False
    if not names:
        source = _source()
        if source:
            names = [name for name in config.proxy_names(source) if name != "AUTO"]
    try:
        mixed_port = int(configs.get("mixed-port", 0) or 0)
    except (TypeError, ValueError):
        mixed_port = 0
    active = _capture_active(st, configs if api_up else None)
    enabled = bool(runtime.get("enabled")) and api_up and any(active.values())
    try:
        sys_state = sysproxy.state(port)
    except Exception:
        sys_state = {"mode": "", "host": "", "port": 0, "active": False}
    sub = _sub_public(st)
    rows = _node_rows(st, names, delays, selected, selected_kind, auto_now)
    caps = manager.cap_effective() if api_up else False
    return {
        "ok": True,
        "generated_at": int(time.time()),
        "core": {
            "installed": bool(manager.mihomo_bin()),
            "version": (manager.api().version().get("version", "") if api_up else ""),
            "running": bool(api_up),
            "manager": "systemd" if manager.unit_active() else "process",
            "unit": manager.unit_name(),
            "unit_active": manager.unit_active(),
            "unit_enabled": manager.unit_enabled(),
            "tun_caps": bool(caps),
            "tun_iface": manager.tun_iface(),
        },
        "connection": {
            "enabled": enabled,
            "desired": bool(runtime.get("enabled")),
            "capture": desired,
            "capture_active": active,
            "capture_summary": state.capture_summary(desired),
            "capture_active_summary": state.capture_summary(active),
            "port": port,
            "mixed_port": mixed_port,
            "mode": configs.get("mode") or "rule",
            "selected": selected,
            "selected_kind": selected_kind,
            "auto_now": auto_now,
            "exit_ip": st.get("meta", {}).get("exit_ip", ""),
            "system_proxy": sys_state,
        },
        "subscription": sub,
        "nodes": rows,
        "settings": {
            "port": port,
            "capture": desired,
            "mode": state.primary_mode(desired),
            "connect_on_login": bool(settings.get("connect_on_login")),
            "routing": settings.get("routing") or "roscomvpn",
            "last_node": settings.get("last_node") or "AUTO",
        },
        "error": st.get("meta", {}).get("last_error", ""),
        "error_at": st.get("meta", {}).get("last_error_at", 0),
    }


def status():
    return _status()


def connect(mode=None):
    st = state.load()
    if mode is not None and mode not in VALID_MODES:
        raise CommandFailure("unknown capture mode")
    layers = state.layers_from_mode(mode) if mode else _layers(st)
    _ensure_ready(st)
    port = _port(st)
    manager.set_rule_mode()
    manager.set_mixed_port(port)
    api_obj = manager.api()
    _select_existing(st, api_obj)
    previous = _capture_active(st)
    snapshot = copy.deepcopy(st.get("sysproxy"))
    try:
        _apply_capture(st, layers, previous, snapshot)
    except Exception:
        _teardown(st)
        _runtime(st)["enabled"] = False
        state.save(st)
        raise
    _runtime(st)["enabled"] = True
    _runtime(st)["manager"] = "systemd" if manager.unit_active() else "process"
    _settings(st)["last_node"] = _runtime(st).get("selected") or "AUTO"
    st["meta"]["exit_ip"] = ""
    st["meta"]["exit_ip_at"] = 0
    _clear(st)
    state.save(st)
    return _status(st)


def disconnect():
    st = state.load()
    _teardown(st)
    _runtime(st)["enabled"] = False
    st["meta"]["exit_ip"] = ""
    st["meta"]["exit_ip_at"] = 0
    _clear(st)
    state.save(st)
    return _status(st)


def set_capture(value):
    layers = state.normalize_layers(value)
    if not any(layers.values()):
        raise CommandFailure("at least one capture layer must stay enabled")
    st = state.load()
    if layers["system"] and not layers["socks"]:
        layers["socks"] = True
    if _runtime(st).get("enabled") and manager.controller_up():
        previous = _capture_active(st)
        snapshot = copy.deepcopy(st.get("sysproxy"))
        _apply_capture(st, layers, previous, snapshot)
    else:
        _runtime(st)["layers"] = layers
        _settings(st)["capture"] = layers
        _settings(st)["mode"] = state.primary_mode(layers)
        _runtime(st)["mode"] = _settings(st)["mode"]
    _clear(st)
    state.save(st)
    return _status(st)


def toggle_capture(layer):
    layer = str(layer or "").strip()
    if layer not in CAPTURE_KEYS:
        raise CommandFailure("unknown capture layer")
    st = state.load()
    layers = state.normalize_layers(_layers(st))
    if layer == "socks" and layers.get("system"):
        raise CommandFailure("the system proxy needs SOCKS5; turn the system proxy off first")
    wanted = dict(layers)
    wanted[layer] = not bool(layers.get(layer))
    if wanted.get("system"):
        wanted["socks"] = True
    if not any(wanted.values()):
        raise CommandFailure("at least one capture layer must stay enabled")
    return set_capture(wanted)


def set_mode(mode):
    if mode not in VALID_MODES:
        raise CommandFailure("unknown capture mode")
    return set_capture(state.layers_from_mode(mode))


def select(name):
    name = str(name or "").strip()
    if not name:
        raise CommandFailure("empty node name")
    st = state.load()
    if manager.controller_up():
        names = manager.node_names()
        if name != "AUTO" and name not in names:
            raise CommandFailure("unknown node")
        manager.select_node(name)
        _runtime(st)["selected"] = name
    _settings(st)["last_node"] = name
    _clear(st)
    state.save(st)
    return _status(st)


def test_all():
    if not manager.controller_up():
        raise CommandFailure("mihomo is not running")
    try:
        delays = manager.test_all()
    except Exception:
        delays = {}
        names = manager.node_names()
        for name in names[:80]:
            try:
                delays.update(manager.api().node_delay(name))
            except Exception:
                continue
    result = _status()
    result["delays"] = {k: int(v) for k, v in delays.items() if str(v).isdigit()}
    return result


def _apply_subscription(st, body, headers, url):
    meta = subscription.metadata(headers, body)
    if meta["format"] != "clash":
        raise CommandFailure("unsupported subscription format: %s" % meta["format"])
    binary = manager.mihomo_bin()
    if binary:
        config.commit(body, state.secret(), paths.socket_file(), binary)
    else:
        config.write(body, state.secret(), paths.socket_file())
    subscription.store(body)
    st["subscription"] = {
        "url": url,
        "provider": meta["provider"],
        "format": meta["format"],
        "interval_hours": meta["interval_hours"],
        "userinfo": meta["userinfo"],
        "node_count": meta["node_count"],
        "sha256": meta["sha256"],
        "updated_at": meta["fetched_at"],
    }
    _settings(st).setdefault("last_node", "AUTO")
    return st


def subscription_set(url, stdin_url=False):
    url = str(url or "").strip()
    if not url:
        raise CommandFailure("empty subscription url")
    body, headers, final_url = subscription.fetch(url)
    st = state.load()
    _apply_subscription(st, body, headers, url)
    _clear(st)
    state.save(st)
    if manager.controller_up():
        try:
            manager.reload_config()
            _reapply_runtime(st)
            state.save(st)
        except Exception as exc:
            state.set_error("config reload failed: %s" % exc)
            raise
    return _status(st)


def subscription_refresh():
    st = state.load()
    sub = st.get("subscription")
    if not sub or not sub.get("url"):
        raise CommandFailure("no subscription configured")
    body, headers, _ = subscription.fetch(sub["url"])
    _apply_subscription(st, body, headers, sub["url"])
    _clear(st)
    state.save(st)
    if manager.controller_up():
        manager.reload_config()
        _reapply_runtime(st)
        state.save(st)
    return _status(st)


def subscription_remove():
    st = state.load()
    try:
        disconnect()
    except Exception:
        pass
    st = state.load()
    st["subscription"] = None
    _runtime(st)["enabled"] = False
    _clear(st)
    state.save(st)
    for path in (paths.source_file(), paths.config_file(), paths.check_file()):
        try:
            os.unlink(path)
        except OSError:
            pass
    return _status(st)


def subscription_show():
    st = state.load()
    return {"ok": True, "subscription": _sub_public(st)}


def exit_ip():
    st = state.load()
    if not _runtime(st).get("enabled") or not manager.controller_up():
        raise CommandFailure("not connected")
    layers = state.normalize_layers(_runtime(st).get("layers"), _layers(st))
    use_proxy = bool(layers.get("socks") or layers.get("system"))
    value = manager.exit_ip(_port(st), use_proxy)
    if value:
        st["meta"]["exit_ip"] = value
        st["meta"]["exit_ip_at"] = int(time.time())
        state.save(st)
    return {"ok": bool(value), "ip": value}


def reconcile():
    st = state.load()
    if not _runtime(st).get("enabled"):
        _teardown(st)
        state.save(st)
        return _status(st)
    try:
        _ensure_ready(st)
        _reapply_runtime(st)
        _clear(st)
        state.save(st)
    except Exception as exc:
        _teardown(st)
        _runtime(st)["enabled"] = False
        _clear(st)
        state.save(st)
        state.set_error(str(exc))
    return _status()


def settings_get():
    st = state.load()
    return {"ok": True, "settings": _status(st)["settings"]}


def settings_set(key, value):
    st = state.load()
    if key == "port":
        port = int(value)
        if port < 1024 or port > 65535:
            raise CommandFailure("port out of range")
        _settings(st)["port"] = port
        if _runtime(st).get("enabled") and manager.controller_up():
            manager.set_mixed_port(port)
            _apply_capture(st, _layers(st))
    elif key == "connect_on_login":
        _settings(st)["connect_on_login"] = str(value).lower() in ("1", "true", "yes", "on")
    elif key == "routing":
        if value not in ("roscomvpn", "subscription"):
            raise CommandFailure("unknown routing preset")
        _settings(st)["routing"] = value
    elif key == "capture":
        return set_capture(value)
    elif key == "mode":
        return set_mode(value)
    else:
        raise CommandFailure("unknown setting")
    state.save(st)
    return _status(st)


def clear_error():
    state.clear_error()
    return _status()


def prepare():
    paths.ensure_dirs()
    secret = state.secret()
    if not paths.config_file().exists():
        text = (
            "# Generated by omahomo. Idle config before the first profile.\n"
            "mixed-port: 0\n"
            "port: 0\n"
            "socks-port: 0\n"
            "allow-lan: false\n"
            "bind-address: 127.0.0.1\n"
            "mode: rule\n"
            "log-level: warning\n"
            'external-controller-unix: %s\n'
            'secret: %s\n'
        ) % (json.dumps(str(paths.socket_file())), json.dumps(secret))
        atomic_write(paths.config_file(), text, 0o600)
    return {"ok": True, "config": str(paths.config_file()), "socket": str(paths.socket_file())}


def doctor():
    result = manager.doctor()
    st = state.load()
    checks = result.get("checks", [])
    desired = _layers(st)
    active = _capture_active(st)
    checks.append(
        {
            "id": "subscription",
            "ok": bool(st.get("subscription")),
            "detail": (_sub_public(st) or {}).get("provider", "none"),
        }
    )
    checks.append(
        {
            "id": "capture",
            "ok": any(desired.values()),
            "detail": "%s (active: %s)" % (state.capture_summary(desired), state.capture_summary(active)),
        }
    )
    checks.append({"id": "listener", "ok": bool(active["socks"]), "detail": "127.0.0.1:%d" % _port(st) if active["socks"] else "closed"})
    if paths.check_file().exists():
        ok, output = config.validate(manager.mihomo_bin(), paths.check_file())
        checks.append({"id": "config_valid", "ok": ok, "detail": tail(output, lines=4) if not ok else "ok"})
    checks.append({"id": "system_proxy", "ok": True, "detail": str(sysproxy.state(_port(st)))})
    checks.append({"id": "tun_caps", "ok": manager.cap_effective(), "detail": "ready" if manager.cap_effective() else "run setup"})
    checks.append({"id": "tun_iface", "ok": True, "detail": "up" if manager.tun_iface() else "down"})
    return {"ok": all(item["ok"] for item in checks if item["id"] in ("mihomo", "controller", "config_valid")), "checks": checks}
