"""Parse standalone proxy share links and render mihomo ``proxies`` YAML.

The module is intentionally stdlib-only: mihomo accepts ordinary YAML, so
every string scalar is quoted with :func:`json.dumps` and nested option
mappings are emitted by hand.

Supported share links: VLESS, VMess, Trojan, Shadowsocks (SIP002 and the
legacy form without an ``@``), Hysteria2 and TUIC v5.  A subscription may be a
Clash/Mihomo YAML document or a plain/base64 link list; :func:`parse_links`
handles the latter and converts it to the same mihomo YAML source.
"""

import base64
import binascii
import json
import re
import urllib.parse


MAX_NAME = 64
MAX_LINK = 16 * 1024
MAX_PATH = 2048
MAX_HOST = 253
MAX_ALPN = 8
MAX_JSON = 64 * 1024
MAX_B64 = 64 * 1024

SCHEMES = ("vless", "vmess", "trojan", "ss", "hysteria2", "hy2", "tuic")

_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_BAD_PERCENT_RE = re.compile(r"%(?![0-9A-Fa-f]{2})")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_SPACE_RE = re.compile(r"\s+")
_CIPHER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")

_NETWORKS = ("tcp", "ws", "grpc", "h2", "xhttp")
_SECURITY = ("none", "tls", "reality")
_VMESS_NETWORKS = ("tcp", "ws", "grpc", "h2")
_VMESS_CIPHERS = ("auto", "aes-128-gcm", "chacha20-poly1305", "none")
_TUIC_CONGESTION = ("cubic", "new_reno", "bbr")
_TUIC_RELAY = ("native", "quic")
_HY2_OBFS = ("salamander", "gecko")
_XHTTP_MODES = ("stream-one", "stream-up", "packet-up")

_SCALAR_ORDER = (
    "type",
    "server",
    "port",
    "uuid",
    "password",
    "cipher",
    "alterId",
    "udp",
    "tls",
    "servername",
    "sni",
    "skip-cert-verify",
    "client-fingerprint",
    "flow",
    "obfs",
    "obfs-password",
    "udp-relay-mode",
    "congestion-controller",
    "disable-sni",
    "reduce-rtt",
    "up",
    "down",
)


class NodeError(ValueError):
    """A share link or a node set that cannot be represented in mihomo."""


def _quote(value):
    return json.dumps(str(value), ensure_ascii=False)


def _scalar(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value)
    return _quote(value)


def _empty(value):
    if value is None:
        return True
    if isinstance(value, (str, bytes, list, tuple, dict, set)):
        return not value
    return False


def _unquote(raw):
    """Percent-decode a URL component, rejecting broken escapes and bytes."""
    if _BAD_PERCENT_RE.search(raw):
        raise NodeError("malformed percent-encoding")
    try:
        return urllib.parse.unquote(raw, errors="strict")
    except UnicodeDecodeError:
        raise NodeError("malformed percent-encoding") from None


def _b64decode(raw, label, limit=MAX_B64):
    text = "".join(str(raw or "").split())
    if not text:
        raise NodeError("empty %s" % label)
    if len(text) > limit:
        raise NodeError("%s is too large" % label)
    text = text.replace("-", "+").replace("_", "/")
    text += "=" * (-len(text) % 4)
    try:
        data = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        raise NodeError("invalid %s" % label) from None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise NodeError("invalid %s" % label) from None


def _b64json(raw, label):
    text = _b64decode(raw, label, MAX_JSON)
    try:
        data = json.loads(text)
    except ValueError:
        raise NodeError("invalid %s" % label) from None
    if not isinstance(data, dict):
        raise NodeError("invalid %s" % label)
    return data


def _first(params, key, default=""):
    values = params.get(key)
    if not values:
        return default
    return values[0]


def _any(params, keys, default=""):
    for key in keys:
        value = _first(params, key)
        if value != "":
            return value
    return default


def _truthy(value):
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def _bounded(value, label, limit):
    text = str(value or "")
    if len(text) > limit:
        raise NodeError("%s is too long" % label)
    return text


def _clean_text_name(value, fallback):
    text = _CONTROL_RE.sub("", str(value or ""))
    text = _SPACE_RE.sub(" ", text).strip()
    if text:
        text = text[:MAX_NAME].strip()
        if text:
            return text
    return fallback


def _clean_name(fragment, fallback):
    if fragment:
        return _clean_text_name(_unquote(fragment), fallback)
    return fallback


def _default_name(host, port):
    return "%s:%s" % (host, port)


def _link_parts(raw, scheme):
    """Split ``scheme://rest?query#fragment`` without URL-parser surprises."""
    body = str(raw)
    prefix = scheme + "://"
    if not body.lower().startswith(prefix):
        raise NodeError("not a %s link" % scheme)
    rest = body[len(prefix) :]
    fragment = ""
    if "#" in rest:
        rest, fragment = rest.split("#", 1)
    query = ""
    if "?" in rest:
        rest, query = rest.split("?", 1)
    return rest, query, fragment


def _params(query):
    if not query:
        return {}
    _unquote(query)
    try:
        return urllib.parse.parse_qs(query, keep_blank_values=True)
    except ValueError:
        raise NodeError("malformed link parameters") from None


def _split_userinfo(authority):
    if "@" not in authority:
        return "", authority
    return authority.rsplit("@", 1)


def _host_port(value):
    raw = str(value or "").strip()
    if raw.startswith("["):
        end = raw.find("]")
        if end < 0:
            raise NodeError("invalid server host")
        host = raw[1:end]
        rest = raw[end + 1 :]
        if not rest.startswith(":"):
            raise NodeError("missing server port")
        port_text = rest[1:]
    else:
        if raw.count(":") != 1:
            raise NodeError("invalid server address")
        host, port_text = raw.rsplit(":", 1)
    host = host.strip()
    if not host:
        raise NodeError("missing server host")
    if "/" in host or any(char.isspace() for char in host):
        raise NodeError("invalid server host")
    _bounded(host, "server host", MAX_HOST)
    try:
        port = int(port_text)
    except (TypeError, ValueError):
        raise NodeError("invalid server port") from None
    if not 1 <= port <= 65535:
        raise NodeError("invalid server port")
    return host, port


def _int(value, label, low=None, high=None, default=None):
    if value is None or value == "":
        return default
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        raise NodeError("invalid %s" % label) from None
    if low is not None and number < low:
        raise NodeError("invalid %s" % label)
    if high is not None and number > high:
        raise NodeError("invalid %s" % label)
    return number


def _uuid(value, label="uuid"):
    text = str(value or "").strip()
    if not _UUID_RE.fullmatch(text):
        raise NodeError("invalid %s" % label)
    return text


def _alpn(params):
    raw = _first(params, "alpn")
    if not raw:
        return []
    items = []
    for item in str(raw).split(","):
        item = item.strip()
        if item:
            items.append(_bounded(item, "alpn value", 32))
    if len(items) > MAX_ALPN:
        raise NodeError("too many alpn values")
    return items


def _network(params, allowed=_NETWORKS):
    raw = _any(params, ("type", "network")).strip().lower() or "tcp"
    if raw not in allowed:
        raise NodeError("unsupported transport")
    return raw


def _xhttp_scalar(value, label, limit=64):
    text = str(value).strip()
    if not text or len(text) > limit or any(char in text for char in "\r\n"):
        raise NodeError("invalid xhttp %s" % label)
    return text


def _xhttp_opts(params, host_header, path):
    """Map Xray's xhttp link parameters onto mihomo's ``xhttp-opts``."""
    mode = _first(params, "mode").strip().lower()
    if mode and mode not in _XHTTP_MODES:
        raise NodeError("unsupported xhttp mode")

    opts = {"path": path or "/"}
    if host_header:
        opts["host"] = host_header
    if mode:
        opts["mode"] = mode

    raw_extra = _first(params, "extra").strip()
    if not raw_extra:
        return opts
    if len(raw_extra) > MAX_JSON:
        raise NodeError("xhttp extra is too large")
    try:
        extra = json.loads(raw_extra)
    except ValueError:
        raise NodeError("invalid xhttp extra") from None
    if not isinstance(extra, dict):
        raise NodeError("invalid xhttp extra")

    headers = extra.get("headers")
    if isinstance(headers, dict):
        clean = {}
        for key, value in list(headers.items())[:8]:
            name = str(key).strip()
            text = str(value).strip()
            if not re.fullmatch(r"[A-Za-z0-9-]{1,64}", name):
                continue
            if len(text) > 512 or any(char in text for char in "\r\n"):
                continue
            clean[name] = text
        if clean:
            opts["headers"] = clean

    if _truthy(extra.get("noGRPCHeader")):
        opts["no-grpc-header"] = True

    padding = _first(params, "xPaddingBytes").strip() or str(extra.get("xPaddingBytes") or "").strip()
    if padding:
        if not re.fullmatch(r"\d{1,7}(?:-\d{1,7})?", padding):
            raise NodeError("invalid xhttp padding")
        opts["x-padding-bytes"] = padding

    for source, target, limit in (
        ("scMaxEachPostBytes", "sc-max-each-post-bytes", 100_000_000),
        ("scMinPostsIntervalMs", "sc-min-posts-interval-ms", 3_600_000),
    ):
        number = _int(extra.get(source), "xhttp %s" % source, 0, limit)
        if number is not None:
            opts[target] = number

    xmux = extra.get("xmux")
    if isinstance(xmux, dict):
        reuse = {}
        for source, target in (
            ("maxConcurrency", "max-concurrency"),
            ("maxConnections", "max-connections"),
            ("cMaxReuseTimes", "c-max-reuse-times"),
            ("hMaxRequestTimes", "h-max-request-times"),
            ("hMaxReusableSecs", "h-max-reusable-secs"),
            ("hKeepAlivePeriod", "h-keep-alive-period"),
        ):
            value = xmux.get(source)
            if value is None or value == "":
                continue
            if isinstance(value, bool):
                continue
            if isinstance(value, int):
                if 0 <= value <= 1_000_000:
                    reuse[target] = value
                continue
            text = _xhttp_scalar(value, source, 32)
            if not re.fullmatch(r"\d{1,7}(?:-\d{1,7})?", text):
                raise NodeError("invalid xhttp %s" % source)
            reuse[target] = text
        if reuse:
            opts["reuse-settings"] = reuse
    return opts


def _transport(proxy, network, host_header, path, service_name, xhttp_opts=None):
    proxy["network"] = network
    if network == "ws":
        ws_opts = {"path": path or "/"}
        if host_header:
            ws_opts["headers"] = {"Host": host_header}
        proxy["ws-opts"] = ws_opts
    elif network == "grpc":
        proxy["grpc-opts"] = {"grpc-service-name": service_name or path or ""}
    elif network == "h2":
        opts = {"path": path or "/"}
        if host_header:
            opts["host"] = [host_header]
        proxy["h2-opts"] = opts
    elif network == "xhttp":
        proxy["xhttp-opts"] = xhttp_opts or {"path": path or "/"}


def parse_link(link: str) -> dict:
    """Parse one share link into a mihomo proxy description.

    Returns ``{"name": str, "link": str, "proxy": dict}``.  The proxy dict is
    flat (plus mihomo's nested option dicts).  Errors never contain the UUID,
    password or the original link.
    """
    raw = str(link or "").strip()
    if not raw:
        raise NodeError("empty link")
    scheme = raw.split("://", 1)[0].strip().lower() if "://" in raw else ""
    if scheme == "vless":
        return _parse_vless(raw)
    if scheme == "vmess":
        return _parse_vmess(raw)
    if scheme == "trojan":
        return _parse_trojan(raw)
    if scheme == "ss":
        return _parse_ss(raw)
    if scheme in ("hysteria2", "hy2"):
        return _parse_hysteria2(raw)
    if scheme == "tuic":
        return _parse_tuic(raw)
    raise NodeError("unsupported link type")


# --------------------------------------------------------------------- VLESS


def _parse_vless(raw):
    if len(raw) > MAX_LINK:
        raise NodeError("vless link is too long")
    try:
        parts = urllib.parse.urlsplit(raw)
    except ValueError:
        raise NodeError("malformed vless link") from None
    if parts.scheme.lower() != "vless":
        raise NodeError("not a vless link")

    uuid = parts.username or ""
    if not uuid:
        raise NodeError("missing vless uuid")
    if not _UUID_RE.fullmatch(uuid):
        raise NodeError("invalid vless uuid")

    try:
        host = parts.hostname or ""
        port = parts.port
    except ValueError:
        raise NodeError("invalid server port") from None
    if not host:
        raise NodeError("missing server host")
    _bounded(host, "server host", MAX_HOST)
    if port is None:
        raise NodeError("missing server port")
    if not 1 <= port <= 65535:
        raise NodeError("invalid server port")

    # Validate every percent escape in the query before parse_qs decodes it.
    _unquote(parts.query)
    params = urllib.parse.parse_qs(parts.query, keep_blank_values=True)

    network = _first(params, "type").strip().lower() or "tcp"
    if network not in _NETWORKS:
        raise NodeError("unsupported vless transport")

    header_type = _first(params, "headerType").strip().lower()
    if header_type not in ("", "none"):
        raise NodeError("unsupported vless header type")

    security = _first(params, "security").strip().lower() or "none"
    if security not in _SECURITY:
        raise NodeError("unsupported vless security")

    if "encryption" in params:
        if _first(params, "encryption").strip().lower() != "none":
            raise NodeError("unsupported vless encryption")

    public_key = _first(params, "pbk").strip()
    if security == "reality" and not public_key:
        raise NodeError("reality requires a public key")

    sni = _bounded(_first(params, "sni").strip(), "server name", MAX_HOST)
    servername = _bounded(_first(params, "servername").strip(), "server name", MAX_HOST)
    host_header = _bounded(_first(params, "host").strip(), "host header", MAX_HOST)
    fingerprint = _bounded(_first(params, "fp").strip(), "fingerprint", 64)
    flow = _bounded(_first(params, "flow").strip(), "flow", 32)
    short_id = _bounded(_first(params, "sid").strip(), "short id", 64)
    path = _bounded(_first(params, "path").strip(), "path", MAX_PATH)
    service_name = _bounded(_first(params, "serviceName").strip(), "service name", 256)
    public_key = _bounded(public_key, "public key", 128)

    alpn = []
    for item in _first(params, "alpn").split(","):
        item = item.strip()
        if item:
            alpn.append(_bounded(item, "alpn value", 32))
    if len(alpn) > MAX_ALPN:
        raise NodeError("too many alpn values")

    fallback_name = "%s:%d" % (host, port)
    name = _clean_name(parts.fragment, fallback_name)

    proxy = {
        "name": name,
        "type": "vless",
        "server": host,
        "port": port,
        "uuid": uuid,
        "udp": True,
    }

    if security in ("tls", "reality"):
        proxy["tls"] = True
        server_name = sni or servername or host_header
        if server_name:
            proxy["servername"] = server_name
        if fingerprint:
            proxy["client-fingerprint"] = fingerprint
        if _truthy(_first(params, "allowInsecure")) or _truthy(_first(params, "insecure")):
            proxy["skip-cert-verify"] = True
        if security == "reality":
            reality = {"public-key": public_key}
            if short_id:
                reality["short-id"] = short_id
            proxy["reality-opts"] = reality

    if flow and network == "tcp":
        proxy["flow"] = flow

    xhttp_opts = _xhttp_opts(params, host_header, path) if network == "xhttp" else None
    _transport(proxy, network, host_header, path, service_name, xhttp_opts)
    if network == "xhttp" and not alpn:
        alpn = ["h2"]
    if alpn:
        proxy["alpn"] = alpn

    return {"name": name, "link": raw, "proxy": proxy}


# --------------------------------------------------------------------- VMess


def _parse_vmess(raw):
    if len(raw) > MAX_LINK:
        raise NodeError("vmess link is too long")
    rest, _query, _fragment = _link_parts(raw, "vmess")
    data = _b64json(rest, "vmess payload")

    host = _bounded(str(data.get("add") or "").strip(), "server host", MAX_HOST)
    if not host or "/" in host or any(char.isspace() for char in host):
        raise NodeError("missing server host")
    port = _int(data.get("port"), "server port", 1, 65535)
    if port is None:
        raise NodeError("missing server port")
    uuid = _uuid(data.get("id"), "vmess uuid")

    aid = _int(data.get("aid"), "alter id", 0, 65535, 0)
    cipher = str(data.get("scy") or "auto").strip().lower() or "auto"
    if cipher not in _VMESS_CIPHERS:
        raise NodeError("unsupported vmess cipher")

    network = str(data.get("net") or "tcp").strip().lower() or "tcp"
    if network not in _VMESS_NETWORKS:
        raise NodeError("unsupported transport")
    header_type = str(data.get("type") or "").strip().lower()
    if header_type not in ("", "none"):
        raise NodeError("unsupported transport header")

    tls_value = str(data.get("tls") or "").strip().lower()
    if tls_value not in ("", "tls", "none"):
        raise NodeError("unsupported transport security")
    use_tls = tls_value == "tls"

    host_header = _bounded(str(data.get("host") or "").strip(), "host header", MAX_HOST)
    path = _bounded(str(data.get("path") or "").strip(), "path", MAX_PATH)
    sni = _bounded(str(data.get("sni") or "").strip(), "server name", MAX_HOST)
    fingerprint = _bounded(str(data.get("fp") or "").strip(), "fingerprint", 64)

    alpn = []
    raw_alpn = data.get("alpn")
    if isinstance(raw_alpn, (list, tuple)):
        raw_alpn = ",".join(str(item) for item in raw_alpn)
    for item in str(raw_alpn or "").split(","):
        item = item.strip()
        if item:
            alpn.append(_bounded(item, "alpn value", 32))
    if len(alpn) > MAX_ALPN:
        raise NodeError("too many alpn values")

    name = _clean_text_name(data.get("ps"), _default_name(host, port))
    proxy = {
        "name": name,
        "type": "vmess",
        "server": host,
        "port": port,
        "uuid": uuid,
        "alterId": aid,
        "cipher": cipher,
        "udp": True,
    }
    if use_tls:
        proxy["tls"] = True
        if sni or host_header:
            proxy["servername"] = sni or host_header
        if fingerprint:
            proxy["client-fingerprint"] = fingerprint
        if _truthy(data.get("allowInsecure")) or _truthy(data.get("skip-cert-verify")):
            proxy["skip-cert-verify"] = True

    if network == "grpc":
        service_name = path or host_header
        _transport(proxy, network, host_header, path, service_name)
    else:
        _transport(proxy, network, host_header, path, "")
    if alpn:
        proxy["alpn"] = alpn

    return {"name": name, "link": raw, "proxy": proxy}


# -------------------------------------------------------------------- Trojan


def _parse_trojan(raw):
    if len(raw) > MAX_LINK:
        raise NodeError("trojan link is too long")
    rest, query, fragment = _link_parts(raw, "trojan")
    userinfo, hostport = _split_userinfo(rest)
    if not userinfo:
        raise NodeError("missing trojan password")
    password = _unquote(userinfo)
    _bounded(password, "trojan password", 1024)
    hostport = hostport.split("/", 1)[0]
    host, port = _host_port(hostport)
    params = _params(query)

    security = _first(params, "security").strip().lower()
    if security not in ("", "tls"):
        raise NodeError("unsupported trojan security")
    header_type = _first(params, "headerType").strip().lower()
    if header_type not in ("", "none"):
        raise NodeError("unsupported trojan header type")
    network = _network(params)
    sni = _bounded(
        _any(params, ("sni", "peer", "servername")).strip(),
        "server name",
        MAX_HOST,
    )
    host_header = _bounded(_first(params, "host").strip(), "host header", MAX_HOST)
    path = _bounded(_first(params, "path").strip(), "path", MAX_PATH)
    service_name = _bounded(_first(params, "serviceName").strip(), "service name", 256)
    fingerprint = _bounded(_first(params, "fp").strip(), "fingerprint", 64)
    flow = _bounded(_first(params, "flow").strip(), "flow", 32)
    if flow and flow not in ("xtls-rprx-direct", "xtls-rprx-origin"):
        raise NodeError("unsupported trojan flow")

    name = _clean_name(fragment, _default_name(host, port))
    proxy = {
        "name": name,
        "type": "trojan",
        "server": host,
        "port": port,
        "password": password,
        "udp": True,
    }
    if sni:
        proxy["sni"] = sni
    if fingerprint:
        proxy["client-fingerprint"] = fingerprint
    if _truthy(_any(params, ("allowInsecure", "insecure", "skip-cert-verify"))):
        proxy["skip-cert-verify"] = True
    if flow:
        proxy["flow"] = flow

    xhttp_opts = _xhttp_opts(params, host_header, path) if network == "xhttp" else None
    _transport(proxy, network, host_header, path, service_name, xhttp_opts)
    alpn = _alpn(params)
    if network == "xhttp" and not alpn:
        alpn = ["h2"]
    if alpn:
        proxy["alpn"] = alpn
    return {"name": name, "link": raw, "proxy": proxy}


# -------------------------------------------------------------- Shadowsocks


def _parse_ss(raw):
    if len(raw) > MAX_LINK:
        raise NodeError("ss link is too long")
    rest, query, fragment = _link_parts(raw, "ss")
    params = _params(query)
    plugin = _first(params, "plugin").strip()
    if plugin:
        raise NodeError("ss plugins are not supported")

    if "@" in rest:
        userinfo, hostport = rest.rsplit("@", 1)
        hostport = hostport.split("/", 1)[0]
    else:
        try:
            decoded = _b64decode(rest, "ss payload")
        except NodeError:
            if not rest.endswith("/"):
                raise
            decoded = _b64decode(rest[:-1], "ss payload")
        if "@" not in decoded:
            raise NodeError("invalid ss link")
        userinfo, hostport = decoded.rsplit("@", 1)
        hostport = hostport.split("/", 1)[0]

    method, password = _ss_credentials(userinfo)
    host, port = _host_port(hostport)
    name = _clean_name(fragment, _default_name(host, port))
    proxy = {
        "name": name,
        "type": "ss",
        "server": host,
        "port": port,
        "cipher": method,
        "password": password,
        "udp": True,
    }
    return {"name": name, "link": raw, "proxy": proxy}


def _ss_credentials(userinfo):
    text = _unquote(userinfo)
    if ":" not in text:
        text = _b64decode(userinfo, "ss credentials", 4096)
    if ":" not in text:
        raise NodeError("invalid ss credentials")
    method, password = text.split(":", 1)
    method = method.strip()
    if not _CIPHER_RE.fullmatch(method):
        raise NodeError("invalid ss cipher")
    if len(password.encode("utf-8", errors="replace")) > 4096:
        raise NodeError("ss password is too long")
    return method, password


# ----------------------------------------------------------------- Hysteria2


def _parse_hysteria2(raw):
    if len(raw) > MAX_LINK:
        raise NodeError("hysteria2 link is too long")
    scheme = "hy2" if raw.lower().startswith("hy2://") else "hysteria2"
    rest, query, fragment = _link_parts(raw, scheme)
    userinfo, hostport = _split_userinfo(rest)
    if not userinfo:
        raise NodeError("missing hysteria2 password")
    password = _unquote(userinfo)
    _bounded(password, "hysteria2 password", 1024)
    hostport = hostport.split("/", 1)[0]
    host, port = _host_port(hostport)
    params = _params(query)

    sni = _bounded(_first(params, "sni").strip(), "server name", MAX_HOST)
    obfs = _first(params, "obfs").strip().lower()
    if obfs and obfs not in _HY2_OBFS:
        raise NodeError("unsupported hysteria2 obfs")
    obfs_password = _first(params, "obfs-password").strip()
    if obfs and not obfs_password:
        raise NodeError("hysteria2 obfs needs a password")
    up = _bounded(_first(params, "up").strip(), "upload speed", 32)
    down = _bounded(_first(params, "down").strip(), "download speed", 32)

    name = _clean_name(fragment, _default_name(host, port))
    proxy = {
        "name": name,
        "type": "hysteria2",
        "server": host,
        "port": port,
        "password": password,
    }
    if sni:
        proxy["sni"] = sni
    if _truthy(_any(params, ("insecure", "allowInsecure", "skip-cert-verify"))):
        proxy["skip-cert-verify"] = True
    if obfs:
        proxy["obfs"] = obfs
        proxy["obfs-password"] = obfs_password
    if up:
        proxy["up"] = up
    if down:
        proxy["down"] = down
    alpn = _alpn(params)
    if alpn:
        proxy["alpn"] = alpn
    return {"name": name, "link": raw, "proxy": proxy}


# ----------------------------------------------------------------------- TUIC


def _parse_tuic(raw):
    if len(raw) > MAX_LINK:
        raise NodeError("tuic link is too long")
    rest, query, fragment = _link_parts(raw, "tuic")
    userinfo, hostport = _split_userinfo(rest)
    if ":" not in userinfo:
        raise NodeError("invalid tuic credentials")
    raw_uuid, raw_password = userinfo.split(":", 1)
    uuid = _uuid(_unquote(raw_uuid), "tuic uuid")
    password = _unquote(raw_password)
    _bounded(password, "tuic password", 1024)
    hostport = hostport.split("/", 1)[0]
    host, port = _host_port(hostport)
    params = _params(query)

    sni = _bounded(_first(params, "sni").strip(), "server name", MAX_HOST)
    alpn = _alpn(params) or ["h3"]
    congestion = _any(params, ("congestion_control", "congestion-controller")).strip().lower()
    if congestion and congestion not in _TUIC_CONGESTION:
        raise NodeError("unsupported tuic congestion controller")
    relay = _any(params, ("udp_relay_mode", "udp-relay-mode")).strip().lower()
    if relay and relay not in _TUIC_RELAY:
        raise NodeError("unsupported tuic relay mode")

    name = _clean_name(fragment, _default_name(host, port))
    proxy = {
        "name": name,
        "type": "tuic",
        "server": host,
        "port": port,
        "uuid": uuid,
        "password": password,
        "alpn": alpn,
    }
    if sni:
        proxy["sni"] = sni
    if _truthy(_any(params, ("allow_insecure", "insecure", "allowInsecure", "skip-cert-verify"))):
        proxy["skip-cert-verify"] = True
    if _truthy(_any(params, ("disable_sni", "disable-sni"))):
        proxy["disable-sni"] = True
    if _truthy(_any(params, ("reduce_rtt", "reduce-rtt"))):
        proxy["reduce-rtt"] = True
    if congestion:
        proxy["congestion-controller"] = congestion
    if relay:
        proxy["udp-relay-mode"] = relay
    return {"name": name, "link": raw, "proxy": proxy}


# ------------------------------------------------------------------ rendering


def _link_body(text):
    body = str(text or "").strip()
    if "://" in body or len(body) < 80:
        return body
    if not re.fullmatch(r"[A-Za-z0-9+/=_\-\s]+", body):
        return body
    compact = "".join(body.split()).replace("-", "+").replace("_", "/")
    compact += "=" * (-len(compact) % 4)
    try:
        decoded = base64.b64decode(compact, validate=False).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return body
    return decoded if "://" in decoded else body


def parse_links(text, limit=1000):
    """Parse a plain or base64 ``one link per line`` subscription.

    Returns ``(nodes, errors)``.  Names are made unique, so the result can be
    rendered with :func:`proxies_block` directly.
    """
    body = _link_body(text)
    result = []
    errors = []
    names = set()
    for raw in body.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if len(result) >= limit:
            errors.append("too many links")
            break
        try:
            parsed = parse_link(line)
        except NodeError as exc:
            errors.append(str(exc))
            continue
        name = unique_name(parsed["name"], names)
        proxy = dict(parsed["proxy"])
        proxy["name"] = name
        names.add(name)
        result.append({"name": name, "link": line, "proxy": proxy})
    return result, errors


def unique_name(name: str, taken) -> str:
    """Return ``name`` unless it is already taken, then append " 2", " 3"..."""
    names = set(taken or ())
    base = str(name or "")[:MAX_NAME].rstrip() or "server"
    if base not in names:
        return base
    index = 2
    while True:
        suffix = " %d" % index
        candidate = base[: MAX_NAME - len(suffix)].rstrip() + suffix
        if candidate not in names:
            return candidate
        index += 1


def proxy_lines(proxy: dict) -> list[str]:
    """Render one mihomo proxy entry as YAML lines (the first starts "  - ")."""
    if not isinstance(proxy, dict):
        raise NodeError("proxy must be a mapping")
    name = proxy.get("name")
    if not isinstance(name, str) or not name.strip():
        raise NodeError("proxy has no name")

    lines = ["  - name: %s" % _quote(name)]
    for key in _SCALAR_ORDER:
        value = proxy.get(key)
        if _empty(value):
            continue
        lines.append("    %s: %s" % (key, _scalar(value)))

    reality = proxy.get("reality-opts")
    if isinstance(reality, dict):
        nested = []
        for key in ("public-key", "short-id"):
            value = reality.get(key)
            if not _empty(value):
                nested.append("      %s: %s" % (key, _quote(value)))
        if nested:
            lines.append("    reality-opts:")
            lines.extend(nested)

    network = proxy.get("network")
    if not _empty(network):
        lines.append("    network: %s" % _quote(network))

    ws_opts = proxy.get("ws-opts")
    if isinstance(ws_opts, dict):
        nested = []
        path = ws_opts.get("path")
        if not _empty(path):
            nested.append("      path: %s" % _quote(path))
        headers = ws_opts.get("headers")
        if isinstance(headers, dict):
            host = headers.get("Host")
            if not _empty(host):
                nested.append("      headers:")
                nested.append("        Host: %s" % _quote(host))
        if nested:
            lines.append("    ws-opts:")
            lines.extend(nested)

    grpc_opts = proxy.get("grpc-opts")
    if isinstance(grpc_opts, dict):
        service = grpc_opts.get("grpc-service-name")
        if not _empty(service):
            lines.append("    grpc-opts:")
            lines.append("      grpc-service-name: %s" % _quote(service))

    h2_opts = proxy.get("h2-opts")
    if isinstance(h2_opts, dict):
        nested = []
        hosts = h2_opts.get("host")
        if isinstance(hosts, str):
            hosts = [hosts]
        if isinstance(hosts, (list, tuple)):
            items = [str(item) for item in hosts if not _empty(item)]
            if items:
                nested.append("      host: [%s]" % ", ".join(_quote(item) for item in items))
        path = h2_opts.get("path")
        if not _empty(path):
            nested.append("      path: %s" % _quote(path))
        if nested:
            lines.append("    h2-opts:")
            lines.extend(nested)

    xhttp_opts = proxy.get("xhttp-opts")
    if isinstance(xhttp_opts, dict):
        nested = []
        path = xhttp_opts.get("path")
        if not _empty(path):
            nested.append("      path: %s" % _quote(path))
        host = xhttp_opts.get("host")
        if not _empty(host):
            nested.append("      host: %s" % _quote(host))
        mode = xhttp_opts.get("mode")
        if not _empty(mode):
            nested.append("      mode: %s" % _quote(mode))
        if xhttp_opts.get("no-grpc-header") is True:
            nested.append("      no-grpc-header: true")
        padding = xhttp_opts.get("x-padding-bytes")
        if not _empty(padding):
            nested.append("      x-padding-bytes: %s" % _quote(padding))
        for key in ("sc-max-each-post-bytes", "sc-min-posts-interval-ms"):
            number = xhttp_opts.get(key)
            if isinstance(number, int) and not isinstance(number, bool):
                nested.append("      %s: %d" % (key, number))
        headers = xhttp_opts.get("headers")
        if isinstance(headers, dict) and headers:
            nested.append("      headers:")
            for name, value in headers.items():
                nested.append("        %s: %s" % (name, _quote(value)))
        reuse = xhttp_opts.get("reuse-settings")
        if isinstance(reuse, dict) and reuse:
            nested.append("      reuse-settings:")
            for key, value in reuse.items():
                nested.append("        %s: %s" % (key, _scalar(value)))
        if nested:
            lines.append("    xhttp-opts:")
            lines.extend(nested)

    alpn = proxy.get("alpn")
    if isinstance(alpn, str):
        alpn = [item.strip() for item in alpn.split(",") if item.strip()]
    if isinstance(alpn, (list, tuple)):
        items = [str(item) for item in alpn if not _empty(item)]
        if items:
            lines.append("    alpn: [%s]" % ", ".join(_quote(item) for item in items))

    return lines


def proxies_block(nodes) -> str:
    """Render a ``proxies:`` YAML block for parsed nodes.

    The node list must be non-empty and every proxy name must be unique.
    """
    try:
        items = list(nodes)
    except TypeError:
        raise NodeError("nodes must be a list") from None
    if not items:
        raise NodeError("no nodes to render")
    if len(items) > 1000:
        raise NodeError("too many nodes")

    lines = []
    seen = set()
    for node in items:
        if not isinstance(node, dict):
            raise NodeError("invalid node")
        proxy = node.get("proxy")
        if not isinstance(proxy, dict):
            raise NodeError("node has no proxy")
        name = proxy.get("name")
        if not isinstance(name, str) or not name.strip():
            raise NodeError("proxy has no name")
        if name in seen:
            raise NodeError("duplicate proxy name")
        seen.add(name)
        lines.extend(proxy_lines(proxy))

    return "proxies:\n" + "\n".join(lines) + "\n"
