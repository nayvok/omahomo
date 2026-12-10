"""Profile model: subscriptions and the manual VLESS profile.

Profiles own the mihomo source: every profile has one YAML cache file and the
active profile decides which one is rendered into the running config. This
module is pure model plus cache file handling; the transactional apply/reload
lives in ``commands`` so there is a single place that talks to the core.
"""

import copy
import hashlib
import re
import time

from . import config, nodes, paths
from .util import atomic_write, read_text

MANUAL_ID = "manual"
MANUAL_NAME = "Мои серверы"

PROFILE_ID = re.compile(r"^[a-z0-9][a-z0-9-]*$")


class ProfileError(RuntimeError):
    pass


def _hash(value, length=8):
    return hashlib.sha256(str(value).encode("utf-8")).hexdigest()[:length]


def id_for_url(url):
    return "sub-" + _hash(url)


def id_for_link(link):
    return "n-" + _hash(link)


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
    return version < 3 or any(
        not isinstance(profile, dict) or not PROFILE_ID.match(str(profile.get("id") or ""))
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
    if version < 3:
        legacy = st.get("subscription")
        if not profiles and isinstance(legacy, dict) and legacy.get("url"):
            profile = _subscription_from_legacy(legacy, st)
            profiles.append(profile)
            st["active_profile"] = profile["id"]
            _copy_legacy_cache(profile["id"])
            changed = True
        if not st.get("active_profile") and profiles:
            st["active_profile"] = profiles[0]["id"]
            changed = True
        st["version"] = 3
        changed = True
    for profile in profiles:
        if _normalize_profile(profile):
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
    }


def _normalize_profile(profile):
    if not isinstance(profile, dict):
        return False
    changed = False
    if not isinstance(profile.get("id"), str) or not PROFILE_ID.match(profile["id"]):
        profile["id"] = "sub-" + _hash(repr(profile)) if profile.get("url") else MANUAL_ID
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
        if not profile.get("format"):
            profile["format"] = "manual"
            changed = True
    if not profile.get("last_node"):
        profile["last_node"] = "AUTO"
        changed = True
    return changed


def _copy_legacy_cache(profile_id):
    try:
        body = read_text(paths.source_file())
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
            "interval_hours": 0,
            "userinfo": {},
            "node_count": len(profile.get("nodes") or []),
            "updated_at": profile.get("updated_at") or 0,
            "last_node": profile.get("last_node") or "AUTO",
            "nodes": [
                {"id": node.get("id") or "", "name": node.get("name") or ""}
                for node in (profile.get("nodes") or [])
                if isinstance(node, dict)
            ],
        }
    return {
        "id": profile.get("id") or "",
        "kind": "subscription",
        "name": profile.get("name") or profile.get("provider") or "VPN",
        "provider": profile.get("provider") or "",
        "format": profile.get("format") or "clash",
        "interval_hours": profile.get("interval_hours") or 6,
        "userinfo": profile.get("userinfo") or {},
        "node_count": profile.get("node_count") or 0,
        "updated_at": profile.get("updated_at") or 0,
        "last_node": profile.get("last_node") or "AUTO",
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
        text = read_text(paths.profile_file(profile["id"]))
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
                text = read_text(paths.source_file())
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
        current = read_text(paths.profile_file(profile["id"]))
    except (OSError, ValueError):
        current = ""
    if current != text:
        _write_cache(profile["id"], text)
    return True


def upsert_subscription(st, url, body, headers, meta):
    profile = find(st, id_for_url(url))
    if not profile:
        profile = {
            "id": id_for_url(url),
            "kind": "subscription",
            "url": url,
            "last_node": "AUTO",
        }
        _profile_list(st).append(profile)
    provider = meta.get("provider") or "VPN"
    profile.update(
        {
            "name": provider,
            "provider": provider,
            "format": meta.get("format") or "clash",
            "interval_hours": meta.get("interval_hours") or 6,
            "userinfo": meta.get("userinfo") or {},
            "node_count": meta.get("node_count") or 0,
            "updated_at": meta.get("fetched_at") or int(time.time()),
            "sha256": meta.get("sha256") or "",
        }
    )
    if profile.get("last_node") not in (None, "", "AUTO"):
        names = config.proxy_names(body)
        if profile.get("last_node") not in names:
            profile["last_node"] = "AUTO"
    _write_cache(profile["id"], body)
    return profile


def add_links(st, text):
    if len(str(text or "").encode("utf-8", errors="replace")) > 4 * 1024 * 1024:
        raise ProfileError("vless input is too large")
    manual = ensure_manual(st)
    entries = manual.get("nodes")
    if not isinstance(entries, list):
        entries = []
        manual["nodes"] = entries
    links = {str(node.get("link") or "") for node in entries if isinstance(node, dict)}
    names = {str(node.get("name") or "") for node in entries if isinstance(node, dict)}
    added = 0
    errors = []
    for line in str(text or "").splitlines():
        line = line.strip()
        if not line or line in links:
            continue
        if added >= 500:
            errors.append("too many vless links")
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
    return {"added": added, "errors": errors, "profile": manual}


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
