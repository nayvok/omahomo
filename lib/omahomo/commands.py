import copy
import json
import os
import time

from . import config, manager, paths, profiles, routing, state, subscription, sysproxy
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


def _normalize_state(st):
    changed = bool(profiles.migrate(st))
    if routing.normalize_state(st):
        changed = True
    return changed


def _load():
    """Load state and run migrations once, with an on-disk backup.

    The lock is non-blocking: another command may already be holding it (for
    example ``autoconnect``), and a read-only status call must not deadlock
    behind it. In that case the migration is applied in memory and the next
    writer persists it.
    """
    st = state.load()
    if not profiles.needs_migration(st) and not routing.needs_normalize(st):
        return st
    try:
        with state.locked(blocking=False):
            st = state.load()
            if not profiles.needs_migration(st) and not routing.needs_normalize(st):
                return st
            if state.disk_version() < 2:
                # Persist the capture migration first so the upgrade to v3
                # leaves a state.json.v2.bak backup of the intermediate schema.
                state.save(st)
            if _normalize_state(st):
                state.save(st)
    except state.LockBusy:
        _normalize_state(st)
    return st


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


def _sub_public(profile):
    if not profile or profile.get("kind") != "subscription":
        return None
    return {
        "provider": profile.get("provider") or "VPN",
        "format": profile.get("format") or "clash",
        "interval_hours": profile.get("interval_hours") or 6,
        "userinfo": profile.get("userinfo") or {},
        "node_count": profile.get("node_count") or 0,
        "updated_at": profile.get("updated_at") or 0,
        "sha256": profile.get("sha256") or "",
    }


def _source(st):
    profile = profiles.active(st)
    if profile:
        text = profiles.source(st, profile)
        if text:
            return text
        if profile.get("kind") == "manual":
            return ""
    try:
        return read_text(paths.source_file())
    except OSError:
        return ""


def _clean_label(name):
    return str(name or "").strip()


def _node_rows(names, delays, selected, selected_kind, auto_now=""):
    rows = [
        {
            "name": "AUTO",
            "label": "Auto",
            "kind": "auto",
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
    profiles.set_last_node(st, wanted)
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
    # The exit IP belongs to the previous route; never show it under a new one.
    st.setdefault("meta", {})["exit_ip"] = ""
    st["meta"]["exit_ip_at"] = 0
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


def _ensure_config(source, st=None):
    secret = state.secret()
    socket_path = paths.socket_file()
    binary = manager.mihomo_bin()
    plan = routing.plan(st) if st is not None else routing.builtin_plan()
    expected = config.build(source, secret, socket_path, routing_plan=plan)
    try:
        current = read_text(paths.config_file())
    except OSError:
        current = ""
    if current == expected:
        return False
    if binary:
        config.commit(source, secret, socket_path, binary, routing_plan=plan)
    else:
        config.write(source, secret, socket_path, routing_plan=plan)
    return True


def _ensure_ready(st):
    profile = profiles.active(st)
    if not profile:
        raise CommandFailure("no profiles configured")
    profiles.ensure_cache(st, profile)
    source = profiles.source(st, profile)
    if not source:
        raise CommandFailure("profile cache is missing; refresh the profile")
    binary = manager.mihomo_bin()
    if not binary:
        raise CommandFailure("mihomo is not installed")
    changed = _ensure_config(source, st)
    manager_state = manager.ensure_running()
    _runtime(st)["manager"] = manager_state
    # The running core may still be on the previous config (an idle fallback,
    # a config just written for a new profile). Make it read the file before
    # any API call that expects PROXY/AUTO groups to exist.
    groups = {}
    try:
        groups = manager.api().proxies().get("proxies", {})
    except Exception:
        groups = {}
    if changed or "PROXY" not in groups:
        manager.reload_config()


def _clear(st):
    st.setdefault("meta", {})["last_error"] = ""
    st["meta"]["last_error_at"] = 0


def _snapshot_config():
    try:
        return read_text(paths.config_file())
    except OSError:
        return None


def _restore_config(text):
    try:
        if text is None:
            for path in (paths.config_file(), paths.check_file()):
                try:
                    os.unlink(path)
                except OSError:
                    pass
        else:
            atomic_write(paths.config_file(), text, 0o600)
    except Exception:
        pass


def _commit_source(source, st=None):
    secret = state.secret()
    socket_path = paths.socket_file()
    binary = manager.mihomo_bin()
    plan = routing.plan(st) if st is not None else routing.builtin_plan()
    if source:
        if binary:
            config.commit(source, secret, socket_path, binary, routing_plan=plan)
        else:
            config.write(source, secret, socket_path, routing_plan=plan)
    else:
        if binary:
            config.commit_idle(secret, socket_path, binary)
        else:
            config.write_idle(secret, socket_path)


def _activate(st, profile):
    """Persist ``profile`` as active and render its config.

    Returns (previous_state, previous_config) so the caller can roll the whole
    transaction back when the reload fails.
    """
    previous_state = copy.deepcopy(st)
    previous_config = _snapshot_config()
    st["active_profile"] = profile["id"] if profile else ""
    if profile:
        wanted = str(profile.get("last_node") or "AUTO")
        _settings(st)["last_node"] = wanted
        _runtime(st)["selected"] = wanted
        st.setdefault("meta", {})["exit_ip"] = ""
        st["meta"]["exit_ip_at"] = 0
        profiles.ensure_cache(st, profile)
    source = profiles.source(st, profile) if profile else ""
    state.save(st)
    try:
        _commit_source(source, st)
    except Exception:
        state.save(previous_state)
        _restore_config(previous_config)
        raise
    return previous_state, previous_config


def _commit_and_reload(st, previous_state, previous_config):
    if not manager.controller_up():
        return
    try:
        manager.reload_config()
        _reapply_runtime(st)
        state.save(st)
    except Exception:
        state.save(previous_state)
        _restore_config(previous_config)
        try:
            if manager.controller_up():
                manager.reload_config()
        except Exception:
            pass
        raise


def _status(st=None):
    st = st or _load()
    settings = _settings(st)
    runtime = _runtime(st)
    port = _port(st)
    desired = _layers(st)
    active_profile = profiles.active(st)
    active_public = profiles.public(active_profile)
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
        source = _source(st)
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
    rows = _node_rows(names, delays, selected, selected_kind, auto_now)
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
        "profile": active_public,
        "profiles": profiles.listings(st),
        "routing": routing.status(st),
        "subscription": _sub_public(active_profile),
        "nodes": rows,
        "settings": {
            "port": port,
            "capture": desired,
            "mode": state.primary_mode(desired),
            "connect_on_login": bool(settings.get("connect_on_login")),
            "routing": routing.selected(st),
            "last_node": settings.get("last_node") or "AUTO",
        },
        "error": st.get("meta", {}).get("last_error", ""),
        "error_at": st.get("meta", {}).get("last_error_at", 0),
    }


def status():
    return _status(_load())


def connect(mode=None):
    st = _load()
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
    st["meta"]["exit_ip"] = ""
    st["meta"]["exit_ip_at"] = 0
    _clear(st)
    state.save(st)
    return _status(st)


def disconnect():
    st = _load()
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
    st = _load()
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
    st = _load()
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
    # Provider node names may carry a meaningful leading or trailing space
    # ("🇬🇧 Великобритания "). Keep the exact name; only reject an empty one.
    name = str(name or "")
    if not name.strip():
        raise CommandFailure("empty node name")
    st = _load()
    if manager.controller_up():
        names = manager.node_names()
        if name != "AUTO" and name not in names:
            raise CommandFailure("unknown node")
        manager.select_node(name)
        _runtime(st)["selected"] = name
    _settings(st)["last_node"] = name
    profiles.set_last_node(st, name)
    st.setdefault("meta", {})["exit_ip"] = ""
    st["meta"]["exit_ip_at"] = 0
    _clear(st)
    state.save(st)
    return _status(st)


def restore_selection():
    """Put the user's saved node back after the core or the session restarts.

    ``select`` already persists ``last_node``; this reapplies it when mihomo
    comes up on its own (for example the systemd service reconnecting before
    the panel is opened) and the core is sitting on AUTO or on another node.
    Missing nodes fall back to AUTO inside :func:`_select_existing`.
    """
    st = _load()
    if not _runtime(st).get("enabled"):
        return _status(st)
    api_obj = manager.api()
    if not api_obj.is_up():
        return _status(st)
    _select_existing(st, api_obj)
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


def autoconnect(wait=45):
    """Connect on login when the user opted in.

    Idempotent and cheap to call from several bar instances: a non-blocking
    state lock serialises the calls and an already up connection is left
    alone. ``connect_on_login`` off simply skips.
    """
    st = _load()
    if not _settings(st).get("connect_on_login"):
        result = _status(st)
        result["skipped"] = "disabled"
        return result
    try:
        with state.locked(blocking=False):
            return _autoconnect_locked(wait)
    except state.LockBusy:
        result = _status(state.load())
        result["skipped"] = "busy"
        return result


def _autoconnect_locked(wait):
    try:
        seconds = int(wait)
    except (TypeError, ValueError):
        seconds = 45
    seconds = max(1, min(300, seconds))
    deadline = time.time() + seconds
    st = state.load()
    if not st.get("profiles"):
        result = _status(st)
        result["skipped"] = "no-profiles"
        return result
    if _runtime(st).get("enabled") and manager.controller_up():
        configs = {}
        try:
            configs = manager.api().configs()
        except Exception:
            configs = {}
        if any(_capture_active(st, configs).values()):
            result = _status(st)
            result["skipped"] = "connected"
            return result
    last_error = ""
    while time.time() < deadline:
        try:
            result = connect()
        except Exception as exc:
            last_error = str(exc)
        else:
            if result.get("connection", {}).get("enabled"):
                result["skipped"] = ""
                return result
            last_error = str(result.get("error") or "connection is not up")
        remaining = deadline - time.time()
        if remaining <= 0:
            break
        time.sleep(min(2.5, remaining))
    result = _status(state.load())
    result["ok"] = False
    result["skipped"] = ""
    result["error"] = last_error or "autoconnect timed out"
    return result


# ---------------------------------------------------------------- profiles


def profile_list():
    st = _load()
    return {
        "ok": True,
        "profiles": profiles.listings(st),
        "active_profile": st.get("active_profile") or "",
    }


def profile_add_subscription(url):
    url = str(url or "").strip()
    if not url:
        raise CommandFailure("empty subscription url")
    body, headers, _final_url = subscription.fetch(url)
    meta = subscription.metadata(headers, body)
    if meta["format"] != "clash":
        raise CommandFailure("unsupported subscription format: %s" % meta["format"])
    st = _load()
    before_state = copy.deepcopy(st)
    before_config = _snapshot_config()
    profile = profiles.upsert_subscription(st, url, body, headers, meta)
    _import_subscription_routing(st, headers, body, profile)
    try:
        previous_state, previous_config = _activate(st, profile)
        _clear(st)
        if manager.controller_up():
            _commit_and_reload(st, previous_state, previous_config)
        else:
            state.save(st)
    except Exception:
        state.save(before_state)
        _restore_config(before_config)
        raise
    return _status(st)


def profile_use(profile_id):
    st = _load()
    profile = profiles.find(st, profile_id)
    if not profile:
        raise CommandFailure("unknown profile")
    source = profiles.source(st, profile)
    if not source:
        raise CommandFailure("profile has no servers")
    before_state = copy.deepcopy(st)
    before_config = _snapshot_config()
    try:
        previous_state, previous_config = _activate(st, profile)
        _clear(st)
        if manager.controller_up():
            _commit_and_reload(st, previous_state, previous_config)
        else:
            state.save(st)
    except Exception:
        state.save(before_state)
        _restore_config(before_config)
        raise
    return _status(st)


def profile_remove(profile_id):
    st = _load()
    profile = profiles.find(st, profile_id)
    if not profile:
        raise CommandFailure("unknown profile")
    cache_id = profile["id"]
    before_state = copy.deepcopy(st)
    before_config = _snapshot_config()
    remaining = [item for item in st.get("profiles", []) if item.get("id") != profile_id]
    try:
        routing.remove_for_profile(st, profile_id)
        if not remaining:
            _runtime(st)["enabled"] = False
            _teardown(st)
            profiles.drop(st, profile_id)
            previous_state, previous_config = _activate(st, None)
        else:
            profiles.drop(st, profile_id)
            previous_state, previous_config = _activate(st, profiles.active(st))
        _clear(st)
        if manager.controller_up():
            _commit_and_reload(st, previous_state, previous_config)
        else:
            state.save(st)
    except Exception:
        state.save(before_state)
        _restore_config(before_config)
        try:
            if manager.controller_up():
                manager.reload_config()
        except Exception:
            pass
        raise
    profiles.remove_cache(cache_id)
    return _status(st)


def profile_refresh(profile_id=None):
    st = _load()
    profile = profiles.find(st, profile_id) if profile_id else profiles.active(st)
    if not profile:
        raise CommandFailure("unknown profile")
    if profile.get("kind") != "subscription":
        raise CommandFailure("only subscriptions can be refreshed")
    body, headers, _final_url = subscription.fetch(profile["url"])
    meta = subscription.metadata(headers, body)
    if meta["format"] != "clash":
        raise CommandFailure("unsupported subscription format: %s" % meta["format"])
    before_state = copy.deepcopy(st)
    before_config = _snapshot_config()
    active_id = st.get("active_profile") or ""
    updated = profiles.upsert_subscription(st, profile["url"], body, headers, meta)
    routing_outcome = _import_subscription_routing(st, headers, body, updated)
    routing_changed = routing.selected(st) in routing_outcome["changed"]
    try:
        if updated["id"] == active_id:
            previous_state, previous_config = _activate(st, updated)
            _clear(st)
            if manager.controller_up():
                _commit_and_reload(st, previous_state, previous_config)
            else:
                state.save(st)
        elif routing_changed:
            _clear(st)
            _routing_apply(st, before_state, before_config)
        else:
            _clear(st)
            state.save(st)
    except Exception:
        state.save(before_state)
        _restore_config(before_config)
        raise
    result = _status(st)
    result["refreshed"] = updated["id"]
    return result


def profile_refresh_all():
    st = _load()
    subs = [profile for profile in st.get("profiles", []) if profile.get("kind") == "subscription"]
    if not subs:
        raise CommandFailure("no subscriptions configured")
    before_state = copy.deepcopy(st)
    before_config = _snapshot_config()
    updated = []
    failed = []
    routing_changed = False
    for profile in subs:
        try:
            body, headers, _final_url = subscription.fetch(profile["url"])
            meta = subscription.metadata(headers, body)
            if meta["format"] != "clash":
                raise CommandFailure("unsupported subscription format: %s" % meta["format"])
        except Exception as exc:
            failed.append({"id": profile["id"], "error": str(exc)})
            continue
        profiles.upsert_subscription(st, profile["url"], body, headers, meta)
        outcome = _import_subscription_routing(st, headers, body, profile)
        if routing.selected(st) in outcome["changed"]:
            routing_changed = True
        updated.append(profile["id"])
    active_id = st.get("active_profile") or ""
    state.save(st)
    if (updated and active_id in updated or routing_changed) and manager.controller_up():
        try:
            _commit_source(_source(st), st)
            manager.reload_config()
            _reapply_runtime(st)
            state.save(st)
        except Exception as exc:
            state.save(before_state)
            _restore_config(before_config)
            failed.append({"id": active_id, "error": str(exc)})
    result = _status(st)
    result["summary"] = {"updated": updated, "failed": failed}
    return result


def profile_add_links(text):
    if not str(text or "").strip():
        raise CommandFailure("empty vless link")
    st = _load()
    before_state = copy.deepcopy(st)
    before_config = _snapshot_config()
    outcome = profiles.add_links(st, text)
    if outcome["added"] == 0:
        message = "; ".join(outcome["errors"]) or "no valid vless links"
        raise CommandFailure(message[:400])
    try:
        previous_state, previous_config = _activate(st, outcome["profile"])
        _clear(st)
        if manager.controller_up():
            _commit_and_reload(st, previous_state, previous_config)
        else:
            state.save(st)
    except Exception:
        state.save(before_state)
        _restore_config(before_config)
        raise
    result = _status(st)
    result["summary"] = {"added": outcome["added"], "errors": outcome["errors"]}
    return result


def profile_remove_node(profile_id, node):
    st = _load()
    profile = profiles.find(st, profile_id)
    if not profile:
        raise CommandFailure("unknown profile")
    if profile.get("kind") != "manual":
        raise CommandFailure("not a manual profile")
    was_active = (st.get("active_profile") or "") == profile_id
    before_state = copy.deepcopy(st)
    before_config = _snapshot_config()
    try:
        outcome = profiles.remove_node(st, profile_id, node)
        if outcome["dropped"]:
            if not st.get("profiles"):
                _runtime(st)["enabled"] = False
                _teardown(st)
            previous_state, previous_config = _activate(st, profiles.active(st))
            _clear(st)
            if manager.controller_up():
                _commit_and_reload(st, previous_state, previous_config)
            else:
                state.save(st)
        elif was_active:
            target = profiles.find(st, profile_id)
            profiles.ensure_cache(st, target)
            previous_state, previous_config = _activate(st, target)
            _clear(st)
            if manager.controller_up():
                _commit_and_reload(st, previous_state, previous_config)
            else:
                state.save(st)
        else:
            profiles.ensure_cache(st, profiles.find(st, profile_id) or profile)
            _clear(st)
            state.save(st)
    except Exception:
        state.save(before_state)
        _restore_config(before_config)
        raise
    if outcome.get("dropped"):
        profiles.remove_cache(profile_id)
    result = _status(st)
    result["summary"] = {"removed": True}
    return result


# ------------------------------------------------------------- routing


def _routing_apply(st, before_state, before_config):
    try:
        state.save(st)
        # Render even while disconnected: the service starts from this file on
        # the next connect, so a policy change must not wait for a live core.
        active = profiles.active(st)
        source = _source(st) if active else ""
        if source:
            _commit_source(source, st)
        elif not st.get("profiles"):
            _commit_source("", st)
        if not _runtime(st).get("enabled") or not manager.controller_up():
            return
        manager.reload_config()
        _reapply_runtime(st)
        st.setdefault("meta", {})["exit_ip"] = ""
        st["meta"]["exit_ip_at"] = 0
        state.save(st)
    except Exception:
        state.save(before_state)
        _restore_config(before_config)
        try:
            if manager.controller_up():
                manager.reload_config()
        except Exception:
            pass
        raise


def _routing_selection(st, value):
    value = str(value or "").strip()
    if value in routing.BUILTIN_IDS:
        return value
    if routing.find(st, value):
        return value
    raise CommandFailure("unknown routing profile")


def routing_set(profile_id):
    st = _load()
    value = _routing_selection(st, profile_id)
    before_state = copy.deepcopy(st)
    before_config = _snapshot_config()
    _settings(st)["routing"] = value
    st.setdefault("meta", {})["routing_error"] = ""
    _routing_apply(st, before_state, before_config)
    return _status(st)


def routing_import(value):
    value = str(value or "").strip()
    if not value:
        raise CommandFailure("empty routing profile")
    st = _load()
    try:
        profile, _changed = routing.import_value(st, value, source="manual")
    except routing.RoutingError as exc:
        raise CommandFailure(str(exc)) from exc
    st.setdefault("meta", {})["routing_error"] = ""
    # Adding a profile is not the same as enabling it: leave the current
    # policy alone and let the user pick the new row explicitly. Subscription
    # metadata still auto-selects when it arrives, which is the provider's
    # explicit "use this" signal.
    state.save(st)
    result = _status(st)
    result["routing_added"] = profile["id"]
    return result


def routing_remove(profile_id):
    st = _load()
    profile_id = str(profile_id or "").strip()
    if profile_id in routing.BUILTIN_IDS:
        raise CommandFailure("built-in routing cannot be removed")
    before_state = copy.deepcopy(st)
    before_config = _snapshot_config()
    if not routing.remove(st, profile_id):
        raise CommandFailure("unknown routing profile")
    st.setdefault("meta", {})["routing_error"] = ""
    _routing_apply(st, before_state, before_config)
    return _status(st)


def routing_refresh(profile_id=None):
    st = _load()
    before_state = copy.deepcopy(st)
    before_config = _snapshot_config()
    try:
        profile, changed = routing.refresh(st, profile_id)
    except routing.RoutingError as exc:
        raise CommandFailure(str(exc)) from exc
    if routing.selected(st) == profile["id"] and changed:
        _routing_apply(st, before_state, before_config)
    else:
        state.save(st)
    result = _status(st)
    result["summary"] = {"routing_updated": profile["id"] if changed else ""}
    return result


def _import_subscription_routing(st, headers, body, profile):
    """Install routes shipped by a subscription, without failing the profile."""
    before = routing.selected(st)
    outcome = routing.import_candidates(
        st,
        headers,
        body,
        profile.get("id") or "",
        profile.get("provider") or profile.get("name") or "VPN",
    )
    if outcome["errors"]:
        st.setdefault("meta", {})["routing_error"] = "; ".join(outcome["errors"])[:400]
    else:
        st["meta"]["routing_error"] = ""
    installed = [item for item, _changed in outcome["installed"]]
    changed = [item["id"] for item, updated in outcome["installed"] if updated]
    if installed and before == routing.BUILTIN_DEFAULT:
        _settings(st)["routing"] = installed[-1]["id"]
    return {"installed": installed, "changed": changed, "errors": outcome["errors"]}


# ------------------------------------------------- subscription aliases


def subscription_set(url, stdin_url=False):
    return profile_add_subscription(url)


def subscription_refresh():
    st = _load()
    active = profiles.active(st)
    if active and active.get("kind") == "subscription":
        return profile_refresh(active["id"])
    subs = [profile for profile in st.get("profiles", []) if profile.get("kind") == "subscription"]
    if not subs:
        raise CommandFailure("no subscription configured")
    return profile_refresh(subs[0]["id"])


def subscription_remove():
    st = _load()
    active = profiles.active(st)
    if active and active.get("kind") == "subscription":
        return profile_remove(active["id"])
    subs = [profile for profile in st.get("profiles", []) if profile.get("kind") == "subscription"]
    if not subs:
        raise CommandFailure("no subscription configured")
    return profile_remove(subs[0]["id"])


def subscription_show():
    st = _load()
    active = profiles.active(st)
    if not active or active.get("kind") != "subscription":
        subs = [profile for profile in st.get("profiles", []) if profile.get("kind") == "subscription"]
        active = subs[0] if subs else None
    return {"ok": True, "subscription": _sub_public(active)}


def exit_ip():
    st = _load()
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
    st = _load()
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
        if not st.get("profiles"):
            try:
                _commit_source("", st)
                if manager.controller_up():
                    manager.reload_config()
            except Exception:
                pass
        state.save(st)
        state.set_error(str(exc))
    return _status(st)


def settings_get():
    st = _load()
    return {"ok": True, "settings": _status(st)["settings"]}


def settings_set(key, value):
    st = _load()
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
        return routing_set(value)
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
        config.write_idle(secret, paths.socket_file())
    return {"ok": True, "config": str(paths.config_file()), "socket": str(paths.socket_file())}


def doctor():
    result = manager.doctor()
    st = _load()
    checks = result.get("checks", [])
    desired = _layers(st)
    active = _capture_active(st)
    active_profile = profiles.active(st)
    checks.append(
        {
            "id": "profile",
            "ok": bool(active_profile),
            "detail": profiles.public(active_profile)["name"] if active_profile else "none",
        }
    )
    plan = routing.plan(st)
    checks.append(
        {
            "id": "routing",
            "ok": bool(plan.get("rules")),
            "detail": "%s (%d rules)" % (plan.get("name") or "Routing", len(plan.get("rules") or [])),
        }
    )
    checks.append(
        {
            "id": "capture",
            "ok": any(desired.values()),
            "detail": "%s (active: %s)" % (state.capture_summary(desired), state.capture_summary(active)),
        }
    )
    checks.append(
        {
            "id": "listener",
            "ok": bool(active["socks"]),
            "detail": "127.0.0.1:%d" % _port(st) if active["socks"] else "closed",
        }
    )
    if paths.check_file().exists():
        ok, output = config.validate(manager.mihomo_bin(), paths.check_file())
        checks.append({"id": "config_valid", "ok": ok, "detail": tail(output, lines=4) if not ok else "ok"})
    checks.append({"id": "system_proxy", "ok": True, "detail": str(sysproxy.state(_port(st)))})
    checks.append({"id": "tun_caps", "ok": manager.cap_effective(), "detail": "ready" if manager.cap_effective() else "run setup"})
    checks.append({"id": "tun_iface", "ok": True, "detail": "up" if manager.tun_iface() else "down"})
    return {"ok": all(item["ok"] for item in checks if item["id"] in ("mihomo", "controller", "config_valid")), "checks": checks}
