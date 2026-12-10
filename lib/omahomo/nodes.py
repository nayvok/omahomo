"""Parse standalone VLESS links and render mihomo ``proxies`` YAML.

The module is intentionally stdlib-only: mihomo accepts ordinary YAML, so
every string scalar is quoted with :func:`json.dumps` and nested option
mappings are emitted by hand.
"""

import json
import re
import urllib.parse

__all__ = ["NodeError", "parse_link", "unique_name", "proxy_lines", "proxies_block"]

MAX_NAME = 64
MAX_LINK = 16 * 1024
MAX_PATH = 2048
MAX_HOST = 253
MAX_ALPN = 8

_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_BAD_PERCENT_RE = re.compile(r"%(?![0-9A-Fa-f]{2})")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_SPACE_RE = re.compile(r"\s+")

_NETWORKS = ("tcp", "ws", "grpc", "h2")
_SECURITY = ("none", "tls", "reality")

_SCALAR_ORDER = (
    "type",
    "server",
    "port",
    "uuid",
    "udp",
    "tls",
    "servername",
    "skip-cert-verify",
    "client-fingerprint",
    "flow",
)


class NodeError(ValueError):
    """A VLESS link or a node set that cannot be represented in mihomo."""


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


def _first(params, key, default=""):
    values = params.get(key)
    if not values:
        return default
    return values[0]


def _truthy(value):
    return str(value).strip().lower() in ("1", "true")


def _bounded(value, label, limit):
    text = str(value or "")
    if len(text) > limit:
        raise NodeError("%s is too long" % label)
    return text


def _clean_name(fragment, fallback):
    if fragment:
        text = _unquote(fragment)
        text = _CONTROL_RE.sub("", text)
        text = _SPACE_RE.sub(" ", text).strip()
        if text:
            text = text[:MAX_NAME].strip()
            if text:
                return text
    return fallback


def parse_link(link: str) -> dict:
    """Parse a ``vless://`` share link into a mihomo proxy description.

    Returns ``{"name": str, "link": str, "proxy": dict}``.  The proxy dict is
    flat (plus mihomo's nested option dicts).  Errors never contain the UUID
    or the original link.
    """
    raw = str(link or "").strip()
    if len(raw) > MAX_LINK:
        raise NodeError("vless link is too long")
    try:
        parts = urllib.parse.urlsplit(raw)
    except ValueError:
        raise NodeError("malformed vless link") from None
    if parts.scheme != "vless":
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

    proxy["network"] = network

    if network == "ws":
        ws_opts = {"path": path or "/"}
        if host_header:
            ws_opts["headers"] = {"Host": host_header}
        proxy["ws-opts"] = ws_opts
    elif network == "grpc":
        proxy["grpc-opts"] = {"grpc-service-name": service_name}
    elif network == "h2":
        h2_opts = {"host": [host_header], "path": path or "/"}
        proxy["h2-opts"] = h2_opts

    if alpn:
        proxy["alpn"] = alpn

    return {"name": name, "link": raw, "proxy": proxy}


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
