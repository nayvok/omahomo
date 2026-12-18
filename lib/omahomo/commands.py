import copy
import os
import re
import time
from contextlib import contextmanager
from functools import wraps

from . import config, dns as dns_config, manager, nodes, paths, profiles, routing, state, subscription, sysproxy
from .util import CommandError, atomic_write, read_private_text, run_ok, tail

VALID_MODES = ("socks", "system", "tun")
CAPTURE_KEYS = state.CAPTURE_KEYS
UNIT_OUTDATED_ERROR = manager.UNIT_OUTDATED_ERROR


class CommandFailure(RuntimeError):
    pass


_MUTATION_DEPTH = 0


@contextmanager
def mutation_lock():
    """Serialize state-mutating commands across bar instances and the CLI.

    Several widgets (one per monitor), autoconnect and the systemd hook can run
    at once. The state file and the generated config are replaced atomically,
    but a read-modify-write without a shared lock still loses updates. Nested
    calls made by one command (settings -> routing, autoconnect -> connect)
    reuse the same lock.
    """
    global _MUTATION_DEPTH
    if _MUTATION_DEPTH:
        _MUTATION_DEPTH += 1
        try:
            yield
        finally:
            _MUTATION_DEPTH -= 1
        return
    with state.locked(blocking=False):
        _MUTATION_DEPTH += 1
        try:
            yield
        finally:
            _MUTATION_DEPTH -= 1


def mutating(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        with mutation_lock():
            return function(*args, **kwargs)

    return wrapper


def _settings(st):
    value = st.get("settings")
    if not isinstance(value, dict):
        value = {}
        st["settings"] = value
    return value


def _runtime(st):
    value = st.get("runtime")
    if not isinstance(value, dict):
        value = {}
        st["runtime"] = value
    return value


def _meta(st):
    value = st.get("meta")
    if not isinstance(value, dict):
        value = {}
        st["meta"] = value
    return value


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


def _same_boot(st):
    """Whether the saved connection belongs to the running kernel boot."""
    current = state.boot_id()
    if not current:
        # Non-Linux or a constrained sandbox without /proc: do not invent a
        # reboot and risk disconnecting a live session.
        return True
    return str(_runtime(st).get("boot_id") or "") == current


def _session_allowed(st):
    """Whether the saved runtime state may be applied in this boot.

    A real reboot starts from the user's ``connect_on_login`` choice.  A
    service restart inside one boot keeps the connection the user already had,
    even when the login preference is off.
    """
    if not _runtime(st).get("enabled"):
        return False
    return _same_boot(st) or bool(_settings(st).get("connect_on_login"))


def _unit_facts():
    """Read unit state defensively; diagnostics must survive systemctl errors."""
    try:
        facts = manager.unit_facts()
    except Exception:
        return {"active": False, "enabled": False, "pid": 0}
    return facts if isinstance(facts, dict) else {"active": False, "enabled": False, "pid": 0}


def _unit_exists():
    try:
        return bool(manager.unit_exists())
    except Exception:
        return False


def _unit_outdated():
    try:
        return bool(manager.unit_outdated())
    except Exception:
        return False


def _unit_active():
    try:
        return bool(manager.unit_active())
    except Exception:
        return False


def _cap_effective(pid=None):
    try:
        return bool(manager.cap_effective(pid))
    except Exception:
        return False


def _tun_core():
    """Whether a package-installed root-owned core is ready for TUN setup."""
    try:
        return bool(manager.tun_core_bin())
    except Exception:
        return False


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
    disk_schema = state.disk_version()
    schema_pending = 0 < disk_schema < 8
    st = state.load()
    if (
        not schema_pending
        and not profiles.needs_migration(st)
        and not routing.needs_normalize(st)
    ):
        return st
    try:
        with state.locked(blocking=False):
            disk_schema = state.disk_version()
            schema_pending = 0 < disk_schema < 8
            st = state.load()
            if (
                not schema_pending
                and not profiles.needs_migration(st)
                and not routing.needs_normalize(st)
            ):
                return st
            if 0 < disk_schema < 2:
                # Persist the capture migration first so the upgrade to v3
                # leaves a state.json.v2.bak backup of the intermediate schema.
                state.save(st)
            if schema_pending:
                # state.load() already applied the schema-8 DNS migration in
                # memory; save it once so the next call does not repeat it.
                _normalize_state(st)
                state.save(st)
            elif _normalize_state(st):
                state.save(st)
    except state.LockBusy:
        _normalize_state(st)
    return st


def _capture_active(st, configs=None, sys_state=None):
    port = _port(st)
    result = {"socks": False, "system": False, "tun": False}
    try:
        result["tun"] = bool(manager.tun_iface())
    except Exception:
        pass
    try:
        if sys_state is None:
            sys_state = sysproxy.state(port)
        result["system"] = bool(sys_state.get("active"))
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
        return profiles.source(st, profile)
    return ""


def _dns_status(st, source_text=None):
    """Return the effective DNS source and the values the UI should show."""
    settings = _settings(st)
    value = dns_config.normalize(settings.get("dns"))
    profile = profiles.active(st)
    profile_mode = ""
    profile_has_dns = False
    profile_dns_present = False
    profile_values = {}
    if profile:
        if source_text is None:
            try:
                source_text = profiles.source(st, profile)
            except Exception:
                source_text = ""
        profile_mode = config.effective_config_mode(profile, source_text)
        block = config.dns_block(source_text) if source_text else ""
        profile_dns_present = bool(block)
        if profile_mode == "native" and block and dns_config.usable_block(block):
            profile_has_dns = True
            profile_values = dns_config.profile_summary(block)
    effective, warning = dns_config.resolve_mode(value["mode"], profile_has_dns)
    if effective == "system" and _layers(st).get("tun"):
        warning = "system-dns-tun"
    elif (
        value["mode"] == "auto"
        and profile_mode == "native"
        and profile_dns_present
        and not profile_has_dns
    ):
        warning = "profile-dns-unusable"
    result = dict(value)
    result.update(
        {
            "mode": value["mode"],
            "effective": effective,
            "profile_has_dns": profile_has_dns,
            "profile_dns_present": profile_dns_present,
            "profile_config_mode": profile_mode,
            "profile": profile_values,
            "warning": warning,
        }
    )
    return result


def _clean_label(name):
    return str(name or "").strip()


def _node_rows(names, delays, selected, selected_kind, auto_now="", include_auto=True, summaries=None):
    summaries = summaries if isinstance(summaries, dict) else {}
    rows = []
    if include_auto:
        rows.append(
            {
                "name": "AUTO",
                "label": "Auto",
                "kind": "auto",
                "delay": int(delays.get(auto_now, 0) or 0) if selected_kind == "auto" else 0,
                "current": selected_kind == "auto",
            }
        )
    for name in names:
        if name == "AUTO":
            continue
        info = summaries.get(name) or {}
        rows.append(
            {
                "name": name,
                "label": _clean_label(name),
                "kind": "node",
                "delay": int(delays.get(name, 0) or 0),
                "current": selected_kind == "node" and selected == name,
                "type": str(info.get("type") or ""),
                "network": str(info.get("network") or ""),
                "tls": bool(info.get("tls")),
                "reality": bool(info.get("reality")),
            }
        )
    return rows


def _main_group(st, groups=None):
    profile = profiles.active(st)
    if not profile:
        return "PROXY"
    source = profiles.source(st, profile)
    if config.effective_config_mode(profile, source) != "native":
        return "PROXY"
    groups = [
        item for item in groups if isinstance(item, dict)
    ] if isinstance(groups, list) else []
    target = config.last_match_target(source)
    names = [item.get("name") for item in groups if item.get("name")]
    if target and (not names or target in names):
        return target
    if groups:
        if any(item.get("name") == "PROXY" for item in groups):
            return "PROXY"
        for item in groups:
            if item.get("selectable") and item.get("name") != "GLOBAL":
                return item["name"]
        if groups:
            return groups[0]["name"]
    return "PROXY"


def _group_members(group_name):
    info = manager.group(group_name)
    if not isinstance(info, dict):
        return []
    members = info.get("all")
    return list(members) if isinstance(members, list) else []


def _select_existing(st, api_obj):
    if not api_obj:
        return str(_settings(st).get("last_node") or "AUTO")
    groups = manager.groups()
    main = _main_group(st, groups if isinstance(groups, list) else [])
    members = _group_members(main)
    names = manager.node_names(main)
    if not isinstance(names, list):
        names = []
    profile = profiles.active(st)
    selected_map = profile.get("selected") if isinstance(profile, dict) else {}
    selected_map = selected_map if isinstance(selected_map, dict) else {}
    wanted = str(selected_map.get(main) or _settings(st).get("last_node") or "AUTO")
    if wanted == "AUTO" and "AUTO" not in members:
        wanted = names[0] if names else ""
    if wanted not in names and wanted != "AUTO":
        wanted = "AUTO" if ("AUTO" in members or not members) else (names[0] if names else "")
    if wanted:
        try:
            manager.select_node(wanted, main)
        except Exception:
            pass
    _settings(st)["last_node"] = wanted
    _runtime(st)["selected"] = wanted
    if isinstance(profile, dict):
        profile["last_group"] = main
        profile["last_node"] = wanted
        if wanted:
            selected_map[main] = wanted
        profile["selected"] = selected_map
    # Restore the other selector groups as well. A provider may route some
    # rules into a separate media/region group; those choices are part of the
    # profile too.
    proxies = manager.proxies_map()
    if not isinstance(proxies, dict):
        proxies = {}
    for group_name, node in list(selected_map.items()):
        if group_name == main:
            continue
        info = proxies.get(group_name) or {}
        if info.get("type") != "Selector" or node not in (info.get("all") or []):
            selected_map.pop(group_name, None)
            continue
        try:
            manager.select_node(node, group_name)
        except Exception:
            continue
    return wanted


def _disable_system(st, port):
    # Only restore a snapshot we created. A matching gsettings value is not
    # proof of ownership: 127.0.0.1:7890 is a very common user proxy, and
    # reconcile() must never turn that off or wipe the user's proxy env vars.
    snap = st.get("sysproxy")
    if isinstance(snap, dict) and snap:
        sysproxy.disable(snap)
    st["sysproxy"] = None


def _enable_system(st, port):
    current = sysproxy.state(port)
    snap = st.get("sysproxy")
    if not isinstance(snap, dict) or not snap:
        # Capture what the user had before we touch gsettings/environment.
        snap = sysproxy.snapshot()
    if current.get("active"):
        st["sysproxy"] = snap
        return
    try:
        st["sysproxy"] = sysproxy.enable(port, previous=snap)
        active = sysproxy.state(port).get("active")
    except Exception:
        # Keep the snapshot when the rollback itself failed: disconnect or a
        # retry still needs it to restore the desktop proxy later.
        st["sysproxy"] = None if _cleanup_system(snap) else snap
        raise
    if not active:
        st["sysproxy"] = None if _cleanup_system(snap) else snap
        raise CommandFailure("system proxy could not be enabled")


def _cleanup_system(snap):
    """Remove every proxy setting an interrupted ``enable`` may have written.

    Returns True when the desktop was restored. A failed restore must leave
    ``st["sysproxy"]`` pointing at the snapshot so a later disconnect retries.
    """
    try:
        sysproxy.disable(snap)
    except Exception:
        return False
    return True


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
            if not manager.tun_iface() and _cap_effective() and not _unit_outdated():
                manager.set_tun(True)
        elif manager.tun_iface():
            manager.set_tun(False)
    except Exception:
        pass
    try:
        if previous["system"]:
            st["sysproxy"] = copy.deepcopy(snapshot)
            _enable_system(st, port)
        else:
            # A failed attempt may have enabled the system proxy.  Remove it
            # with the snapshot created by that attempt; replacing the record
            # with the pre-attempt one first would make _disable_system a
            # no-op and leave the desktop pointing at the local port.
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
    if layers["tun"] and _unit_outdated():
        raise CommandFailure(UNIT_OUTDATED_ERROR)
    if layers["tun"] and not _cap_effective():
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
            _drop_connections()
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
    _meta(st)["exit_ip"] = ""
    _meta(st)["exit_ip_at"] = 0
    return layers


def _drop_connections():
    """Close accepted sockets that outlive the listener.

    Mihomo keeps established connections alive after the mixed port is set to
    zero, so an app with its own proxy setting (Telegram) can keep browsing
    through a port that no longer accepts new connections. Closing them is the
    only way to make a disconnect immediate for those apps.
    """
    try:
        manager.api().close_connections()
    except Exception:
        pass


def _teardown(st):
    """Best-effort teardown; returns the failures instead of hiding them."""
    errors = []
    try:
        if manager.tun_iface():
            manager.set_tun(False)
    except Exception as exc:
        errors.append("TUN: %s" % exc)
    system_failed = False
    try:
        _disable_system(st, _port(st))
    except Exception as exc:
        system_failed = True
        errors.append("system proxy: %s" % exc)
    try:
        # Keep the listener alive if the system proxy still points at it;
        # closing it would leave the desktop with a dead proxy.
        if not system_failed and manager.controller_up():
            manager.set_mixed_port(0)
            _drop_connections()
    except Exception as exc:
        errors.append("listener: %s" % exc)
    return errors


def _raise_teardown_failure(st_before, errors):
    """Abort a command that also had to disconnect, without hiding the failure.

    The state passed in is the last consistent snapshot; the layer teardown
    may have already changed live settings, so keep the snapshot (and its
    sysproxy ownership record) and report why the command did not complete.
    """
    message = ("could not turn off: " + "; ".join(errors))[:600]
    _meta(st_before)["last_error"] = message
    _meta(st_before)["last_error_at"] = int(time.time())
    state.save(st_before)
    raise CommandFailure(message)


def _reapply_runtime(st):
    if not _session_allowed(st):
        return
    api_obj = manager.api()
    if not api_obj.is_up():
        return
    manager.set_rule_mode()
    _select_existing(st, api_obj)
    _apply_capture(st, _layers(st))


def _render_pair(source, st=None):
    secret = state.secret()
    socket_path = paths.socket_file()
    profile = profiles.active(st) if st is not None else None
    plan = routing.plan(st) if st is not None else routing.builtin_plan()
    settings = _settings(st) if st is not None else {}
    return config.render(
        source,
        secret,
        socket_path,
        profile=profile,
        settings=settings,
        routing_plan=plan,
    )


def _core_bin():
    """A usable core: the user/package binary or the current service's copy."""
    return manager.mihomo_bin() or manager.service_core_bin()


def _ensure_config(source, st=None):
    binary = _core_bin()
    expected, check_text = _render_pair(source, st)
    try:
        current = read_private_text(paths.config_file(), 16 * 1024 * 1024)
    except OSError:
        current = ""
    if current == expected:
        return False
    if binary:
        config.commit_text(expected, check_text, binary)
    else:
        config.write_text(expected, check_text)
    return True


def _ensure_ready(st):
    profile = profiles.active(st)
    if not profile:
        raise CommandFailure("no profiles configured")
    profiles.ensure_cache(st, profile)
    source = profiles.source(st, profile)
    if not source:
        raise CommandFailure("profile cache is missing; refresh the profile")
    binary = _core_bin()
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
    if changed or not groups:
        manager.reload_config()


def _clear(st):
    _meta(st)["last_error"] = ""
    _meta(st)["last_error_at"] = 0


def _snapshot_config():
    try:
        return read_private_text(paths.config_file(), 16 * 1024 * 1024)
    except OSError:
        return None


def _cache_snapshot(profile_id):
    try:
        return read_private_text(paths.profile_file(profile_id), 16 * 1024 * 1024)
    except (OSError, ValueError):
        return None


def _restore_cache(profile_id, text):
    try:
        path = paths.profile_file(profile_id)
    except ValueError:
        return
    try:
        if text is None:
            try:
                path.unlink()
            except OSError:
                pass
        else:
            atomic_write(path, text, 0o600)
    except OSError:
        pass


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
            # The failed candidate is still in the check copy. Remove it so
            # diagnostics does not report the rolled-back runtime config using
            # the rejected candidate.
            try:
                os.unlink(paths.check_file())
            except OSError:
                pass
    except Exception:
        pass


def _commit_source(source, st=None):
    binary = _core_bin()
    if source:
        text, check_text = _render_pair(source, st)
        if binary:
            config.commit_text(text, check_text, binary)
        else:
            config.write_text(text, check_text)
    else:
        secret = state.secret()
        socket_path = paths.socket_file()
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
        _meta(st)["exit_ip"] = ""
        _meta(st)["exit_ip_at"] = 0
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


def _reload_quietly():
    """Best-effort reload after a rollback restored the previous config file."""
    try:
        if manager.controller_up():
            manager.reload_config()
    except Exception:
        pass


def _rollback_refresh(before_state, before_config, caches_before):
    """Undo a multi-profile refresh: state, config, caches and the core."""
    state.save(before_state)
    _restore_config(before_config)
    for profile_id, cached in caches_before.items():
        _restore_cache(profile_id, cached)
    _reload_quietly()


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
    groups = []
    main_group = "PROXY"
    include_auto = True
    source_text = _source(st) if active_profile else ""
    selected = str(runtime.get("selected") or settings.get("last_node") or "AUTO")
    selected_kind = "auto" if selected == "AUTO" else "node"
    auto_now = ""
    core_version = ""
    if api_up:
        try:
            configs = manager.api().configs()
            delays = manager.node_delays()
            groups = manager.groups()
            if not isinstance(groups, list):
                groups = []
            main_group = _main_group(st, groups)
            members = _group_members(main_group)
            include_auto = "AUTO" in members or not groups
            names = manager.node_names(main_group)
            if not isinstance(names, list):
                names = []
            now, auto_now = manager.current_node(main_group)
            core_version = str(manager.api().version().get("version", ""))
            if now == "AUTO":
                selected_kind = "auto"
                selected = "AUTO"
            elif now:
                selected_kind = "node"
                selected = now
        except Exception:
            api_up = False
    if not names and source_text:
        names = [name for name in config.proxy_names(source_text) if name != "AUTO"]
    for item in groups:
        item["main"] = item.get("name") == main_group
    main_group_selectable = next(
        (bool(item.get("selectable")) for item in groups if item.get("name") == main_group),
        True,
    )
    try:
        mixed_port = int(configs.get("mixed-port", 0) or 0)
    except (TypeError, ValueError):
        mixed_port = 0
    try:
        sys_state = sysproxy.state(port)
    except Exception:
        sys_state = {"mode": "", "host": "", "port": 0, "active": False}
    active = _capture_active(st, configs if api_up else None, sys_state)
    enabled = bool(runtime.get("enabled")) and api_up and any(active.values())
    summaries = config.proxy_summaries(source_text) if source_text else {}
    rows = _node_rows(
        names, delays, selected, selected_kind, auto_now,
        include_auto=include_auto, summaries=summaries,
    )
    routing_status = routing.status(st)
    provider_rules = bool(active_profile and config.has_provider_rules(source_text))
    provider_available = bool(
        provider_rules
        and active_profile.get("kind") != "manual"
        and not config.has_proxy_providers(source_text)
        and config.proxy_names(source_text)
    )
    effective_mode = (
        config.effective_config_mode(active_profile, source_text)
        if active_profile
        else "managed"
    )
    routing_status["source"] = (
        "provider" if effective_mode == "native" and provider_rules else "managed"
    )
    routing_status["provider_available"] = provider_available
    routing_status["provider_selected"] = routing_status["source"] == "provider"
    if active_public:
        active_public["config_mode"] = effective_mode
    unit_facts = _unit_facts()
    unit_active = bool(unit_facts.get("active"))
    unit_enabled = bool(unit_facts.get("enabled"))
    unit_outdated = _unit_outdated()
    caps = _cap_effective(unit_facts.get("pid")) if api_up and not unit_outdated else False
    dns_status = _dns_status(st, source_text)
    return {
        "ok": True,
        "generated_at": int(time.time()),
        "core": {
            "installed": bool(_core_bin()),
            "tun_core": _tun_core(),
            "version": core_version if api_up else "",
            "running": bool(api_up),
            "manager": "systemd" if unit_active else "process",
            "unit": manager.unit_name(),
            "unit_active": unit_active,
            "unit_enabled": unit_enabled,
            "unit_outdated": unit_outdated,
            "tun_caps": bool(caps),
            "tun_iface": manager.tun_iface(),
        },
        "connection": {
            "enabled": enabled,
            "desired": _session_allowed(st),
            "capture": desired,
            "capture_active": active,
            "capture_summary": state.capture_summary(desired),
            "capture_active_summary": state.capture_summary(active),
            "port": port,
            "mixed_port": mixed_port,
            "mode": configs.get("mode") or "rule",
            "selected": selected,
            "selected_kind": selected_kind,
            "selected_group": main_group,
            "auto_now": auto_now,
            "exit_ip": _meta(st).get("exit_ip", ""),
            "system_proxy": sys_state,
        },
        "profile": active_public,
        "profiles": profiles.listings(st),
        "routing": routing_status,
        "dns": dns_status,
        "subscription": _sub_public(active_profile),
        "nodes": rows,
        "groups": groups,
        "main_group": main_group,
        "main_group_selectable": main_group_selectable,
        "group_count": len(names) + (1 if include_auto else 0),
        "settings": {
            "port": port,
            "capture": desired,
            "mode": state.primary_mode(desired),
            "connect_on_login": bool(settings.get("connect_on_login")),
            "routing": routing.selected(st),
            "last_node": settings.get("last_node") or "AUTO",
            "tun_stack": settings.get("tun_stack") or "gvisor",
            "tun_mtu": int(settings.get("tun_mtu") or 1500),
            "tun_strict_route": bool(settings.get("tun_strict_route", True)),
            "dns": dns_status,
            "ipv6": bool(settings.get("ipv6", True)),
        },
        "error": _meta(st).get("last_error", ""),
        "error_at": _meta(st).get("last_error_at", 0),
    }


def status():
    return _status(_load())


def groups():
    st = _load()
    if not manager.controller_up():
        return {"ok": True, "groups": [], "main_group": "PROXY", "nodes": []}
    items = manager.groups()
    main = _main_group(st, items)
    for item in items:
        item["main"] = item.get("name") == main
    return {
        "ok": True,
        "groups": items,
        "main_group": main,
        "nodes": manager.node_names(main),
    }


@mutating
def connect(mode=None):
    st = _load()
    if mode is not None and mode not in VALID_MODES:
        raise CommandFailure("unknown capture mode")
    layers = state.layers_from_mode(mode) if mode else _layers(st)
    _ensure_ready(st)
    port = _port(st)
    # Record what was live before this attempt changes anything. A failure
    # after the listener is opened must not leave a half-connected stack.
    previous = _capture_active(st)
    snapshot = copy.deepcopy(st.get("sysproxy"))
    try:
        manager.set_rule_mode()
        manager.set_mixed_port(port)
        api_obj = manager.api()
        _select_existing(st, api_obj)
        _apply_capture(st, layers, previous, snapshot)
    except Exception:
        # _apply_capture already restored ``previous``. Tearing the restored
        # session down would turn a failed mode switch into a disconnect.
        if any(previous.values()):
            _runtime(st)["enabled"] = True
            _runtime(st)["boot_id"] = state.boot_id()
        else:
            _teardown(st)
            _runtime(st)["enabled"] = False
        state.save(st)
        raise
    _runtime(st)["enabled"] = True
    _runtime(st)["boot_id"] = state.boot_id()
    # _ensure_ready already recorded how the core was started. Asking systemd
    # again here would turn a transient systemctl failure into an error after
    # the capture is already live, leaving the state file saying disconnected.
    _runtime(st)["manager"] = str(_runtime(st).get("manager") or "process")
    _meta(st)["exit_ip"] = ""
    _meta(st)["exit_ip_at"] = 0
    _clear(st)
    state.save(st)
    return _status(st)


@mutating
def disconnect():
    st = _load()
    errors = _teardown(st)
    if errors:
        # Never claim that the VPN is off while a layer is still active.
        _runtime(st)["enabled"] = True
        _meta(st)["last_error"] = ("could not turn off: " + "; ".join(errors))[:600]
        _meta(st)["last_error_at"] = int(time.time())
        state.save(st)
        raise CommandFailure("could not turn off: " + "; ".join(errors))
    _runtime(st)["enabled"] = False
    _meta(st)["exit_ip"] = ""
    _meta(st)["exit_ip_at"] = 0
    _clear(st)
    state.save(st)
    return _status(st)


@mutating
def set_capture(value):
    layers = state.normalize_layers(value)
    if not any(layers.values()):
        raise CommandFailure("at least one capture layer must stay enabled")
    st = _load()
    if layers["system"] and not layers["socks"]:
        layers["socks"] = True
    if layers["tun"] and _unit_outdated():
        raise CommandFailure(UNIT_OUTDATED_ERROR)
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


@mutating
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


@mutating
def select(name, group_name=None):
    # Provider node names may carry a meaningful leading or trailing space
    # ("🇬🇧 Великобритания "). Keep the exact name; only reject an empty one.
    name = str(name or "")
    if not name.strip():
        raise CommandFailure("empty node name")
    st = _load()
    profile = profiles.active(st)
    main = "PROXY"
    groups = []
    if manager.controller_up():
        groups = manager.groups()
        main = _main_group(st, groups)
    chosen_group = str(group_name or main)
    if manager.controller_up():
        info = manager.group(chosen_group)
        info = info if isinstance(info, dict) else {}
        all_members = info.get("all")
        members = list(all_members) if isinstance(all_members, list) else []
        if not members:
            fallback_names = manager.node_names(chosen_group)
            members = list(fallback_names) if isinstance(fallback_names, list) else []
        if name != "AUTO" and name not in members:
            raise CommandFailure("unknown node")
        if info.get("type") and info.get("type") != "Selector":
            raise CommandFailure("this group selects a server automatically")
        manager.select_node(name, chosen_group)
    if chosen_group == main:
        _runtime(st)["selected"] = name
        _settings(st)["last_node"] = name
    if isinstance(profile, dict):
        selected = profile.get("selected")
        if not isinstance(selected, dict):
            selected = {}
        selected[chosen_group] = name
        profile["selected"] = selected
        if chosen_group == main:
            profile["last_group"] = main
            profile["last_node"] = name
    _meta(st)["exit_ip"] = ""
    _meta(st)["exit_ip_at"] = 0
    _clear(st)
    state.save(st)
    return _status(st)


@mutating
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
    st = _load()
    main = _main_group(st, manager.groups())
    try:
        delays = manager.test_all(main)
    except Exception:
        delays = {}
        names = manager.node_names(main)
        for name in names[:80]:
            try:
                value = manager.api().node_delay(name)
            except Exception:
                continue
            try:
                delay = int(value.get("delay") or 0)
            except (AttributeError, TypeError, ValueError):
                continue
            if delay > 0:
                delays[name] = delay
    result = _status(st)
    result["delays"] = {k: int(v) for k, v in delays.items() if str(v).isdigit()}
    return result


def probe():
    """Measure the currently selected node and persist the result.

    The panel calls this once when it opens.  Testing all servers on every
    login would be needlessly expensive; one request keeps the visible row
    fresh after a reboot without turning into a background load test.
    """
    if not manager.controller_up():
        raise CommandFailure("mihomo is not running")
    st = _load()
    try:
        groups = manager.groups()
    except Exception:
        groups = []
    main = _main_group(st, groups if isinstance(groups, list) else [])
    target = ""
    try:
        now, auto_now = manager.current_node(main)
        target = str(auto_now or "") if now == "AUTO" else str(now or "")
    except Exception:
        target = ""
    if target and target not in ("AUTO", "DIRECT", "REJECT"):
        try:
            manager.api().node_delay(target)
        except Exception:
            pass
    result = _status(st)
    result["probed"] = target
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
        with mutation_lock():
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


def profile_source(profile_id):
    st = _load()
    profile = profiles.find(st, profile_id)
    if not profile:
        raise CommandFailure("unknown profile")
    source = profiles.source(st, profile)
    if not source:
        raise CommandFailure("profile cache is missing")
    return {
        "ok": True,
        "profile": profiles.public(profile),
        "source": source,
    }


def _prepare_subscription(body):
    """Return a mihomo YAML source, its format and node count.

    Some providers only include transports such as XHTTP in their Xray link
    response, while their mihomo YAML silently omits those servers.  The link
    response is therefore preferred; a YAML response still works unchanged.
    """
    fmt = config.detect_format(body)
    if fmt == "links":
        parsed, errors = nodes.parse_links(body)
        if not parsed:
            detail = (": %s" % errors[0]) if errors else ""
            raise CommandFailure("subscription links have no usable servers" + detail)
        # Provider lists regularly mix transports. Keeping the supported nodes
        # is better than rejecting the whole response and losing XHTTP nodes.
        return nodes.proxies_block(parsed), "links", len(parsed), errors[:8]
    if fmt == "clash":
        body, _ = config.sanitize_proxy_names(body)
        return body, "clash", len(config.proxy_names(body)), []
    raise CommandFailure("unsupported subscription format: %s" % fmt)


def _subscription_request(st, url, use_proxy, user_agent, etag="", last_modified=""):
    port = _port(st) if use_proxy and manager.controller_up() else None
    body, headers, final_url = subscription.fetch(
        url,
        etag=etag,
        last_modified=last_modified,
        via_proxy=port,
        user_agent=user_agent,
    )
    if body is None:
        return None
    source, fmt, count, parse_errors = _prepare_subscription(body)
    meta = subscription.metadata(headers, body)
    meta["format"] = fmt
    meta["node_count"] = count
    meta["fetch_mode"] = fmt
    meta["parse_errors"] = parse_errors
    return {
        "body": body,
        "source": source,
        "headers": headers,
        "final_url": final_url,
        "meta": meta,
        "format": fmt,
        "count": count,
        "parse_errors": parse_errors,
    }


def _fetch_subscription_source(st, profile):
    """Fetch a subscription, preferring the complete Xray link list.

    Some providers serve a reduced mihomo YAML and only include transports
    such as XHTTP in their link response.  If the link list cannot be parsed,
    the provider's mihomo YAML is still accepted.
    """
    url = str(profile.get("url") or "")
    use_proxy = bool(profile.get("use_proxy"))
    stored_mode = str(profile.get("fetch_mode") or "")
    format_name = str(profile.get("format") or "")
    mode = stored_mode or "links"
    user_agent = (
        subscription.MIHOMO_USER_AGENT
        if mode == "clash"
        else subscription.LINK_USER_AGENT
    )
    same_mode = format_name == mode
    try:
        result = _subscription_request(
            st,
            url,
            use_proxy,
            user_agent,
            str(profile.get("etag") or "") if same_mode else "",
            str(profile.get("last_modified") or "") if same_mode else "",
        )
    except CommandFailure:
        if user_agent == subscription.LINK_USER_AGENT:
            result = _subscription_request(
                st, url, use_proxy, subscription.MIHOMO_USER_AGENT
            )
        else:
            raise
    if result is None:
        return None, None, {}, "", None
    return result["body"], result["source"], result["headers"], result["final_url"], result["meta"]


@mutating
def profile_add_subscription(
    url,
    use_proxy=False,
    name="",
    auto_update=True,
    interval_hours=None,
    activate=True,
):
    url = str(url or "").strip()
    if not url:
        raise CommandFailure("empty subscription url")
    st = _load()
    body, source, headers, _final_url, meta = _fetch_subscription_source(
        st, {"url": url, "use_proxy": use_proxy}
    )
    if source is None:
        raise CommandFailure("subscription returned no content")
    before_state = copy.deepcopy(st)
    before_config = _snapshot_config()
    cache_before = _cache_snapshot(profiles.id_for_url(url))
    try:
        profile = profiles.upsert_subscription(st, url, source, headers, meta)
        profile["use_proxy"] = bool(use_proxy)
        profile["auto_update"] = bool(auto_update)
        if str(name or "").strip():
            profiles.rename(st, profile["id"], name)
        if interval_hours is not None:
            profiles.set_options(st, profile["id"], {"interval_hours": interval_hours})
        # ``None`` means the caller did not decide; adding a profile is meant
        # to make it usable immediately unless the caller explicitly opts out.
        should_activate = True if activate is None else bool(activate)
        if should_activate:
            previous_state, previous_config = _activate(st, profile)
            _clear(st)
            if manager.controller_up():
                _commit_and_reload(st, previous_state, previous_config)
            else:
                state.save(st)
        else:
            _clear(st)
            state.save(st)
    except Exception:
        state.save(before_state)
        _restore_config(before_config)
        _restore_cache(profiles.id_for_url(url), cache_before)
        raise
    result = _status(st)
    result["summary"] = {
        "kind": "subscription",
        "id": profile["id"],
        "added": 1,
        "errors": list((meta or {}).get("parse_errors") or []),
        "name": profile.get("name") or "",
        "activated": bool(st.get("active_profile") == profile["id"]),
    }
    return result


@mutating
def profile_add_yaml(body, name=""):
    body, _ = config.sanitize_proxy_names(str(body or ""))
    st = _load()
    before_state = copy.deepcopy(st)
    before_config = _snapshot_config()
    before_profiles = copy.deepcopy(st.get("profiles") or [])
    cache_before = _cache_snapshot(profiles.id_for_yaml(str(body or "")))
    try:
        profile = profiles.add_yaml(st, body, name=name)
        previous_state, previous_config = _activate(st, profile)
        _clear(st)
        if manager.controller_up():
            _commit_and_reload(st, previous_state, previous_config)
        else:
            state.save(st)
    except Exception:
        st["profiles"] = before_profiles
        state.save(before_state)
        _restore_config(before_config)
        _restore_cache(profiles.id_for_yaml(str(body or "")), cache_before)
        raise
    result = _status(st)
    result["summary"] = {
        "kind": "yaml",
        "id": profile["id"],
        "added": 1,
        "errors": [],
        "name": profile.get("name") or "",
        "activated": bool(st.get("active_profile") == profile["id"]),
    }
    return result


@mutating
def profile_add_auto(body):
    """Add whatever the user pasted: a subscription, links or a YAML profile."""
    text = str(body or "").strip()
    if not text:
        raise CommandFailure("empty input")
    kind = profiles.detect_input(text)
    if kind == "subscription":
        return profile_add_subscription(text)
    if kind == "yaml":
        return profile_add_yaml(text)
    if kind == "links":
        return profile_add_links(text)
    raise CommandFailure("input is neither a subscription, a server link, nor a YAML profile")


@mutating
def profile_set_source(profile_id, body):
    st = _load()
    profile = profiles.find(st, profile_id)
    if not profile:
        raise CommandFailure("unknown profile")
    if profile.get("kind") != "local":
        raise CommandFailure("only local profiles can be edited")
    before_state = copy.deepcopy(st)
    before_config = _snapshot_config()
    cache_before = _cache_snapshot(profile_id)
    try:
        updated = profiles.set_source(st, profile_id, body)
        if st.get("active_profile") == profile_id:
            previous_state, previous_config = _activate(st, updated)
            _clear(st)
            if manager.controller_up():
                _commit_and_reload(st, previous_state, previous_config)
            else:
                state.save(st)
        else:
            _clear(st)
            state.save(st)
    except Exception:
        state.save(before_state)
        _restore_config(before_config)
        _restore_cache(profile_id, cache_before)
        raise
    return _status(st)


@mutating
def profile_rename(profile_id, name):
    st = _load()
    before = copy.deepcopy(st)
    try:
        profiles.rename(st, profile_id, name)
        state.save(st)
    except Exception:
        state.save(before)
        raise
    return _status(st)


@mutating
def profile_set_options(profile_id, options):
    st = _load()
    before_state = copy.deepcopy(st)
    before_config = _snapshot_config()
    try:
        updated = profiles.set_options(st, profile_id, options)
        if st.get("active_profile") == profile_id and "config_mode" in (options or {}):
            previous_state, previous_config = _activate(st, updated)
            _clear(st)
            if manager.controller_up():
                _commit_and_reload(st, previous_state, previous_config)
            else:
                state.save(st)
        else:
            state.save(st)
    except Exception:
        state.save(before_state)
        _restore_config(before_config)
        raise
    return _status(st)


@mutating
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


@mutating
def profile_remove(profile_id):
    st = _load()
    profile = profiles.find(st, profile_id)
    if not profile:
        raise CommandFailure("unknown profile")
    cache_id = profile["id"]
    before_state = copy.deepcopy(st)
    before_config = _snapshot_config()
    remaining = [item for item in st.get("profiles", []) if item.get("id") != profile_id]
    if not remaining:
        errors = _teardown(st)
        if errors:
            _raise_teardown_failure(before_state, errors)
        _runtime(st)["enabled"] = False
    try:
        if not remaining:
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


@mutating
def profile_refresh(profile_id=None):
    st = _load()
    profile = profiles.find(st, profile_id) if profile_id else profiles.active(st)
    if not profile:
        raise CommandFailure("unknown profile")
    if profile.get("kind") != "subscription":
        raise CommandFailure("only subscriptions can be refreshed")
    body, source, headers, _final_url, meta = _fetch_subscription_source(st, profile)
    if source is None:
        # The source did not change, so the refresh succeeded: an error from
        # an earlier attempt must not keep the panel red.
        profile["last_checked"] = int(time.time())
        _clear(st)
        state.save(st)
        result = _status(st)
        result["refreshed"] = profile["id"]
        result["not_modified"] = True
        return result
    before_state = copy.deepcopy(st)
    before_config = _snapshot_config()
    cache_before = _cache_snapshot(profile["id"])
    active_id = st.get("active_profile") or ""
    try:
        updated = profiles.upsert_subscription(st, profile["url"], source, headers, meta)
        if updated["id"] == active_id:
            previous_state, previous_config = _activate(st, updated)
            _clear(st)
            if manager.controller_up():
                _commit_and_reload(st, previous_state, previous_config)
            else:
                state.save(st)
        else:
            _clear(st)
            state.save(st)
    except Exception:
        state.save(before_state)
        _restore_config(before_config)
        _restore_cache(profile["id"], cache_before)
        _reload_quietly()
        raise
    result = _status(st)
    result["refreshed"] = updated["id"]
    return result


@mutating
def profile_refresh_all():
    st = _load()
    subs = [profile for profile in st.get("profiles", []) if profile.get("kind") == "subscription"]
    if not subs:
        raise CommandFailure("no subscriptions configured")
    before_state = copy.deepcopy(st)
    before_config = _snapshot_config()
    caches_before = {item["id"]: _cache_snapshot(item["id"]) for item in subs}
    updated = []
    failed = []
    try:
        for profile in subs:
            try:
                _body, source, headers, _final_url, meta = _fetch_subscription_source(st, profile)
                if source is None:
                    profile["last_checked"] = int(time.time())
                    continue
            except Exception as exc:
                failed.append({"id": profile["id"], "error": str(exc)})
                continue
            profiles.upsert_subscription(st, profile["url"], source, headers, meta)
            updated.append(profile["id"])
        active_id = st.get("active_profile") or ""
        state.save(st)
    except Exception:
        _rollback_refresh(before_state, before_config, caches_before)
        raise
    if bool(updated) and active_id in updated and manager.controller_up():
        try:
            _commit_source(_source(st), st)
            manager.reload_config()
            _reapply_runtime(st)
            _meta(st)["exit_ip"] = ""
            _meta(st)["exit_ip_at"] = 0
            state.save(st)
        except Exception as exc:
            _rollback_refresh(before_state, before_config, caches_before)
            rolled_back = list(updated)
            updated = []
            for profile_id in rolled_back:
                failed.append({"id": profile_id, "error": str(exc)})
            st = copy.deepcopy(before_state)
    result = _status(st)
    result["summary"] = {"updated": updated, "failed": failed}
    return result


def _refresh_routing_due(st, now, boot, forced):
    """Check due routing YAML profiles and apply the selected one if changed."""
    before_state = copy.deepcopy(st)
    before_config = _snapshot_config()
    result = routing.refresh_due(st, now=now, force=forced)
    if not result["checked"] and not result["failed"]:
        return result
    active = routing.selected(st)
    selected_changed = active in result["updated"]
    try:
        state.save(st)
        if selected_changed:
            _routing_apply(st, before_state, before_config)
        if forced and not result["failed"]:
            _meta(st)["startup_routing_refresh_boot"] = boot
            state.save(st)
    except Exception as exc:
        state.save(before_state)
        _restore_config(before_config)
        # The caller builds its status document from this mapping; keep the
        # in-memory state in step with the rollback on disk.
        st.clear()
        st.update(copy.deepcopy(before_state))
        rolled_back = list(result["updated"])
        result["updated"] = []
        for profile_id in rolled_back:
            result["failed"].append({"id": profile_id, "error": str(exc)})
        if not rolled_back:
            result["failed"].append({"id": active, "error": str(exc)})
    return result


@mutating
def profile_refresh_due(startup=False):
    """Refresh due subscriptions and routing YAML sources.

    Routing profiles are checked in the same background cycle so the panel
    needs only one timer and one helper process.  The two halves keep separate
    transactions: a broken routing source must not roll back subscriptions.
    """
    st = _load()
    now = int(time.time())
    boot = state.boot_id()
    state_meta = _meta(st)
    # On the first bar start after a real boot, fetch auto-updating
    # subscriptions even when their normal interval has not elapsed.  The
    # marker lives in state so a shell restart later in the same boot does not
    # hammer the provider; a failed fetch leaves it unset, so the next poll
    # retries.
    forced = bool(startup) and bool(boot) and str(state_meta.get("startup_refresh_boot") or "") != boot
    subs = [
        profile
        for profile in st.get("profiles", [])
        if profile.get("kind") == "subscription"
        and profile.get("auto_update")
        and str(profile.get("url") or "")
        and int(profile.get("interval_hours") or 0) > 0
    ]
    due = []
    for profile in subs:
        stamp = int(profile.get("last_checked") or 0)
        if forced or stamp <= 0 or now - stamp >= int(profile.get("interval_hours") or 6) * 3600:
            due.append(profile)
    updated = []
    failed = []
    if due:
        before_state = copy.deepcopy(st)
        before_config = _snapshot_config()
        caches_before = {item["id"]: _cache_snapshot(item["id"]) for item in due}
        try:
            for profile in due:
                try:
                    _body, source, headers, _final_url, meta = _fetch_subscription_source(st, profile)
                    if source is None:
                        profile["last_checked"] = now
                        continue
                except Exception as exc:
                    failed.append({"id": profile["id"], "error": str(exc)})
                    continue
                profiles.upsert_subscription(st, profile["url"], source, headers, meta)
                updated.append(profile["id"])
            if forced and not failed:
                state_meta["startup_refresh_boot"] = boot
            active_id = st.get("active_profile") or ""
            state.save(st)
        except Exception:
            _rollback_refresh(before_state, before_config, caches_before)
            raise
        if bool(updated) and active_id in updated and manager.controller_up():
            try:
                _commit_source(_source(st), st)
                manager.reload_config()
                _reapply_runtime(st)
                _meta(st)["exit_ip"] = ""
                _meta(st)["exit_ip_at"] = 0
                state.save(st)
            except Exception as exc:
                _rollback_refresh(before_state, before_config, caches_before)
                rolled_back = list(updated)
                updated = []
                for profile_id in rolled_back:
                    failed.append({"id": profile_id, "error": str(exc)})
                st = copy.deepcopy(before_state)

    routing_forced = (
        bool(startup)
        and bool(boot)
        and str(_meta(st).get("startup_routing_refresh_boot") or "") != boot
    )
    routing_result = _refresh_routing_due(st, now, boot, routing_forced)
    result = _status(st)
    result["summary"] = {
        "updated": updated,
        "failed": failed,
        "skipped": "",
        "routing_updated": routing_result.get("updated") or [],
        "routing_checked": routing_result.get("checked") or [],
        "routing_failed": routing_result.get("failed") or [],
    }
    return result


@mutating
def profile_add_links(text):
    if not str(text or "").strip():
        raise CommandFailure("empty link")
    st = _load()
    before_state = copy.deepcopy(st)
    before_config = _snapshot_config()
    cache_before = _cache_snapshot(profiles.MANUAL_ID)
    outcome = profiles.add_links(st, text)
    if outcome["added"] == 0:
        if outcome.get("duplicates") and not outcome["errors"]:
            _clear(st)
            state.save(st)
            result = _status(st)
            result["summary"] = {
                "kind": "links",
                "added": 0,
                "duplicates": outcome["duplicates"],
                "errors": [],
            }
            return result
        message = "; ".join(outcome["errors"]) or "no valid links"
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
        _restore_cache(profiles.MANUAL_ID, cache_before)
        raise
    result = _status(st)
    result["summary"] = {
        "kind": "links",
        "added": outcome["added"],
        "errors": outcome["errors"],
    }
    return result


@mutating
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
    cache_before = _cache_snapshot(profile_id)
    try:
        outcome = profiles.remove_node(st, profile_id, node)
        if outcome["dropped"]:
            if not st.get("profiles"):
                errors = _teardown(st)
                if errors:
                    _raise_teardown_failure(before_state, errors)
                _runtime(st)["enabled"] = False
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
        _restore_cache(profile_id, cache_before)
        raise
    if outcome.get("dropped"):
        profiles.remove_cache(profile_id)
    result = _status(st)
    result["summary"] = {"removed": True}
    return result


# ------------------------------------------------------------- routing


def _routing_apply(st, before_state, before_config):
    try:
        # A successful policy change also retires an error from an earlier
        # failed routing action; otherwise the banner keeps describing a state
        # the user has already left.
        _clear(st)
        _meta(st)["routing_error"] = ""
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
        _meta(st)["exit_ip"] = ""
        _meta(st)["exit_ip_at"] = 0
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


@mutating
def routing_set(profile_id):
    st = _load()
    value = _routing_selection(st, profile_id)
    before_state = copy.deepcopy(st)
    before_config = _snapshot_config()
    active = profiles.active(st)
    if active is not None:
        active["config_mode"] = "managed"
    _settings(st)["routing"] = value
    _meta(st)["routing_error"] = ""
    _routing_apply(st, before_state, before_config)
    return _status(st)


@mutating
def routing_use(value):
    """Select a routing policy for the active profile in one step.

    ``provider`` keeps the profile's own groups/rules/DNS; every other value
    switches the profile back to managed mode and selects a built-in or
    imported routing profile.
    """
    st = _load()
    active = profiles.active(st)
    if not active:
        raise CommandFailure("no profiles configured")
    value = str(value or "").strip()
    if value != "provider":
        value = _routing_selection(st, value)
    before_state = copy.deepcopy(st)
    before_config = _snapshot_config()
    cache_before = _cache_snapshot(active["id"])
    try:
        if value == "provider":
            if active.get("kind") == "manual":
                raise CommandFailure("provider rules are unavailable for this profile")
            source = profiles.source(st, active)
            if config.has_proxy_providers(source):
                raise CommandFailure("native mode is unavailable for proxy-providers")
            if not config.has_provider_rules(source):
                raise CommandFailure("provider rules are unavailable for this profile")
            if not config.proxy_names(source):
                raise CommandFailure("native mode needs an inline proxies block")
            active["config_mode"] = "native"
        else:
            active["config_mode"] = "managed"
            _settings(st)["routing"] = value
        _meta(st)["routing_error"] = ""
        previous_state, previous_config = _activate(st, active)
        _clear(st)
        if manager.controller_up():
            _commit_and_reload(st, previous_state, previous_config)
        else:
            state.save(st)
    except Exception:
        state.save(before_state)
        _restore_config(before_config)
        _restore_cache(active["id"], cache_before)
        try:
            if manager.controller_up():
                manager.reload_config()
        except Exception:
            pass
        raise
    result = _status(st)
    result["summary"] = {"routing": value, "profile": active["id"]}
    return result


def routing_show(profile_id):
    st = _load()
    profile_id = str(profile_id or "").strip()
    builtin = profile_id in routing.BUILTIN_IDS
    customized = builtin and routing.builtin_customized(st, profile_id)
    if builtin:
        plan = routing.plan_for(st, profile_id)
        entry = routing.builtin_override(st, profile_id)
        profile = {
            "id": profile_id,
            "name": routing.builtin_name(st, profile_id) or plan.get("name") or "Routing",
            "source": "builtin",
            "url": "",
            "updated_at": int((entry or {}).get("updated_at") or 0),
            "error": "",
            "editable": True,
            "customized": customized,
        }
        raw_yaml = str((entry or {}).get("yaml") or routing.builtin_yaml(profile_id))
    else:
        record = routing.find(st, profile_id)
        if not record:
            raise CommandFailure("unknown routing profile")
        profile = routing.public(record)
        raw_yaml = str(record.get("yaml") or "") if profile.get("editable") else ""
        try:
            plan = routing.parse_yaml(
                record.get("yaml") or "", profile.get("name") or "Mihomo routing"
            )
        except routing.RoutingError as exc:
            plan = {
                "name": profile.get("name") or "Routing",
                "rules": [],
                "rule_meta": [],
                "groups": [],
                "group_meta": [],
                "providers": "",
                "provider_meta": [],
                "config_blocks": [],
                "ignored": [],
            }
            profile["error"] = str(exc)
    rules = plan.get("rules") or []
    summary = routing.ruleset_summary(plan)
    summary["selected"] = routing.selected(st) == profile_id
    providers = summary.get("providers") or plan.get("provider_meta") or []
    groups = plan.get("group_meta") or []
    return {
        "ok": True,
        "profile": profile,
        "builtin": builtin,
        "customized": customized,
        "editable": bool(profile.get("editable")),
        "yaml": raw_yaml,
        "rules": rules,
        "rule_meta": plan.get("rule_meta") or routing._rule_meta_for(rules, providers),
        "groups": groups,
        "providers": providers,
        "rulesets": summary,
        "config_blocks": plan.get("config_blocks") or [],
        "ignored": plan.get("ignored") or [],
        "counts": {
            "rules": len(rules),
            "providers": len(providers),
            "groups": len(groups),
        },
    }


@mutating
def routing_import(value, name=""):
    value = str(value or "").strip()
    if not value:
        raise CommandFailure("empty routing profile")
    st = _load()
    before_state = copy.deepcopy(st)
    before_config = _snapshot_config()
    try:
        profile, changed = routing.import_value(st, value, name=str(name or ""))
    except routing.RoutingError as exc:
        raise CommandFailure(str(exc)) from exc
    _meta(st)["routing_error"] = ""
    if changed and routing.selected(st) == profile["id"]:
        _routing_apply(st, before_state, before_config)
    else:
        state.save(st)
    result = _status(st)
    result["routing_added"] = profile["id"]
    result["summary"] = {"routing_added": profile["id"]}
    return result


@mutating
def routing_edit(profile_id, value, name=None):
    """Update a built-in or locally owned routing profile in place."""
    profile_id = str(profile_id or "").strip()
    if profile_id == "":
        raise CommandFailure("unknown routing profile")
    value = str(value or "").strip()
    if value == "":
        raise CommandFailure("empty routing profile")
    st = _load()
    before_state = copy.deepcopy(st)
    before_config = _snapshot_config()
    try:
        profile, changed = routing.update(st, profile_id, value, name=name)
    except routing.RoutingError as exc:
        raise CommandFailure(str(exc)) from exc
    _meta(st)["routing_error"] = ""
    if changed and routing.selected(st) == profile["id"]:
        _routing_apply(st, before_state, before_config)
    else:
        state.save(st)
    result = _status(st)
    result["summary"] = {"routing_updated": profile["id"]}
    return result


@mutating
def routing_rename(profile_id, name):
    """Rename a stored routing profile without touching its source or YAML."""
    st = _load()
    try:
        profile, changed = routing.rename(st, profile_id, name)
    except routing.RoutingError as exc:
        raise CommandFailure(str(exc)) from exc
    if changed:
        state.save(st)
    result = _status(st)
    result["summary"] = {"routing_renamed": profile["id"] if changed else ""}
    return result


@mutating
def routing_set_options(profile_id, options):
    """Change background-update settings without touching the source."""
    st = _load()
    try:
        profile, changed = routing.set_options(st, profile_id, options)
    except routing.RoutingError as exc:
        raise CommandFailure(str(exc)) from exc
    if changed:
        state.save(st)
    result = _status(st)
    result["summary"] = {"routing_options": profile["id"] if changed else ""}
    return result


def routing_validate(value):
    """Parse a draft without writing state or touching the live config."""
    try:
        plan = routing.parse_yaml(str(value or ""), "Mihomo routing")
    except routing.RoutingError as exc:
        return {"ok": False, "error": str(exc)}
    return {
        "ok": True,
        "rules": plan.get("rules") or [],
        "rule_meta": plan.get("rule_meta") or [],
        "groups": plan.get("group_meta") or [],
        "providers": plan.get("provider_meta") or [],
        "config_blocks": plan.get("config_blocks") or [],
        "ignored": plan.get("ignored") or [],
        "counts": {
            "rules": len(plan.get("rules") or []),
            "groups": len(plan.get("group_meta") or []),
            "providers": len(plan.get("provider_meta") or []),
        },
    }


@mutating
def routing_remove(profile_id):
    st = _load()
    profile_id = str(profile_id or "").strip()
    if profile_id in routing.BUILTIN_IDS:
        raise CommandFailure("built-in routing cannot be removed")
    before_state = copy.deepcopy(st)
    before_config = _snapshot_config()
    was_selected = routing.selected(st) == profile_id
    if not routing.remove(st, profile_id):
        raise CommandFailure("unknown routing profile")
    if was_selected:
        _meta(st)["routing_error"] = ""
        _routing_apply(st, before_state, before_config)
    else:
        state.save(st)
    return _status(st)


@mutating
def routing_reset(profile_id):
    """Remove a local edit from a built-in routing policy."""
    st = _load()
    profile_id = str(profile_id or "").strip()
    if profile_id not in routing.BUILTIN_IDS:
        raise CommandFailure("unknown routing profile")
    before_state = copy.deepcopy(st)
    before_config = _snapshot_config()
    changed = routing.reset_builtin(st, profile_id)
    _meta(st)["routing_error"] = ""
    if changed and routing.selected(st) == profile_id:
        _routing_apply(st, before_state, before_config)
    else:
        state.save(st)
    result = _status(st)
    result["summary"] = {"routing_reset": profile_id if changed else ""}
    return result


@mutating
def routing_refresh(profile_id=None):
    st = _load()
    if not profile_id:
        profile_id = routing.selected(st)
    if profile_id in routing.BUILTIN_IDS:
        raise CommandFailure("built-in routing cannot be refreshed")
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


@mutating
def routing_providers_refresh(profile_id):
    """Refresh every native rule provider of a routing profile via mihomo."""
    st = _load()
    profile_id = str(profile_id or "").strip()
    if profile_id not in routing.BUILTIN_IDS and not routing.find(st, profile_id):
        raise CommandFailure("unknown routing profile")
    if routing.selected(st) != profile_id:
        raise CommandFailure("routing profile is not selected")
    try:
        plan = routing.plan_for(st, profile_id)
    except routing.RoutingError as exc:
        raise CommandFailure(str(exc)) from exc
    providers = plan.get("provider_meta") or []
    if not providers:
        raise CommandFailure("routing profile has no rule providers")
    api_obj = manager.api()
    if not api_obj.is_up():
        raise CommandFailure("controller unavailable")
    updated = []
    failed = []
    for provider in providers:
        name = str(provider.get("name") or "")
        if not name:
            continue
        try:
            api_obj.update_rule_provider(name)
            updated.append(name)
        except Exception as exc:
            failed.append({"name": name, "error": str(exc)[:200]})
    result = _status(st)
    result["summary"] = {"providers_updated": updated, "failed": failed}
    return result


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


@mutating
def exit_ip():
    st = _load()
    if not _runtime(st).get("enabled") or not manager.controller_up():
        raise CommandFailure("not connected")
    layers = state.normalize_layers(_runtime(st).get("layers"), _layers(st))
    use_proxy = bool(layers.get("socks") or layers.get("system"))
    value = manager.exit_ip(_port(st), use_proxy)
    if value:
        _meta(st)["exit_ip"] = value
        _meta(st)["exit_ip_at"] = int(time.time())
    else:
        # A failed probe must not leave the previous address visible: the
        # route may be dead, and the next status poll would restore it.
        _meta(st)["exit_ip"] = ""
        _meta(st)["exit_ip_at"] = 0
    state.save(st)
    return {"ok": bool(value), "ip": value}


@mutating
def reconcile():
    st = _load()
    if not _runtime(st).get("enabled"):
        _teardown(st)
        state.save(st)
        return _status(st)
    if not _same_boot(st) and not _settings(st).get("connect_on_login"):
        # mihomo itself starts with the system service so TUN has its
        # capabilities.  That must not turn into a connection the user did not
        # ask for on the next boot.
        errors = _teardown(st)
        if errors:
            _meta(st)["last_error"] = ("could not turn off: " + "; ".join(errors))[:600]
            _meta(st)["last_error_at"] = int(time.time())
            state.save(st)
            return _status(st)
        _runtime(st)["enabled"] = False
        _runtime(st)["boot_id"] = ""
        _clear(st)
        state.save(st)
        result = _status(st)
        result["skipped"] = "disabled"
        return result
    try:
        _ensure_ready(st)
        _reapply_runtime(st)
        _runtime(st)["boot_id"] = state.boot_id()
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
        # The mutation lock is already held; state.set_error() opens another
        # descriptor and would block on its own flock. Write the error directly.
        _meta(st)["last_error"] = str(exc)[:600]
        _meta(st)["last_error_at"] = int(time.time())
        state.save(st)
    return _status(st)


def settings_get():
    st = _load()
    return {"ok": True, "settings": _status(st)["settings"]}


@mutating
def settings_set(key, value):
    st = _load()
    before_state = copy.deepcopy(st)
    before_config = _snapshot_config()
    config_key = key in ("tun_stack", "tun_mtu", "tun_strict_route", "use_provider_dns", "ipv6")
    if key == "port":
        try:
            port = int(value)
        except (TypeError, ValueError):
            raise CommandFailure("port out of range") from None
        if port < 1024 or port > 65535:
            raise CommandFailure("port out of range")
        old_port = _port(st)
        _settings(st)["port"] = port
        if _runtime(st).get("enabled") and manager.controller_up():
            try:
                # _apply_capture sets the mixed-port as part of the same
                # transaction; setting it here first would leave the core on
                # the new port if the capture reapply fails.
                _apply_capture(st, _layers(st))
            except Exception:
                _settings(st)["port"] = old_port
                try:
                    manager.set_mixed_port(old_port)
                except Exception:
                    pass
                try:
                    if _layers(st).get("system"):
                        _enable_system(st, old_port)
                except Exception:
                    pass
                raise
    elif key == "connect_on_login":
        _settings(st)["connect_on_login"] = str(value).lower() in ("1", "true", "yes", "on")
    elif key == "routing":
        return routing_set(value)
    elif key == "capture":
        return set_capture(value)
    elif key == "mode":
        return set_mode(value)
    elif key == "tun_stack":
        stack = str(value or "").strip().lower()
        if stack not in ("gvisor", "mixed", "system", "mips"):
            raise CommandFailure("unknown tun stack")
        _settings(st)["tun_stack"] = stack
    elif key == "tun_mtu":
        try:
            mtu = int(value)
        except (TypeError, ValueError):
            raise CommandFailure("invalid tun mtu") from None
        if mtu < 1280 or mtu > 9000:
            raise CommandFailure("invalid tun mtu")
        _settings(st)["tun_mtu"] = mtu
    elif key == "tun_strict_route":
        _settings(st)["tun_strict_route"] = str(value).lower() in ("1", "true", "yes", "on")
    elif key == "use_provider_dns":
        # Deprecated alias kept for scripts written before schema 8. The UI
        # writes the full DNS object instead.
        candidate = dict(_settings(st).get("dns") or {})
        candidate["mode"] = (
            "auto" if str(value).lower() in ("1", "true", "yes", "on") else "managed"
        )
        _settings(st)["dns"] = dns_config.normalize(candidate)
    elif key == "ipv6":
        _settings(st)["ipv6"] = str(value).lower() in ("1", "true", "yes", "on")
    else:
        raise CommandFailure("unknown setting")
    if config_key and st.get("active_profile") and manager.controller_up():
        try:
            _commit_source(_source(st), st)
            manager.reload_config()
            _reapply_runtime(st)
        except Exception:
            state.save(before_state)
            _restore_config(before_config)
            _reload_quietly()
            raise
    state.save(st)
    return _status(st)


def dns_show():
    st = _load()
    return {"ok": True, "dns": _dns_status(st)}


def _apply_dns_change(st, candidate):
    before_state = copy.deepcopy(st)
    before_config = _snapshot_config()
    _settings(st)["dns"] = dns_config.validate(candidate)
    try:
        if st.get("active_profile") and manager.controller_up():
            _commit_source(_source(st), st)
            manager.reload_config()
            _reapply_runtime(st)
        state.save(st)
    except Exception:
        state.save(before_state)
        _restore_config(before_config)
        _reload_quietly()
        raise
    return _status(st)


@mutating
def dns_set(payload):
    if not isinstance(payload, dict):
        raise CommandFailure("dns settings must be an object")
    st = _load()
    current = dns_config.normalize(_settings(st).get("dns"))
    candidate = dict(current)
    for key, value in payload.items():
        if key not in dns_config.FIELDS:
            raise CommandFailure("unknown dns setting")
        candidate[key] = value
    try:
        dns_config.validate(candidate)
    except ValueError as exc:
        raise CommandFailure(str(exc)) from None
    return _apply_dns_change(st, candidate)


@mutating
def dns_reset():
    st = _load()
    return _apply_dns_change(st, copy.deepcopy(dns_config.DEFAULT))


def dns_test(name="example.com", record_type="A"):
    st = _load()
    status = _dns_status(st)
    if status["effective"] == "system":
        raise CommandFailure("dns test is unavailable in system mode")
    if not manager.controller_up():
        raise CommandFailure("not connected")
    try:
        query_name = dns_config.query_name(name)
        query_type = dns_config.query_type(record_type)
    except ValueError as exc:
        raise CommandFailure(str(exc)) from None
    started = time.monotonic()
    data = manager.api().dns_query(query_name, query_type)
    elapsed = int((time.monotonic() - started) * 1000)
    type_names = {1: "A", 2: "NS", 5: "CNAME", 16: "TXT", 28: "AAAA", 65: "HTTPS"}
    answers = []
    for item in (data.get("Answer") or [])[:20]:
        if not isinstance(item, dict):
            continue
        number = item.get("type")
        try:
            number = int(number)
        except (TypeError, ValueError):
            number = 0
        answers.append(
            {
                "name": str(item.get("name") or "")[:253],
                "type": type_names.get(number, str(number or ""))[:16],
                "ttl": item.get("TTL") if isinstance(item.get("TTL"), (int, float)) else 0,
                "data": str(item.get("data") or "")[:512],
            }
        )
    return {
        "ok": True,
        "dns_test": {
            "name": query_name,
            "type": query_type,
            "status": data.get("Status", 0),
            "elapsed_ms": elapsed,
            "answers": answers,
        },
    }


def dns_flush():
    if not manager.controller_up():
        raise CommandFailure("not connected")
    manager.api().flush_dns()
    return {"ok": True, "flushed": True}


@mutating
def clear_error():
    st = _load()
    _clear(st)
    state.save(st)
    return _status(st)


@mutating
def prepare():
    paths.ensure_dirs()
    secret = state.secret()
    if not paths.config_file().exists():
        config.write_idle(secret, paths.socket_file())
    return {"ok": True, "config": str(paths.config_file()), "socket": str(paths.socket_file())}


def _doctor_check(checks, check_id, check_state, detail, hint=""):
    item = {"id": check_id, "state": check_state, "ok": check_state != "fail", "detail": detail}
    if hint:
        item["hint"] = hint
    checks.append(item)


def doctor():
    """Return a context-aware health report.

    A check is only a failure when the feature it verifies is enabled and the
    VPN is expected to be up. TUN being off, a stopped service or a closed
    listener while disconnected are normal states, not problems.
    """
    st = _load()
    desired = _layers(st)
    active = _capture_active(st)
    runtime_enabled = bool(_runtime(st).get("enabled"))
    controller = manager.controller_up()
    checks = []

    binary = _core_bin()
    if not binary:
        _doctor_check(checks, "mihomo", "fail", "not found", "install-core")
    else:
        _doctor_check(checks, "mihomo", "ok", binary)
        try:
            ok, out, err = run_ok([binary, "-v"], timeout=5)
        except CommandError:
            ok, out, err = False, "", ""
        line = next(iter((out or err or "").splitlines()), "")
        match = re.search(r"v?(\d+\.\d+\.\d+)", line)
        if ok:
            _doctor_check(checks, "version", "ok", ("v" + match.group(1)) if match else (line or "unknown"))
        else:
            _doctor_check(checks, "version", "fail", "does not run", "install-core")

    config_exists = paths.config_file().exists()
    if config_exists:
        _doctor_check(checks, "config", "ok", str(paths.config_file()))
        if binary:
            ok, output = config.validate(binary, paths.config_file())
            if ok:
                _doctor_check(checks, "config_valid", "ok", "ok")
            else:
                _doctor_check(checks, "config_valid", "fail", tail(output, lines=4), "regenerate-config")
    else:
        _doctor_check(checks, "config", "off", "not created yet")

    profile = profiles.active(st)
    if profile:
        _doctor_check(checks, "profile", "ok", profiles.public(profile)["name"])
    else:
        _doctor_check(checks, "profile", "fail", "none", "add-profile")

    routing_state = routing.status(st)
    if routing_state.get("error"):
        _doctor_check(checks, "routing", "fail", "invalid profile", "select-routing")
    else:
        plan = routing.plan(st)
        rules = len(plan.get("rules") or [])
        if rules:
            _doctor_check(checks, "routing", "ok", "%s (%d rules)" % (plan.get("name") or "Routing", rules))
        else:
            _doctor_check(checks, "routing", "fail", "no rules", "select-routing")

    if any(desired.values()):
        _doctor_check(checks, "capture", "ok", state.capture_summary(desired))
    else:
        _doctor_check(checks, "capture", "fail", "none", "enable-capture")

    if controller:
        kind = "systemd" if _unit_active() else "process"
        _doctor_check(checks, "controller", "ok", "running (%s)" % kind)
    elif runtime_enabled:
        _doctor_check(checks, "controller", "fail", "not responding", "reconnect")
    else:
        _doctor_check(checks, "controller", "off", "not running")

    port = _port(st)
    listener = bool(active.get("socks"))
    if not desired.get("socks"):
        _doctor_check(checks, "listener", "off", "disabled")
    elif not runtime_enabled:
        _doctor_check(checks, "listener", "off", "closed")
    elif listener:
        _doctor_check(checks, "listener", "ok", "127.0.0.1:%d" % port)
    else:
        _doctor_check(checks, "listener", "fail", "closed", "reconnect")

    try:
        system_active = bool(sysproxy.state(port).get("active"))
    except Exception:
        system_active = False
    if not desired.get("system"):
        if system_active:
            _doctor_check(checks, "system_proxy", "fail", "still set", "clear-system-proxy")
        else:
            _doctor_check(checks, "system_proxy", "off", "disabled")
    elif system_active and runtime_enabled:
        _doctor_check(checks, "system_proxy", "ok", "127.0.0.1:%d" % port)
    elif runtime_enabled:
        _doctor_check(checks, "system_proxy", "fail", "not set", "reconnect")
    elif system_active:
        _doctor_check(checks, "system_proxy", "fail", "set while disconnected", "clear-system-proxy")
    else:
        _doctor_check(checks, "system_proxy", "off", "not connected")

    if not desired.get("tun"):
        _doctor_check(checks, "tun", "off", "not enabled")
        if _unit_exists() and _unit_outdated():
            _doctor_check(
                checks,
                "tun_setup",
                "fail" if _unit_active() else "warn",
                "service unit is outdated",
                "tun-outdated",
            )
    elif not _unit_exists():
        _doctor_check(checks, "tun", "fail", "service not configured", "tun-setup")
    elif _unit_outdated():
        _doctor_check(
            checks,
            "tun_setup",
            "fail" if desired.get("tun") else "warn",
            "service unit is outdated",
            "tun-outdated",
        )
    elif not runtime_enabled:
        _doctor_check(checks, "tun", "ok", "configured (VPN is off)")
    elif not _cap_effective():
        _doctor_check(checks, "tun", "fail", "capabilities missing", "tun-setup")
    elif not manager.tun_iface():
        _doctor_check(checks, "tun", "fail", "interface absent", "reconnect")
    else:
        _doctor_check(checks, "tun", "ok", "up")

    dns_status = _dns_status(st)
    effective = dns_status.get("effective") or "managed"
    dns_detail = "%s, %d+%d" % (
        effective,
        len(dns_status.get("remote") or []),
        len(dns_status.get("direct") or []),
    )
    if dns_status.get("warning"):
        dns_detail += ", " + str(dns_status["warning"])
    if effective == "system":
        _doctor_check(checks, "dns", "ok", dns_detail)
    elif not (controller and runtime_enabled):
        _doctor_check(checks, "dns", "off", "connect to test")
    else:
        try:
            manager.api().dns_query("example.com", "A")
            dns_detail += ", query ok"
            _doctor_check(checks, "dns", "ok", dns_detail)
        except Exception:
            _doctor_check(checks, "dns", "fail", dns_detail + ", query failed", "reconnect")

    failures = sum(1 for item in checks if item["state"] == "fail")
    return {"ok": failures == 0, "checks": checks, "failures": failures}
