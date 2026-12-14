"""Profile model: subscriptions, local YAML and the manual server profile.

Profiles own the mihomo source: every profile has one YAML cache file and the
active profile decides which one is rendered into the running config. This
module is pure model plus cache file handling; the transactional apply/reload
lives in ``commands`` so there is a single place that talks to the core.
"""

import copy
import hashlib
import re
import time
import urllib.parse

from . import config, nodes, paths
from .util import atomic_write, read_private_text, read_text

MANUAL_ID = "manual"
MANUAL_NAME = "Мои серверы"
MAX_PROFILES = 500
MAX_CACHE_BYTES = 16 * 1024 * 1024
MAX_MANUAL_NODES = 1000

PROFILE_ID = re.compile(r"^[a-z0-9][a-z0-9-]*$")


class ProfileError(RuntimeError):
    pass


def _hash(value, length=8):
    return hashlib.sha256(str(value).encode("utf-8")).hexdigest()[:length]


def id_for_url(url):
    return "sub-" + _hash(url)


def id_for_link(link):
    return "n-" + _hash(link)


def id_for_yaml(body):
    return "local-" + _hash(body)


def _profile_list(st):
    value = st.get("profiles")
    if not isinstance(value, list):
        value = []
        st["profiles"] = value
    return value


def needs_migration(st):
    try:
        version = int(st.get("version") or 1)
    except (TypeError, ValueError):
        version = 1
    profiles = st.get("profiles")
    if not isinstance(profiles, list):
        return True
    legacy = st.get("subscription")
    legacy_pending = (
        not profiles and isinstance(legacy, dict) and bool(legacy.get("url"))
    )
    return legacy_pending or version < 4 or any(
        not isinstance(profile, dict)
        or not PROFILE_ID.match(str(profile.get("id") or ""))
        or "config_mode" not in profile
        for profile in profiles
    )


def migrate(st):
    """Upgrade to the profile schema. Returns True when the state changed."""
    changed = False
    raw_profiles = _profile_list(st)
    profiles = [profile for profile in raw_profiles if isinstance(profile, dict)]
    if len(profiles) != len(raw_profiles):
        st["profiles"] = profiles
        raw_profiles = profiles
        changed = True
    if "active_profile" not in st or not isinstance(st.get("active_profile"), str):
        st["active_profile"] = str(st.get("active_profile") or "")
        changed = True
    try:
        version = int(st.get("version") or 1)
    except (TypeError, ValueError):
        version = 1
    legacy = st.get("subscription")
    legacy_pending = (
        not profiles and isinstance(legacy, dict) and bool(legacy.get("url"))
    )
    if version < 3 or legacy_pending:
        if legacy_pending:
            profile = _subscription_from_legacy(legacy, st)
            profiles.append(profile)
            st["active_profile"] = profile["id"]
            _copy_legacy_cache(profile["id"])
            changed = True
        if not st.get("active_profile") and profiles:
            st["active_profile"] = profiles[0]["id"]
            changed = True
        if version < 3:
            st["version"] = 3
        changed = True
    for profile in profiles:
        if _normalize_profile(profile):
            changed = True
    if version < 4:
        for profile in profiles:
            if not profile.get("last_checked"):
                profile["last_checked"] = int(profile.get("updated_at") or 0)
        st["version"] = 4
        changed = True
    st["profiles"] = profiles
    if st.get("active_profile") and not find(st, st["active_profile"]):
        st["active_profile"] = profiles[0]["id"] if profiles else ""
        changed = True
    return changed


def _subscription_from_legacy(sub, st):
    provider = str(sub.get("provider") or "VPN")
    settings = st.get("settings") if isinstance(st.get("settings"), dict) else {}
    return {
        "id": id_for_url(sub["url"]),
        "kind": "subscription",
        "name": provider,
        "url": sub["url"],
        "provider": provider,
        "format": sub.get("format") or "clash",
        "interval_hours": sub.get("interval_hours") or 6,
        "userinfo": sub.get("userinfo") or {},
        "node_count": sub.get("node_count") or 0,
        "updated_at": sub.get("updated_at") or 0,
        "sha256": sub.get("sha256") or "",
        "last_node": settings.get("last_node") or "AUTO",
        "config_mode": "managed",
        "auto_update": True,
        "interval_custom": False,
        "homepage": "",
        "use_proxy": False,
        "etag": "",
        "last_modified": "",
        "last_checked": 0,
        "selected": {},
        "last_group": "PROXY",
    }


def _normalize_profile(profile):
    if not isinstance(profile, dict):
        return False
    changed = False
    if not isinstance(profile.get("id"), str) or not PROFILE_ID.match(profile["id"]):
        profile["id"] = "sub-" + _hash(repr(profile)) if profile.get("url") else MANUAL_ID
        changed = True
    kind = str(profile.get("kind") or "").strip()
    if kind not in ("subscription", "local", "manual"):
        if profile.get("nodes") and not profile.get("url"):
            kind = "manual"
        elif profile.get("url"):
            kind = "subscription"
        else:
            kind = "local"
        profile["kind"] = kind
        changed = True
    if profile.get("kind") == "manual":
        if not isinstance(profile.get("nodes"), list):
            profile["nodes"] = []
            changed = True
        if not profile.get("name"):
            profile["name"] = MANUAL_NAME
            changed = True
        if profile.get("node_count") != len(profile["nodes"]):
            profile["node_count"] = len(profile["nodes"])
            changed = True
        if profile.get("format") != "manual":
            profile["format"] = "manual"
            changed = True
    else:
        config_mode = str(profile.get("config_mode") or "managed").strip().lower()
        if config_mode not in ("managed", "native"):
            config_mode = "managed"
        if profile.get("config_mode") != config_mode:
            profile["config_mode"] = config_mode
            changed = True
        if not profile.get("format"):
            profile["format"] = "clash" if profile.get("kind") == "subscription" else "yaml"
            changed = True
        try:
            interval = int(profile.get("interval_hours") or 0)
        except (TypeError, ValueError):
            interval = 0
        interval = max(0, min(168, interval))
        if profile.get("interval_hours") != interval:
            profile["interval_hours"] = interval
            changed = True
        if not isinstance(profile.get("auto_update"), bool):
            profile["auto_update"] = bool(
                profile.get("auto_update", profile.get("kind") == "subscription")
            )
            changed = True
        if not isinstance(profile.get("interval_custom"), bool):
            profile["interval_custom"] = bool(profile.get("interval_custom", False))
            changed = True
        if not isinstance(profile.get("homepage"), str):
            profile["homepage"] = ""
            changed = True
        if not isinstance(profile.get("use_proxy"), bool):
            profile["use_proxy"] = bool(profile.get("use_proxy", False))
            changed = True
        for key in ("etag", "last_modified"):
            if not isinstance(profile.get(key), str):
                profile[key] = ""
                changed = True
        try:
            last_checked = int(profile.get("last_checked") or 0)
        except (TypeError, ValueError):
            last_checked = 0
        if profile.get("last_checked") != last_checked:
            profile["last_checked"] = last_checked
            changed = True
    if not profile.get("last_node"):
        profile["last_node"] = "AUTO"
        changed = True
    if not isinstance(profile.get("last_group"), str) or not profile.get("last_group"):
        profile["last_group"] = "PROXY"
        changed = True
    selected = profile.get("selected")
    if not isinstance(selected, dict):
        selected = {}
        profile["selected"] = selected
        changed = True
    clean_selected = {}
    for group, node in list(selected.items())[:64]:
        if not isinstance(group, str) or not isinstance(node, str):
            continue
        group = group.strip()[:300]
        node = node.strip()[:300]
        if group and node:
            clean_selected[group] = node
    if clean_selected != selected:
        profile["selected"] = clean_selected
        changed = True
    return changed


def _copy_legacy_cache(profile_id):
    try:
        body = read_private_text(paths.source_file(), MAX_CACHE_BYTES)
    except OSError:
        return
    if not body:
        return
    try:
        atomic_write(paths.profile_file(profile_id), body, 0o600)
    except (OSError, ValueError):
        pass


def _manual_profile(st, create=False):
    manual = find(st, MANUAL_ID)
    if manual:
        _normalize_profile(manual)
        return manual
    if not create:
        return None
    manual = {
        "id": MANUAL_ID,
        "kind": "manual",
        "name": MANUAL_NAME,
        "format": "manual",
        "nodes": [],
        "node_count": 0,
        "last_node": "AUTO",
        "last_group": "PROXY",
        "selected": {},
    }
    _profile_list(st).append(manual)
    return manual


def ensure_manual(st):
    return _manual_profile(st, create=True)


def find(st, profile_id):
    wanted = str(profile_id or "")
    for profile in _profile_list(st):
        if isinstance(profile, dict) and profile.get("id") == wanted:
            return profile
    return None


def active(st):
    return find(st, st.get("active_profile"))


def public(profile):
    if not profile:
        return None
    if profile.get("kind") == "manual":
        return {
            "id": profile.get("id") or MANUAL_ID,
            "kind": "manual",
            "name": profile.get("name") or MANUAL_NAME,
            "provider": "",
            "format": "manual",
            "config_mode": "managed",
            "auto_update": False,
            "interval_hours": 0,
            "homepage": "",
            "userinfo": {},
            "node_count": len(profile.get("nodes") or []),
            "updated_at": profile.get("updated_at") or 0,
            "last_node": profile.get("last_node") or "AUTO",
            "last_group": profile.get("last_group") or "PROXY",
            "nodes": [
                {"id": node.get("id") or "", "name": node.get("name") or ""}
                for node in (profile.get("nodes") or [])
                if isinstance(node, dict)
            ],
        }
    return {
        "id": profile.get("id") or "",
        "kind": profile.get("kind") or "subscription",
        "name": profile.get("name") or profile.get("provider") or "VPN",
        "provider": profile.get("provider") or "",
        "format": profile.get("format") or "clash",
        "config_mode": profile.get("config_mode") or "managed",
        "auto_update": bool(profile.get("auto_update", profile.get("kind") == "subscription")),
        "interval_hours": profile.get("interval_hours") or 0,
        "homepage": profile.get("homepage") or "",
        "use_proxy": bool(profile.get("use_proxy")),
        "userinfo": profile.get("userinfo") or {},
        "node_count": profile.get("node_count") or 0,
        "updated_at": profile.get("updated_at") or 0,
        "last_node": profile.get("last_node") or "AUTO",
        "last_group": profile.get("last_group") or "PROXY",
    }


def listings(st):
    return [public(profile) for profile in _profile_list(st)]


def _manual_source(profile):
    entries = list(profile.get("nodes") or [])
    if not entries:
        return ""
    clean = []
    for node in entries:
        if not isinstance(node, dict):
            continue
        proxy = node.get("proxy")
        if not isinstance(proxy, dict) or not proxy:
            try:
                proxy = nodes.parse_link(node.get("link") or "")["proxy"]
            except Exception:
                continue
        proxy = copy.deepcopy(proxy)
        proxy["name"] = node.get("name") or proxy.get("name") or "server"
        clean.append({"proxy": proxy})
    if not clean:
        return ""
    try:
        return nodes.proxies_block(clean)
    except Exception:
        return ""


def source(st, profile=None, materialize=False):
    """Return the YAML source for a profile (read cache; manual is generated)."""
    profile = profile or active(st)
    if not profile:
        return ""
    if profile.get("kind") == "manual":
        text = _manual_source(profile)
        if materialize and text:
            _write_cache(profile["id"], text)
        return text
    try:
        text = read_private_text(paths.profile_file(profile["id"]), MAX_CACHE_BYTES)
    except (OSError, ValueError):
        text = ""
    if not text:
        # The legacy cache belongs to the one legacy subscription. Reading it
        # for a different profile would show another subscription's servers.
        legacy = st.get("subscription")
        if (
            isinstance(legacy, dict)
            and legacy.get("url")
            and str(legacy.get("url")) == str(profile.get("url") or "")
        ):
            try:
                text = read_private_text(paths.source_file(), MAX_CACHE_BYTES)
            except OSError:
                text = ""
    if text and materialize:
        _write_cache(profile["id"], text)
    return text


def _write_cache(profile_id, text):
    paths.ensure_dirs()
    atomic_write(paths.profile_file(profile_id), text, 0o600)


def ensure_cache(st, profile=None):
    profile = profile or active(st)
    if not profile:
        return False
    text = source(st, profile, materialize=False)
    if not text:
        return False
    try:
        current = read_private_text(paths.profile_file(profile["id"]), MAX_CACHE_BYTES)
    except (OSError, ValueError):
        current = ""
    if current != text:
        _write_cache(profile["id"], text)
    return True


def _clean_name(value, fallback="Profile"):
    text = str(value or "")
    text = "".join(
        " " if ord(char) < 32 or 127 <= ord(char) <= 159 else char for char in text
    )
    text = " ".join(text.split())[:80]
    return text or fallback


def _validated_yaml(body):
    text = str(body or "").lstrip("\ufeff")
    if len(text.encode("utf-8", errors="replace")) > 8 * 1024 * 1024:
        raise ProfileError("profile is larger than 8 MiB")
    if not text.strip():
        raise ProfileError("profile is empty")
    if config.detect_format(text) != "clash":
        raise ProfileError("profile must be a Clash/Mihomo YAML")
    text, _ = config.sanitize_proxy_names(text)
    names = config.proxy_names(text)
    if not names:
        if config.has_proxy_providers(text):
            raise ProfileError("proxy-providers are not supported yet")
        raise ProfileError("profile has no proxies")
    try:
        config.validate_proxy_names(names)
    except ValueError as exc:
        raise ProfileError(str(exc)) from exc
    return text, names


def _detected_mode(text):
    if config.has_proxy_providers(text):
        return "managed"
    return "native" if config.has_provider_rules(text) else "managed"


def add_yaml(st, body, name=""):
    text, names = _validated_yaml(body)
    profile = find(st, id_for_yaml(text))
    if profile is None:
        if len(_profile_list(st)) >= MAX_PROFILES:
            raise ProfileError("too many profiles")
        profile = {
            "id": id_for_yaml(text),
            "kind": "local",
            "url": "",
            "last_node": "AUTO",
        }
        _profile_list(st).append(profile)
    profile.update(
        {
            "kind": "local",
            "name": _clean_name(name, profile.get("name") or "Local config"),
            "provider": "",
            "format": "yaml",
            "config_mode": _detected_mode(text),
            "auto_update": False,
            "interval_hours": 0,
            "interval_custom": False,
            "homepage": "",
            "userinfo": {},
            "node_count": len(names),
            "updated_at": int(time.time()),
            "last_checked": int(time.time()),
            "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        }
    )
    profile.setdefault("selected", {})
    profile.setdefault("last_group", "PROXY")
    _normalize_profile(profile)
    _write_cache(profile["id"], text)
    return profile


def set_source(st, profile_id, body):
    profile = find(st, profile_id)
    if not profile or profile.get("kind") != "local":
        raise ProfileError("only local profiles can be edited")
    text, names = _validated_yaml(body)
    profile.update(
        {
            "format": "yaml",
            "config_mode": _detected_mode(text),
            "node_count": len(names),
            "updated_at": int(time.time()),
            "last_checked": int(time.time()),
            "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        }
    )
    _normalize_profile(profile)
    _write_cache(profile["id"], text)
    return profile


def rename(st, profile_id, name):
    profile = find(st, profile_id)
    if not profile:
        raise ProfileError("unknown profile")
    clean = _clean_name(name, "")
    if not clean:
        raise ProfileError("empty profile name")
    profile["name"] = clean
    profile["name_custom"] = True
    return profile


def set_options(st, profile_id, options):
    profile = find(st, profile_id)
    if not profile:
        raise ProfileError("unknown profile")
    if not isinstance(options, dict):
        raise ProfileError("profile options must be an object")
    if "name" in options:
        rename(st, profile_id, options.get("name"))
    if "auto_update" in options:
        profile["auto_update"] = bool(options.get("auto_update"))
    if "use_proxy" in options:
        profile["use_proxy"] = bool(options.get("use_proxy"))
    if "interval_hours" in options:
        try:
            interval = int(options.get("interval_hours"))
        except (TypeError, ValueError):
            raise ProfileError("invalid update interval") from None
        if interval < 1 or interval > 168:
            raise ProfileError("update interval must be between 1 and 168 hours")
        profile["interval_hours"] = interval
        profile["interval_custom"] = True
    if "config_mode" in options:
        mode = str(options.get("config_mode") or "").strip().lower()
        if mode not in ("managed", "native"):
            raise ProfileError("unknown config mode")
        if mode == "native":
            if profile.get("format") == "links":
                raise ProfileError("native mode is unavailable for link subscriptions")
            text = source(st, profile)
            if config.has_proxy_providers(text):
                raise ProfileError("native mode is unavailable for proxy-providers")
            if not config.has_provider_rules(text):
                raise ProfileError("native mode needs routing rules")
            if not config.proxy_names(text):
                raise ProfileError("native mode needs an inline proxies block")
        profile["config_mode"] = mode
    if "homepage" in options:
        homepage = str(options.get("homepage") or "").strip()
        if homepage:
            parsed = urllib.parse.urlsplit(homepage)
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                raise ProfileError("homepage must be an http(s) url")
            if parsed.username or parsed.password:
                raise ProfileError("homepage must not contain credentials")
            homepage = homepage[:2048]
        profile["homepage"] = homepage
    _normalize_profile(profile)
    return profile


def upsert_subscription(st, url, body, headers, meta):
    profile = find(st, id_for_url(url))
    if not profile:
        if len(_profile_list(st)) >= MAX_PROFILES:
            raise ProfileError("too many profiles")
        profile = {
            "id": id_for_url(url),
            "kind": "subscription",
            "url": url,
            "last_node": "AUTO",
            # Managed mode is the default: Omahomo owns groups, rules and
            # ports.  A full provider config can be switched to native per
            # profile once the user opts in.
            "config_mode": "managed",
            "auto_update": True,
            "interval_custom": False,
            "homepage": "",
            "use_proxy": False,
            "etag": "",
            "last_modified": "",
            "last_checked": 0,
            "selected": {},
            "last_group": "PROXY",
        }
        _profile_list(st).append(profile)
    provider = meta.get("provider") or "VPN"
    body_names = config.proxy_names(body)
    update = {
        "provider": provider,
        "format": meta.get("format") or "clash",
        "fetch_mode": meta.get("fetch_mode") or meta.get("format") or "clash",
        "userinfo": meta.get("userinfo") or {},
        "node_count": meta.get("node_count") or 0,
        "updated_at": meta.get("fetched_at") or int(time.time()),
        "last_checked": meta.get("fetched_at") or int(time.time()),
        "sha256": meta.get("sha256") or "",
    }
    # A user-chosen name survives refreshes; the provider title only seeds a
    # profile that has never been renamed.
    if not profile.get("name_custom"):
        update["name"] = provider
    if not profile.get("interval_custom"):
        update["interval_hours"] = meta.get("interval_hours") or 6
    if meta.get("homepage"):
        update["homepage"] = meta.get("homepage")
    if meta.get("etag"):
        update["etag"] = meta.get("etag")
    if meta.get("last_modified"):
        update["last_modified"] = meta.get("last_modified")
    profile.update(update)
    if profile.get("last_node") not in (None, "", "AUTO"):
        if profile.get("last_node") not in body_names:
            profile["last_node"] = "AUTO"
    _write_cache(profile["id"], body)
    return profile


def detect_input(text):
    """Classify pasted text as a subscription, server links or a YAML profile."""
    body = str(text or "").strip()
    if not body:
        return "empty"
    detected = config.detect_format(body)
    if detected == "clash":
        return "yaml"
    if re.search(
        r"^(?:mixed-port|port|socks-port|redir-port|tproxy-port|allow-lan|"
        r"bind-address|mode|proxy-groups|proxy-providers|rules|dns|sniffer|rule-providers)\s*:",
        body,
        re.MULTILINE,
    ):
        return "yaml"
    if detected == "links":
        return "links"
    lines = [line.strip() for line in body.splitlines() if line.strip()]
    if len(lines) == 1:
        try:
            parsed = urllib.parse.urlsplit(lines[0])
        except ValueError:
            parsed = None
        if parsed and parsed.scheme.lower() in ("http", "https") and parsed.netloc:
            if not any(char.isspace() for char in lines[0]):
                return "subscription"
    for line in lines:
        scheme = line.split("://", 1)[0].strip().lower() if "://" in line else ""
        if scheme in nodes.SCHEMES:
            return "links"
    return "unknown"


def add_links(st, text):
    if len(str(text or "").encode("utf-8", errors="replace")) > 4 * 1024 * 1024:
        raise ProfileError("link input is too large")
    manual = ensure_manual(st)
    entries = manual.get("nodes")
    if not isinstance(entries, list):
        entries = []
        manual["nodes"] = entries
    links = {str(node.get("link") or "") for node in entries if isinstance(node, dict)}
    names = {str(node.get("name") or "") for node in entries if isinstance(node, dict)}
    added = 0
    duplicates = 0
    errors = []
    for line in str(text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line in links:
            duplicates += 1
            continue
        if len(entries) >= MAX_MANUAL_NODES:
            errors.append("too many servers")
            break
        try:
            parsed = nodes.parse_link(line)
        except Exception as exc:
            errors.append(str(exc))
            continue
        name = nodes.unique_name(parsed["name"], names)
        proxy = dict(parsed["proxy"])
        proxy["name"] = name
        entries.append({"id": id_for_link(line), "name": name, "link": line, "proxy": proxy})
        links.add(line)
        names.add(name)
        added += 1
    if added:
        manual["node_count"] = len(entries)
        manual["updated_at"] = int(time.time())
        _normalize_profile(manual)
    return {"added": added, "duplicates": duplicates, "errors": errors, "profile": manual}


def remove_node(st, profile_id, needle):
    profile = find(st, profile_id)
    if not profile or profile.get("kind") != "manual":
        raise ProfileError("not a manual profile")
    needle = str(needle or "")
    entries = profile.get("nodes") or []
    remaining = [
        node
        for node in entries
        if isinstance(node, dict) and node.get("id") != needle and node.get("name") != needle
    ]
    if len(remaining) == len(entries):
        raise ProfileError("unknown node")
    profile["nodes"] = remaining
    profile["node_count"] = len(remaining)
    profile["updated_at"] = int(time.time())
    if profile.get("last_node") == needle:
        profile["last_node"] = "AUTO"
    settings = st.get("settings") if isinstance(st.get("settings"), dict) else {}
    if settings.get("last_node") == needle:
        settings["last_node"] = "AUTO"
        st["settings"] = settings
    dropped = False
    if not remaining:
        drop(st, profile_id)
        dropped = True
    return {"dropped": dropped, "profile": None if dropped else profile}


def drop(st, profile_id):
    profile = find(st, profile_id)
    if not profile:
        return None
    _profile_list(st).remove(profile)
    if st.get("active_profile") == profile_id:
        st["active_profile"] = _profile_list(st)[0]["id"] if _profile_list(st) else ""
    return profile


def remove_cache(profile_id):
    try:
        import os

        os.unlink(paths.profile_file(profile_id))
    except (OSError, ValueError):
        pass


def set_last_node(st, name):
    profile = active(st)
    if profile is not None:
        profile["last_node"] = str(name or "AUTO")
