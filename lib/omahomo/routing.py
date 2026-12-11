"""Routing profiles: built-in presets and Happ/INCY JSON imports.

The core renders mihomo rule-providers and rules from a routing profile.  A
profile may come from a subscription (``routing``/``autorouting`` response
headers or a ``://routing/onadd/`` line in the body), from a URL, or from a
base64/JSON value pasted by the user.
"""

import base64
import hashlib
import ipaddress
import json
import re
import urllib.parse

BUILTIN_DIRECT = "builtin:direct"
BUILTIN_GLOBAL = "builtin:global"
BUILTIN_DEFAULT = BUILTIN_GLOBAL
BUILTIN_IDS = (BUILTIN_GLOBAL, BUILTIN_DIRECT)
SWITCH_MODES = ("auto", "ask", "off")

LEGACY_SELECTION = {
    "roscomvpn": BUILTIN_GLOBAL,
    "builtin:roscomvpn": BUILTIN_GLOBAL,
    "subscription": "auto",
}

META_SITE = "https://cdn.jsdelivr.net/gh/MetaCubeX/meta-rules-dat@meta/geo/geosite/%s.mrs"
META_IP = "https://cdn.jsdelivr.net/gh/MetaCubeX/meta-rules-dat@meta/geo/geoip/%s.mrs"
ROS_SITE = "https://cdn.jsdelivr.net/gh/hydraponique/roscomvpn-geosite@release/mihomo/%s.mrs"
ROS_IP = "https://cdn.jsdelivr.net/gh/hydraponique/roscomvpn-geoip@release/mihomo/%s.mrs"

# Names that exist in the RoscomVPN rule sets but not in MetaCubeX.
ROS_SITE_ONLY = {"whitelist", "torrent", "twitch-ads"}
ROS_IP_ONLY = {"direct"}

GEOSITE_ALIASES = {
    "ru": "category-ru",
    "geolocation-ru": "category-ru",
    "ads": "category-ads",
}

MAX_PROFILE_BYTES = 512 * 1024
MAX_LIST_ITEMS = 1500
MAX_ITEM_LENGTH = 320
MAX_PROVIDERS = 64
MAX_RULES = 5000
MAX_STORED_PROFILES = 200

ROUTE_KEYS = ("block", "proxy", "direct")
DEFAULT_ROUTE_ORDER = ("block", "proxy", "direct")

# Names that exist in the RoscomVPN rule sets. Used only when an imported
# profile points at the RoscomVPN geo files, to decide whether a token should
# use the RoscomVPN MRS catalogue or fall back to MetaCubeX.
ROSCOM_SITE_NAMES = {
    "private", "category-ru", "whitelist", "microsoft", "apple",
    "google-play", "epicgames", "origin", "riot", "escapefromtarkov",
    "steam", "twitch", "pinterest", "faceit", "github", "twitch-ads",
    "youtube", "telegram", "win-spy", "torrent", "category-ads",
}
ROS_IP_NAMES = {"private", "direct", "whitelist"}

_LINK_RE = re.compile(
    r"(?:(?:[a-zA-Z][a-zA-Z0-9+.-]*)?:)?//(auto)?routing/(?:onadd|add)/([^\s\"']+)"
)
_JSON_B64_RE = re.compile(r"^[A-Za-z0-9+/=_-]+$")
_SLUG_RE = re.compile(r"[^a-z0-9_-]+")
_SAFE_RULE_RE = re.compile(r"^[^\s,\#]+$")


class RoutingError(RuntimeError):
    pass


def _slug(value, limit=36):
    text = _SLUG_RE.sub("-", str(value or "").strip().lower()).strip("-")
    return (text or "profile")[:limit]


def _digest(value, length=8):
    return hashlib.sha256(str(value).encode("utf-8")).hexdigest()[:length]


def _bool(value, default=False):
    if isinstance(value, bool):
        return value
    text = str(value or "").strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off"):
        return False
    return default


def _clean_text(value, limit=MAX_ITEM_LENGTH):
    text = str(value or "").strip()
    if len(text) > limit:
        text = text[:limit]
    return text


def _clean_list(value, limit=MAX_LIST_ITEMS):
    if not isinstance(value, (list, tuple)):
        return []
    result = []
    seen = set()
    for item in value:
        text = _clean_text(item)
        if not text or text in seen:
            continue
        seen.add(text)
        result.append(text)
        if len(result) >= limit:
            break
    return result


def _last_updated(value):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return 0
    return max(0, min(number, 4102444800))


def _http_url(value):
    text = _clean_text(value, 2048)
    if not text or re.search(r"[\x00-\x20\x7f]", text):
        return ""
    parsed = urllib.parse.urlsplit(text)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""
    if parsed.username or parsed.password:
        return ""
    return text


def _dns_url(value):
    # mihomo accepts DoH/DoT-style nameservers, not plain http://.
    url = _http_url(value)
    return url if url.lower().startswith("https://") else ""


def _dns_hosts(value):
    if not isinstance(value, dict):
        return {}
    result = {}
    for key, item in list(value.items())[:512]:
        name = _clean_text(key, 253)
        address = _clean_text(item, 64)
        if not name or not address or "," in name or " " in name:
            continue
        try:
            ipaddress.ip_address(address)
        except ValueError:
            continue
        result[name] = address
    return result


def normalize_profile(raw):
    """Validate and canonicalise a Happ/INCY routing profile."""
    if not isinstance(raw, dict):
        raise RoutingError("routing profile must be a JSON object")
    name = _clean_text(raw.get("Name") or raw.get("name") or "Routing", 80) or "Routing"
    order = _clean_text(raw.get("RouteOrder") or raw.get("routeorder") or "", 80).lower()
    tokens = [part for part in re.split(r"[-_,\s]+", order) if part in ROUTE_KEYS]
    route_order = []
    for key in tokens + list(DEFAULT_ROUTE_ORDER):
        if key not in route_order:
            route_order.append(key)
    profile = {
        "Name": name,
        "GlobalProxy": _bool(raw.get("GlobalProxy"), True),
        "LastUpdated": _last_updated(raw.get("LastUpdated")),
        "RouteOrder": "-".join(route_order),
        "DomainStrategy": _clean_text(raw.get("DomainStrategy") or "AsIs", 32),
        "FakeDNS": _bool(raw.get("FakeDNS"), False),
        "RemoteDNSType": _clean_text(raw.get("RemoteDNSType") or "DoH", 8),
        "RemoteDNSDomain": _dns_url(raw.get("RemoteDNSDomain")),
        "RemoteDNSIP": _clean_text(raw.get("RemoteDNSIP") or raw.get("RemoteDns") or "", 64),
        "DomesticDNSType": _clean_text(raw.get("DomesticDNSType") or "DoU", 8),
        "DomesticDNSDomain": _dns_url(raw.get("DomesticDNSDomain")),
        "DomesticDNSIP": _clean_text(raw.get("DomesticDNSIP") or raw.get("DomesticDns") or "", 64),
        "DnsHosts": _dns_hosts(raw.get("DnsHosts")),
        "DirectSites": _clean_list(raw.get("DirectSites")),
        "DirectIp": _clean_list(raw.get("DirectIp")),
        "ProxySites": _clean_list(raw.get("ProxySites")),
        "ProxyIp": _clean_list(raw.get("ProxyIp")),
        "BlockSites": _clean_list(raw.get("BlockSites")),
        "BlockIp": _clean_list(raw.get("BlockIp")),
        "Geoipurl": _http_url(raw.get("Geoipurl")),
        "Geositeurl": _http_url(raw.get("Geositeurl")),
    }
    for key in ("RemoteDNSIP", "DomesticDNSIP"):
        if profile[key]:
            try:
                ipaddress.ip_address(profile[key])
            except ValueError:
                profile[key] = ""
    return profile


def _catalog_name(url):
    text = str(url or "").lower()
    if "roscomvpn" in text:
        return "RoscomVPN"
    if "metacube" in text:
        return "MetaCubeX"
    return "Custom"


def _provider(key, behavior, url, interval=86400, proxy="PROXY"):
    return {
        "key": key,
        "behavior": behavior,
        "format": "mrs",
        "url": url,
        "interval": int(interval),
        "proxy": proxy,
        "source": _catalog_name(url),
    }


def _private_providers():
    # Private/local lists must not depend on the tunnel being reachable: they
    # are the rules that keep LAN traffic off the proxy. Download them direct.
    return [
        _provider("private-domains", "domain", META_SITE % "private", 2592000, proxy="DIRECT"),
        _provider("private-ips", "ipcidr", META_IP % "private", 2592000, proxy="DIRECT"),
    ]


def builtin_plan(profile_id=BUILTIN_DEFAULT):
    """Return the routing plan for a built-in preset."""
    if profile_id == BUILTIN_DIRECT:
        return {
            "id": BUILTIN_DIRECT,
            "name": "Direct",
            "providers": _private_providers(),
            "rules": [
                "RULE-SET,private-ips,DIRECT,no-resolve",
                "RULE-SET,private-domains,DIRECT",
                "MATCH,DIRECT",
            ],
            "dns": {},
        }
    return {
        "id": BUILTIN_GLOBAL,
        "name": "Global",
        "providers": _private_providers(),
        "rules": [
            "RULE-SET,private-ips,DIRECT,no-resolve",
            "RULE-SET,private-domains,DIRECT",
            "MATCH,PROXY",
        ],
        "dns": {},
    }


def builtin_ids():
    return list(BUILTIN_IDS)


def _site_base(profile):
    url = str(profile.get("Geositeurl") or "")
    roscom = "roscomvpn" in url.lower()
    return (ROS_SITE if roscom else META_SITE), roscom


def _ip_base(profile):
    url = str(profile.get("Geoipurl") or "")
    roscom = "roscomvpn" in url.lower()
    return (ROS_IP if roscom else META_IP), roscom


def _provider_key(prefix, name, used):
    base = "%s-%s" % (prefix, _slug(name, 28))
    if base not in used:
        used.add(base)
        return base
    base = "%s-%s" % (base[:40], _digest(name, 6))
    while base in used:
        base += "x"
    used.add(base)
    return base


def _site_rules(token, target, providers, cache, used, sites_base, sites_ros):
    text = _clean_text(token)
    if not text:
        return []
    lower = text.lower()
    if lower.startswith("geosite:"):
        name = text.split(":", 1)[1].strip().lower()
        name = GEOSITE_ALIASES.get(name, name)
        if not re.fullmatch(r"[a-z0-9._-]{1,80}", name):
            return []
        if name in ROS_SITE_ONLY:
            base = ROS_SITE
        elif sites_ros and name not in ROSCOM_SITE_NAMES:
            base = META_SITE
        else:
            base = sites_base
        url = base % name
        key = cache.get(url)
        if key is None:
            key = _provider_key("site", name, used)
            providers.append(_provider(key, "domain", url))
            cache[url] = key
        return ["RULE-SET,%s,%s" % (key, target)]
    if ":" in text:
        kind, value = text.split(":", 1)
        kind = kind.strip().lower()
        value = value.strip()
        if not value or not _SAFE_RULE_RE.match(value):
            return []
        if kind == "domain":
            return ["DOMAIN-SUFFIX,%s,%s" % (value, target)]
        if kind == "full":
            return ["DOMAIN,%s,%s" % (value, target)]
        if kind == "keyword":
            return ["DOMAIN-KEYWORD,%s,%s" % (value, target)]
        if kind in ("regexp", "regex"):
            return ["DOMAIN-REGEX,%s,%s" % (value, target)]
        return []
    if not _SAFE_RULE_RE.match(text):
        return []
    return ["DOMAIN-SUFFIX,%s,%s" % (text.lstrip("+."), target)]


def _ip_rules(token, target, providers, cache, used, ips_base, ips_ros):
    text = _clean_text(token)
    if not text:
        return []
    if text.lower().startswith("geoip:"):
        name = text.split(":", 1)[1].strip().lower()
        if not re.fullmatch(r"[a-z0-9._-]{1,80}", name):
            return []
        if name in ROS_IP_ONLY:
            base = ROS_IP
        elif ips_ros and name not in ROS_IP_NAMES:
            base = META_IP
        else:
            base = ips_base
        url = base % name
        key = cache.get(url)
        if key is None:
            key = _provider_key("ip", name, used)
            providers.append(_provider(key, "ipcidr", url))
            cache[url] = key
        return ["RULE-SET,%s,%s,no-resolve" % (key, target)]
    try:
        network = ipaddress.ip_network(text, strict=False)
    except ValueError:
        return []
    rule = "IP-CIDR6" if network.version == 6 else "IP-CIDR"
    return ["%s,%s,%s,no-resolve" % (rule, network, target)]


def _dns_overrides(profile):
    overrides = {}
    remote = profile.get("RemoteDNSDomain")
    domestic_url = profile.get("DomesticDNSDomain")
    domestic_ip = profile.get("DomesticDNSIP")
    remote_ip = profile.get("RemoteDNSIP")
    if remote:
        overrides["nameserver"] = [remote + "#PROXY"]
    elif remote_ip:
        overrides["nameserver"] = [remote_ip + "#PROXY"]
    if domestic_url:
        overrides["direct-nameserver"] = [domestic_url]
        overrides["default-nameserver"] = [domestic_ip] if domestic_ip else []
    elif domestic_ip:
        overrides["direct-nameserver"] = [domestic_ip]
        overrides["default-nameserver"] = [domestic_ip]
    if overrides.get("default-nameserver") == []:
        overrides.pop("default-nameserver")
    hosts = profile.get("DnsHosts") or {}
    if hosts:
        overrides["hosts"] = hosts
    return overrides


def plan_from_data(profile):
    """Turn a normalised Happ/INCY profile into a mihomo plan."""
    profile = normalize_profile(profile)
    sites_base, sites_ros = _site_base(profile)
    ips_base, ips_ros = _ip_base(profile)
    providers = _private_providers()
    used = {item["key"] for item in providers}
    cache = {item["url"]: item["key"] for item in providers}
    rules = [
        "RULE-SET,private-ips,DIRECT,no-resolve",
        "RULE-SET,private-domains,DIRECT",
    ]
    seen = set(rules)
    route_order = [part for part in str(profile.get("RouteOrder") or "").split("-") if part in ROUTE_KEYS]
    if not route_order:
        route_order = list(DEFAULT_ROUTE_ORDER)
    groups = {
        "block": ("BlockSites", "BlockIp", "REJECT"),
        "proxy": ("ProxySites", "ProxyIp", "PROXY"),
        "direct": ("DirectSites", "DirectIp", "DIRECT"),
    }
    for group in route_order:
        sites, ips, target = groups[group]
        for token in profile.get(sites) or []:
            for rule in _site_rules(token, target, providers, cache, used, sites_base, sites_ros):
                if rule not in seen:
                    seen.add(rule)
                    rules.append(rule)
        for token in profile.get(ips) or []:
            for rule in _ip_rules(token, target, providers, cache, used, ips_base, ips_ros):
                if rule not in seen:
                    seen.add(rule)
                    rules.append(rule)
    rules.append("MATCH,%s" % ("PROXY" if profile.get("GlobalProxy", True) else "DIRECT"))
    if len(providers) > MAX_PROVIDERS:
        raise RoutingError("routing profile has too many rule providers")
    if len(rules) > MAX_RULES:
        raise RoutingError("routing profile has too many rules")
    return {
        "id": "",
        "name": profile.get("Name") or "Routing",
        "providers": providers,
        "rules": rules,
        "dns": _dns_overrides(profile),
    }


def _invalid_categories(profile):
    """Return category tokens whose names cannot become a valid MRS file."""
    invalid = []
    for key in ("DirectSites", "ProxySites", "BlockSites"):
        for token in profile.get(key) or []:
            text = _clean_text(token)
            lower = text.lower()
            for prefix in ("geosite:", "geoip:"):
                if not lower.startswith(prefix):
                    continue
                name = text.split(":", 1)[1].strip().lower()
                if not re.fullmatch(r"[a-z0-9._-]{1,80}", name):
                    invalid.append(text[:100])
                break
    for key in ("DirectIp", "ProxyIp", "BlockIp"):
        for token in profile.get(key) or []:
            text = _clean_text(token)
            if text.lower().startswith("geoip:"):
                name = text.split(":", 1)[1].strip().lower()
                if not re.fullmatch(r"[a-z0-9._-]{1,80}", name):
                    invalid.append(text[:100])
    return sorted(set(invalid))


def _catalog_fallbacks(profile):
    """Category names that fall back from RoscomVPN to MetaCubeX."""
    _sites_base, sites_ros = _site_base(profile)
    _ips_base, ips_ros = _ip_base(profile)
    fallback = []
    if sites_ros:
        for key in ("DirectSites", "ProxySites", "BlockSites"):
            for token in profile.get(key) or []:
                text = _clean_text(token)
                if not text.lower().startswith("geosite:"):
                    continue
                name = text.split(":", 1)[1].strip().lower()
                name = GEOSITE_ALIASES.get(name, name)
                if name and name not in ROSCOM_SITE_NAMES and name not in ROS_SITE_ONLY:
                    fallback.append("geosite:" + name)
    if ips_ros:
        for key in ("DirectIp", "ProxyIp", "BlockIp"):
            for token in profile.get(key) or []:
                text = _clean_text(token)
                if not text.lower().startswith("geoip:"):
                    continue
                name = text.split(":", 1)[1].strip().lower()
                if name and name not in ROS_IP_NAMES and name not in ROS_IP_ONLY:
                    fallback.append("geoip:" + name)
    return sorted(set(fallback))


def _routing_warnings(profile):
    warnings = []
    invalid = _invalid_categories(profile)
    if invalid:
        warnings.append({"code": "invalid_categories", "items": invalid[:12]})
    for key, label in (("Geositeurl", "geosite"), ("Geoipurl", "geoip")):
        url = str(profile.get(key) or "")
        if url and "roscomvpn" not in url.lower():
            warnings.append({"code": "custom_url_ignored", "kind": label, "url": url[:300]})
    fallback = _catalog_fallbacks(profile)
    if fallback:
        warnings.append({"code": "roscom_fallback", "items": fallback[:12]})
    return warnings


def geo_summary(plan, profile=None):
    """Summarise which MRS catalogues a routing plan will download.

    ``cached`` is informational: mihomo owns the download and may refresh a
    file at any time. It lets the details page say whether the first connect
    still has to fetch rule data instead of implying it is already local.
    """
    providers = [item for item in (plan or {}).get("providers") or [] if isinstance(item, dict)]
    counts = {}
    for item in providers:
        source = str(item.get("source") or _catalog_name(item.get("url")))
        counts[source] = counts.get(source, 0) + 1
    sources = [name for name in ("MetaCubeX", "RoscomVPN", "Custom") if name in counts]
    cached = 0
    updated_at = 0
    try:
        from . import paths

        ruleset = paths.runtime_dir() / "ruleset"
        for item in providers:
            key = str(item.get("key") or "")
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", key):
                continue
            try:
                stat = (ruleset / (key + ".mrs")).stat()
            except OSError:
                continue
            cached += 1
            updated_at = max(updated_at, int(stat.st_mtime))
    except Exception:
        pass
    return {
        "sources": sources,
        "sets": len(providers),
        "cached": cached,
        "updated_at": updated_at,
        "warnings": _routing_warnings(profile or {}),
    }


def _local_host(host):
    value = str(host or "").strip().rstrip(".").lower()
    if not value:
        return True
    if value == "localhost" or value.endswith(".local"):
        return True
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return False
    return any(
        (
            address.is_private,
            address.is_loopback,
            address.is_link_local,
            address.is_reserved,
            address.is_multicast,
            address.is_unspecified,
        )
    )


def _remote_url(value):
    """Validate a routing URL without allowing provider-controlled SSRF.

    Subscription metadata can point at any URL. Localhost, link-local and
    private ranges are not a routing source; refusing them also keeps a
    malicious provider from probing the user's LAN through the helper.
    """
    url = _http_url(value)
    if not url:
        raise RoutingError("routing url must be http(s)")
    try:
        host = urllib.parse.urlsplit(url).hostname
    except ValueError as exc:
        raise RoutingError("routing url is invalid") from exc
    if _local_host(host):
        raise RoutingError("routing url points to a local address")
    return url


def _raw_github(url):
    parsed = urllib.parse.urlsplit(url)
    if parsed.hostname not in ("github.com", "www.github.com"):
        return url
    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) >= 5 and parts[2] in ("blob", "raw"):
        owner, repo, _kind, branch = parts[:4]
        rest = "/".join(parts[4:])
        return "https://raw.githubusercontent.com/%s/%s/%s/%s" % (owner, repo, branch, rest)
    return url


def fetch_json(url):
    url = _raw_github(_remote_url(url))
    try:
        from . import subscription

        body, _headers, final = subscription.fetch(url, timeout=25, attempts=1)
    except Exception as exc:
        raise RoutingError("routing download failed: %s" % exc) from exc
    try:
        final_host = urllib.parse.urlsplit(str(final or "")).hostname
    except ValueError:
        final_host = None
    if final_host and _local_host(final_host):
        raise RoutingError("routing url redirected to a local address")
    return _parse_json(body)


def _parse_json(text):
    value = str(text or "").strip().lstrip("\ufeff")
    if len(value.encode("utf-8", errors="replace")) > MAX_PROFILE_BYTES:
        raise RoutingError("routing profile is too large")
    if not value:
        raise RoutingError("routing profile is empty")
    try:
        data = json.loads(value)
    except ValueError as exc:
        raise RoutingError("routing profile is not valid JSON") from exc
    if not isinstance(data, dict):
        raise RoutingError("routing profile must be a JSON object")
    return data


def _decode_base64(value):
    text = re.sub(r"\s+", "", str(value or "").strip())
    if len(text) < 16 or not _JSON_B64_RE.fullmatch(text):
        return None
    # Happ/INCY links sometimes use the URL-safe alphabet.
    text = text.replace("-", "+").replace("_", "/")
    padded = text + "=" * ((4 - len(text) % 4) % 4)
    try:
        raw = base64.b64decode(padded, validate=False)
    except Exception:
        return None
    if len(raw) > MAX_PROFILE_BYTES:
        raise RoutingError("routing profile is too large")
    try:
        decoded = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return _parse_json(decoded)


def decode_value(value, allow_url=True):
    """Decode a header/body value, deeplink, URL or base64 JSON."""
    text = str(value or "").strip()
    if not text:
        raise RoutingError("empty routing profile")
    lower = text.lower()
    if lower in ("off", "://routing/off", "incy://routing/off", "happ://routing/off"):
        return None
    match = _LINK_RE.search(text)
    if match:
        auto = bool(match.group(1))
        payload = match.group(2).strip()
        if payload.startswith(("http://", "https://")):
            url = _http_url(payload)
            if not url:
                raise RoutingError("routing url must be http(s)")
            return {"url": url, "auto": auto}
        data = _decode_base64(payload)
        if data is None:
            raise RoutingError("routing deeplink is not base64 JSON")
        return {"data": data, "auto": auto}
    if text.startswith(("http://", "https://")):
        if not allow_url:
            raise RoutingError("routing url is not allowed here")
        url = _http_url(text)
        if not url:
            raise RoutingError("routing url must be http(s)")
        return {"url": url, "auto": True}
    if text.startswith("{"):
        return {"data": _parse_json(text), "auto": False}
    data = _decode_base64(text)
    if data is not None:
        return {"data": data, "auto": False}
    raise RoutingError("routing profile must be JSON, base64 or a link")


def extract(headers, body):
    """Return routing candidates from subscription headers and body."""
    result = []
    headers = {str(key).lower(): value for key, value in (headers or {}).items()}
    static = str(headers.get("routing") or "").strip()
    auto = str(headers.get("autorouting") or "").strip()
    enabled = str(headers.get("routing-enable") or "").strip().lower()
    if enabled in ("0", "false", "no", "off"):
        static = ""
    if static and static.lower() not in ("off", "://routing/off", "incy://routing/off", "happ://routing/off"):
        result.append({"value": static, "auto": False, "source": "header:routing"})
    if auto and auto.lower() not in ("off", "://routing/off", "incy://routing/off", "happ://routing/off"):
        result.append({"value": auto, "auto": True, "source": "header:autorouting"})
    if not result:
        seen = set()
        for line in str(body or "").splitlines()[:300]:
            text = line.strip().lstrip("#").strip()
            if "routing/" not in text:
                continue
            match = _LINK_RE.search(text)
            if not match or text in seen:
                continue
            seen.add(text)
            result.append(
                {
                    "value": text,
                    "auto": bool(match.group(1)),
                    "source": "body",
                }
            )
            if len(result) >= 4:
                break
    return result


def _profile_id(data, source_profile="", url=""):
    seed = "%s|%s" % (source_profile or url or "manual", data.get("Name") or "Routing")
    return "route-" + _digest(seed, 10)


def _stored_profiles(st):
    value = st.get("routing_profiles")
    if not isinstance(value, list):
        value = []
        st["routing_profiles"] = value
    clean = [profile for profile in value if isinstance(profile, dict)]
    if len(clean) != len(value):
        st["routing_profiles"] = clean
        value = clean
    return value


def find(st, profile_id):
    wanted = str(profile_id or "")
    for profile in _stored_profiles(st):
        if profile.get("id") == wanted:
            return profile
    return None


def public(profile):
    return _public(profile)


def editable(profile):
    """A locally owned profile can be edited; subscription and URL copies cannot."""
    if not profile or profile.get("id") in BUILTIN_IDS:
        return False
    return profile.get("source") != "subscription" and not profile.get("url")


def selected(st):
    settings = st.get("settings")
    if not isinstance(settings, dict):
        settings = {}
        st["settings"] = settings
    value = str(settings.get("routing") or BUILTIN_DEFAULT)
    if value in BUILTIN_IDS:
        return value
    if find(st, value):
        return value
    return BUILTIN_DEFAULT


def needs_normalize(st):
    settings = st.get("settings") if isinstance(st.get("settings"), dict) else {}
    value = settings.get("routing")
    if value in LEGACY_SELECTION:
        return True
    if settings.get("routing_switch") not in SWITCH_MODES:
        return True
    suggestion = settings.get("routing_suggestion")
    if not isinstance(suggestion, dict):
        return True
    if suggestion.get("id") and not find(st, suggestion.get("id")):
        return True
    routes = st.get("routing_profiles")
    if not isinstance(routes, list):
        return True
    if any(not isinstance(profile, dict) for profile in routes):
        return True
    if any(
        not isinstance(profile.get("data"), dict)
        or not isinstance(profile.get("id"), str)
        or not isinstance(profile.get("name"), str)
        for profile in routes
    ):
        return True
    if value and value not in BUILTIN_IDS and not find(st, value):
        return True
    if not value:
        return True
    if not isinstance(settings.get("routing_explicit"), bool):
        return True
    return False


def normalize_state(st):
    """Convert the legacy routing setting and sanitise stored profiles."""
    changed = False
    profiles = st.get("routing_profiles")
    if not isinstance(profiles, list):
        profiles = []
        st["routing_profiles"] = profiles
        changed = True
    clean = []
    for profile in profiles:
        if not isinstance(profile, dict):
            changed = True
            continue
        if not profile.get("id") or not profile.get("name"):
            changed = True
            continue
        if not isinstance(profile.get("data"), dict):
            changed = True
            continue
        if not isinstance(profile.get("auto"), bool):
            profile["auto"] = bool(profile.get("auto"))
            changed = True
        if not isinstance(profile.get("updated_at"), int):
            try:
                profile["updated_at"] = int(profile.get("updated_at") or 0)
            except (TypeError, ValueError):
                profile["updated_at"] = 0
            changed = True
        if not isinstance(profile.get("last_updated"), int):
            try:
                profile["last_updated"] = int(profile.get("last_updated") or 0)
            except (TypeError, ValueError):
                profile["last_updated"] = 0
            changed = True
        clean.append(profile)
    if len(clean) != len(profiles):
        st["routing_profiles"] = clean
        profiles = clean
    settings = st.get("settings")
    if not isinstance(settings, dict):
        settings = {}
        st["settings"] = settings
    if not isinstance(settings.get("routing_explicit"), bool):
        settings["routing_explicit"] = False
        changed = True
    mode = str(settings.get("routing_switch") or "").strip().lower()
    if mode not in SWITCH_MODES:
        settings["routing_switch"] = "auto"
        changed = True
    suggestion = settings.get("routing_suggestion")
    if not isinstance(suggestion, dict):
        settings["routing_suggestion"] = {}
        changed = True
    else:
        suggestion_id = str(suggestion.get("id") or "").strip()
        if suggestion_id and not find(st, suggestion_id):
            settings["routing_suggestion"] = {}
            changed = True
        elif suggestion_id:
            clean = {
                "id": suggestion_id,
                "name": str(suggestion.get("name") or "")[:120],
                "source_name": str(suggestion.get("source_name") or "")[:200],
                "at": int(suggestion.get("at") or 0) if str(suggestion.get("at") or "0").isdigit() else 0,
            }
            if clean != suggestion:
                settings["routing_suggestion"] = clean
                changed = True
    value = settings.get("routing")
    if value in ("roscomvpn", "builtin:roscomvpn"):
        imported = next((item for item in profiles if item.get("name") == "RoscomVPN"), None)
        settings["routing"] = imported["id"] if imported else BUILTIN_GLOBAL
        return True
    if value == "subscription":
        imported = [item for item in profiles if item.get("source") == "subscription"]
        settings["routing"] = imported[0]["id"] if imported else BUILTIN_GLOBAL
        return True
    if not value or (value not in BUILTIN_IDS and not find(st, value)):
        settings["routing"] = BUILTIN_DEFAULT
        return True
    return changed


def _public(profile):
    if not profile:
        return None
    return {
        "id": profile.get("id") or "",
        "name": profile.get("name") or "Routing",
        "source": profile.get("source") or "",
        "source_profile": profile.get("source_profile") or "",
        "source_name": profile.get("source_name") or "",
        "auto": bool(profile.get("auto")),
        "url": profile.get("url") or "",
        "last_updated": int(profile.get("last_updated") or 0),
        "updated_at": int(profile.get("updated_at") or 0),
        "error": profile.get("error") or "",
        "editable": editable(profile),
    }


def switch_mode(st):
    settings = st.get("settings") if isinstance(st.get("settings"), dict) else {}
    mode = str(settings.get("routing_switch") or "auto").strip().lower()
    return mode if mode in SWITCH_MODES else "auto"


def suggestion(st):
    settings = st.get("settings") if isinstance(st.get("settings"), dict) else {}
    raw = settings.get("routing_suggestion")
    if not isinstance(raw, dict):
        return {}
    profile_id = str(raw.get("id") or "").strip()
    profile = find(st, profile_id)
    if profile is None:
        return {}
    return {
        "id": profile_id,
        "name": str(raw.get("name") or profile.get("name") or "Routing")[:120],
        "source_name": str(raw.get("source_name") or profile.get("source_name") or "")[:200],
        "at": int(raw.get("at") or 0),
    }


def set_suggestion(st, profile):
    settings = st.get("settings")
    if not isinstance(settings, dict):
        settings = {}
        st["settings"] = settings
    if not profile:
        settings["routing_suggestion"] = {}
        return
    current = settings.get("routing_suggestion")
    imported_at = int(profile.get("updated_at") or 0)
    if isinstance(current, dict) and current.get("id") == profile.get("id") and current.get("at") == imported_at:
        return
    settings["routing_suggestion"] = {
        "id": str(profile.get("id") or ""),
        "name": str(profile.get("name") or "Routing")[:120],
        "source_name": str(profile.get("source_name") or "")[:200],
        "at": imported_at,
    }


def clear_suggestion(st):
    settings = st.get("settings")
    if isinstance(settings, dict) and settings.get("routing_suggestion") not in (None, {}):
        settings["routing_suggestion"] = {}


def status(st):
    selected_id = selected(st)
    profiles = [_public(profile) for profile in _stored_profiles(st)]
    active = None
    if selected_id not in BUILTIN_IDS:
        active = next((item for item in profiles if item["id"] == selected_id), None)
    meta = st.get("meta") if isinstance(st.get("meta"), dict) else {}
    return {
        "selected": selected_id,
        "builtins": builtin_ids(),
        "profiles": profiles,
        "active": active,
        "error": str(meta.get("routing_error") or ""),
        "switch": switch_mode(st),
        "suggestion": suggestion(st),
    }


def plan(st):
    selected_id = selected(st)
    if selected_id in BUILTIN_IDS:
        return builtin_plan(selected_id)
    profile = find(st, selected_id)
    if not profile:
        return builtin_plan()
    try:
        return plan_from_data(profile.get("data") or {})
    except RoutingError:
        return builtin_plan()


def _store_profile(st, data, source="", source_profile="", source_name="", url="", auto=False):
    profile_id = _profile_id(data, source_profile, url)
    existing = find(st, profile_id)
    if existing is None:
        for item in _stored_profiles(st):
            if item.get("name") != data.get("Name"):
                continue
            left = {
                key: value
                for key, value in (item.get("data") or {}).items()
                if key != "LastUpdated"
            }
            right = {
                key: value for key, value in data.items() if key != "LastUpdated"
            }
            if left == right:
                existing = item
                profile_id = item.get("id") or profile_id
                break
            if item.get("source_profile") == source_profile and source_profile:
                existing = item
                profile_id = item.get("id") or profile_id
                break
    incoming = _last_updated(data.get("LastUpdated"))
    if existing and int(existing.get("last_updated") or 0) > incoming:
        return existing, False
    record = existing or {
        "id": profile_id,
        "name": data.get("Name") or "Routing",
        "source": source,
        "source_profile": source_profile,
        "source_name": source_name,
        "auto": bool(auto),
        "url": url,
        "last_updated": 0,
        "updated_at": 0,
        "error": "",
        "data": data,
    }
    previous = record.get("data")
    record.update(
        {
            "name": data.get("Name") or "Routing",
            "source": source or record.get("source") or "",
            "source_profile": source_profile or record.get("source_profile") or "",
            "source_name": source_name or record.get("source_name") or "",
            "auto": bool(auto),
            "url": url or record.get("url") or "",
            "last_updated": incoming,
            "data": data,
            "error": "",
        }
    )
    if existing is None:
        if len(_stored_profiles(st)) >= MAX_STORED_PROFILES:
            raise RoutingError("too many routing profiles")
        _stored_profiles(st).append(record)
    changed = previous != data or existing is None
    if changed:
        import time

        record["updated_at"] = int(time.time())
    return record, changed


def import_value(st, value, source="manual", source_profile="", source_name="", allow_url=True, auto=None):
    decoded = decode_value(value, allow_url=allow_url)
    if decoded is None:
        raise RoutingError("routing profile is disabled")
    data = decoded.get("data")
    url = decoded.get("url") or ""
    if url:
        data = fetch_json(url)
    if data is None:
        raise RoutingError("routing profile is empty")
    normalized = normalize_profile(data)
    if auto is None:
        auto = bool(decoded.get("auto"))
    return _store_profile(
        st,
        normalized,
        source=source,
        source_profile=source_profile,
        source_name=source_name,
        url=url,
        auto=auto,
    )


def update(st, profile_id, raw):
    """Replace a local profile's data without changing its id.

    Imported subscription and URL profiles are refreshed from their source, so
    editing them locally would be overwritten on the next refresh.
    """
    profile = find(st, profile_id)
    if profile is None:
        raise RoutingError("unknown routing profile")
    if not editable(profile):
        raise RoutingError("routing profile is managed")
    if isinstance(raw, dict):
        data = raw
    else:
        decoded = decode_value(str(raw), allow_url=False)
        if decoded is None or not isinstance(decoded.get("data"), dict):
            raise RoutingError("routing profile must be a JSON object")
        data = decoded["data"]
    normalized = normalize_profile(data)
    changed = profile.get("data") != normalized
    profile["name"] = normalized["Name"]
    profile["data"] = normalized
    profile["last_updated"] = _last_updated(normalized.get("LastUpdated"))
    profile["error"] = ""
    if changed:
        import time

        profile["updated_at"] = int(time.time())
    return profile, changed


def import_candidates(st, headers, body, source_profile, source_name):
    """Import routing metadata delivered by a subscription response."""
    candidates = extract(headers, body)
    installed = []
    errors = []
    for candidate in candidates:
        try:
            profile, changed = import_value(
                st,
                candidate["value"],
                source="subscription",
                source_profile=source_profile,
                source_name=source_name,
                allow_url=True,
                auto=candidate.get("auto"),
            )
        except RoutingError as exc:
            errors.append(str(exc))
            continue
        installed.append((profile, changed))
    return {"installed": installed, "errors": errors}


def refresh(st, profile_id=None):
    profile = None
    if profile_id:
        profile = find(st, profile_id)
        if profile is None:
            raise RoutingError("unknown routing profile")
    if profile is None:
        selected_id = selected(st)
        if selected_id not in BUILTIN_IDS:
            profile = find(st, selected_id)
    if profile is None:
        imported = [item for item in _stored_profiles(st) if item.get("url")]
        profile = imported[0] if imported else None
    if profile is None:
        raise RoutingError("routing profile has no update url")
    url = profile.get("url") or ""
    if not url:
        raise RoutingError("routing profile has no update url")
    data = normalize_profile(fetch_json(url))
    record, changed = _store_profile(
        st,
        data,
        source=profile.get("source") or "url",
        source_profile=profile.get("source_profile") or "",
        source_name=profile.get("source_name") or "",
        url=url,
        auto=True,
    )
    return record, changed


def remove(st, profile_id):
    profile = find(st, profile_id)
    if profile is None:
        return False
    was_selected = selected(st) == profile_id
    _stored_profiles(st).remove(profile)
    if was_selected:
        settings = st.get("settings")
        if not isinstance(settings, dict):
            settings = {}
            st["settings"] = settings
        settings["routing"] = BUILTIN_DEFAULT
    current = st.get("settings") if isinstance(st.get("settings"), dict) else {}
    pending = current.get("routing_suggestion")
    if isinstance(pending, dict) and pending.get("id") == profile_id:
        current["routing_suggestion"] = {}
    return True


def for_source(st, source_profile):
    wanted = str(source_profile or "")
    if not wanted:
        return []
    return [
        profile
        for profile in _stored_profiles(st)
        if str(profile.get("source_profile") or "") == wanted
    ]


def remove_for_profile(st, source_profile):
    removed = []
    keep = []
    for profile in _stored_profiles(st):
        if profile.get("source_profile") and profile.get("source_profile") == source_profile:
            removed.append(profile)
        else:
            keep.append(profile)
    if not removed:
        return []
    selected_id = selected(st)
    st["routing_profiles"] = keep
    if any(profile.get("id") == selected_id for profile in removed):
        settings = st.get("settings")
        if not isinstance(settings, dict):
            settings = {}
            st["settings"] = settings
        settings["routing"] = BUILTIN_DEFAULT
    settings = st.get("settings") if isinstance(st.get("settings"), dict) else {}
    pending = settings.get("routing_suggestion")
    if isinstance(pending, dict) and any(profile.get("id") == pending.get("id") for profile in removed):
        settings["routing_suggestion"] = {}
    return removed


def describe(profile_id, st=None):
    if profile_id in BUILTIN_IDS:
        return builtin_plan(profile_id)["name"]
    if st is not None:
        profile = find(st, profile_id)
        if profile:
            return profile.get("name") or "Routing"
    return "Routing"
