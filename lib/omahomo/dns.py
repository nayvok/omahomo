"""DNS settings and rendering for the generated mihomo config.

The app owns the DNS side of the core the same way it owns the inbound.  A
subscription may carry a ``dns:`` block, but only a native profile can use it;
routing profiles never do.  ``settings.dns`` is the explicit override and the
fallback when the active profile has no DNS of its own.

This module deliberately has no imports from :mod:`config` or :mod:`state` so
both can use it without a cycle.  It also avoids a YAML dependency: the DNS
block is a small, flat mapping of scalars and string lists, and the generated
block only contains values that were validated here.
"""

import ipaddress
import json
import re
import urllib.parse

MODES = ("auto", "managed", "system")
# ``profile`` was a separate source in schema 8.  It never added a capability
# over ``auto``, so it is accepted as a legacy alias and stored as ``auto``.
LEGACY_MODES = {"profile": "auto"}

FIELDS = (
    "mode",
    "remote",
    "direct",
    "bootstrap",
    "proxy_server",
    "ipv6",
)

ALIASES = {
    "nameserver": "remote",
    "direct-nameserver": "direct",
    "default-nameserver": "bootstrap",
    "proxy-server-nameserver": "proxy_server",
}

DEFAULT = {
    # Omahomo DNS is the default so a fresh install always resolves through
    # Cloudflare instead of inheriting whatever a provider put in its profile.
    "mode": "managed",
    # Remote resolvers are rendered with ``#<main group>``; direct ones are
    # used for connections that leave the tunnel.
    "remote": ["https://1.1.1.1/dns-query"],
    "direct": ["system"],
    "bootstrap": ["1.1.1.1", "1.0.0.1"],
    "proxy_server": ["1.1.1.1", "1.0.0.1"],
    "ipv6": False,
}

# The previous release shipped Yandex/Google defaults.  States and profiles
# created before the Cloudflare change still contain them; replace the exact
# old default lists once so the new policy applies without a schema bump.
LEGACY_DEFAULT = {
    "remote": ["https://8.8.8.8/dns-query"],
    "direct": ["https://77.88.8.8/dns-query"],
    "bootstrap": ["77.88.8.8", "8.8.8.8"],
    "proxy_server": ["77.88.8.8", "1.1.1.1"],
}

MAX_SERVERS = 8
MAX_SERVER_LENGTH = 300

_SERVER_SCHEMES = {"http", "https", "tls", "quic", "udp", "tcp"}
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_DOMAIN_LABEL = re.compile(r"^[A-Za-z0-9_](?:[A-Za-z0-9_-]{0,61}[A-Za-z0-9_])?$")

LAN_POLICY = [
    "*",
    "+.lan",
    "+.local",
    "+.home.arpa",
    "+.internal",
    "+.home",
    "+.localdomain",
    "+.ts.net",
    "localhost",
]
# TUN excludes LAN destinations, so their names must still resolve through the
# system resolver. Unlike Bypass LAN, this keeps ordinary names on DNS via VPN.
LAN_SUFFIXES = tuple(domain for domain in LAN_POLICY if domain != "*")


def _bool(value, default=False):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return default


def _text(value, default="", limit=MAX_SERVER_LENGTH):
    if not isinstance(value, str):
        return default
    text = value.strip()
    if not text or len(text) > limit or _CONTROL.search(text):
        return default
    return text


def _mode(value):
    text = _text(value, "").lower()
    return LEGACY_MODES.get(text, text)


def split_servers(value):
    """Split a user field or a stored list into individual server strings."""
    if isinstance(value, str):
        items = re.split(r"[\s,]+", value.strip())
    elif isinstance(value, (list, tuple)):
        items = list(value)
    else:
        items = []
    result = []
    for item in items:
        if not isinstance(item, str):
            continue
        text = item.strip()
        if text:
            result.append(text)
    return result


def _unquote(value):
    value = str(value or "").strip()
    if not value:
        return ""
    if value.startswith('"'):
        escaped = False
        for index in range(1, len(value)):
            char = value[index]
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                try:
                    return json.loads(value[: index + 1])
                except ValueError:
                    return value[1:index]
        return value[1:]
    if value.startswith("'"):
        result = []
        index = 1
        while index < len(value):
            char = value[index]
            if char == "'":
                if index + 1 < len(value) and value[index + 1] == "'":
                    result.append("'")
                    index += 2
                    continue
                return "".join(result)
            result.append(char)
            index += 1
        return "".join(result)
    for index, char in enumerate(value):
        if char == "#" and (index == 0 or value[index - 1].isspace()):
            value = value[:index].rstrip()
            break
    return value


def _inline_list(value):
    text = str(value or "").strip()
    if not text.startswith("["):
        return None
    try:
        parsed = json.loads(text)
        if isinstance(parsed, list):
            return [str(item) for item in parsed]
    except ValueError:
        pass
    inner = text[1:-1] if text.endswith("]") else text[1:]
    return [_unquote(part) for part in inner.split(",") if part.strip()]


def _server_ok(server, field, detour=False):
    text = str(server or "").strip()
    if not text or len(text) > MAX_SERVER_LENGTH or _CONTROL.search(text):
        return False
    if "#" in text:
        if not detour:
            return False
        base, _, target = text.partition("#")
        if not base.strip() or not target.strip():
            return False
        text = base.strip()
    if text.lower() == "system":
        return field in ("direct", "proxy_server")
    if field == "bootstrap":
        try:
            ipaddress.ip_address(text.strip("[]"))
            return True
        except ValueError:
            return False
    try:
        ipaddress.ip_address(text.strip("[]"))
        return True
    except ValueError:
        pass
    try:
        parsed = urllib.parse.urlsplit(text)
    except ValueError:
        return False
    if parsed.scheme.lower() not in _SERVER_SCHEMES or not parsed.netloc:
        return False
    if parsed.username or parsed.password:
        return False
    if any(char.isspace() for char in text):
        return False
    try:
        _ = parsed.port
    except ValueError:
        return False
    if field == "remote" and parsed.scheme.lower() in ("udp", "tcp"):
        # Plain DNS over the tunnel is allowed: mihomo supports udp:// and
        # tcp:// targets as well.
        return True
    return True


def normalize(value, legacy_provider_dns=None):
    """Return a complete, safe DNS mapping.

    Invalid stored values fall back to defaults instead of breaking every
    command.  ``validate`` is the strict variant used when the user saves.
    """
    raw = value if isinstance(value, dict) else {}
    data = {
        "mode": DEFAULT["mode"],
        "remote": list(DEFAULT["remote"]),
        "direct": list(DEFAULT["direct"]),
        "bootstrap": list(DEFAULT["bootstrap"]),
        "proxy_server": list(DEFAULT["proxy_server"]),
        "ipv6": DEFAULT["ipv6"],
    }
    for old, new in ALIASES.items():
        if old in raw and new not in raw:
            raw = dict(raw)
            raw[new] = raw[old]

    mode = _mode(raw.get("mode"))
    if mode in MODES:
        data["mode"] = mode
    elif legacy_provider_dns is not None:
        data["mode"] = "auto" if _bool(legacy_provider_dns, True) else "managed"

    for field in ("remote", "direct", "bootstrap", "proxy_server"):
        items = split_servers(raw.get(field))
        clean = []
        for item in items:
            if not _server_ok(item, field, detour=(field == "remote")):
                continue
            if field == "remote":
                item = item.partition("#")[0].strip()
            clean.append(item[:MAX_SERVER_LENGTH])
        data[field] = clean[:MAX_SERVERS] or list(DEFAULT[field])
        if data[field] == LEGACY_DEFAULT.get(field):
            data[field] = list(DEFAULT[field])

    data["ipv6"] = _bool(raw.get("ipv6"), DEFAULT["ipv6"])
    return data


def needs_normalize(value):
    return not isinstance(value, dict) or normalize(value) != value


def _validate_list(value, field):
    if not isinstance(value, (str, list, tuple)):
        raise ValueError("dns servers must be a list")
    items = split_servers(value)
    if not items:
        raise ValueError("dns servers must not be empty")
    if len(items) > MAX_SERVERS:
        raise ValueError("dns has too many servers")
    for item in items:
        if not isinstance(item, str) or not _server_ok(item, field, detour=(field == "remote")):
            raise ValueError("dns server is invalid")
        if field == "remote" and "#" in item:
            # The detour is always the selected main group in generated mode.
            # Reject a stray detour instead of silently pointing at a group
            # that may not exist.
            raise ValueError("dns remote server must not contain a detour")


def validate(value):
    """Validate a candidate setting and return its normalized form."""
    if not isinstance(value, dict):
        raise ValueError("dns settings must be an object")
    unknown = set(value) - set(FIELDS)
    if unknown:
        raise ValueError("unknown dns setting")
    mode = _mode(value.get("mode"))
    if mode not in MODES:
        raise ValueError("unknown dns mode")
    for field in ("remote", "direct", "bootstrap", "proxy_server"):
        _validate_list(value.get(field), field)
    if not isinstance(value.get("ipv6"), bool):
        raise ValueError("dns flags must be boolean")
    return normalize(value)


def resolve_mode(mode, has_profile_dns):
    """Return ``(effective mode, warning code)`` for the active source."""
    value = _mode(mode)
    if value not in MODES:
        value = "auto"
    if value == "auto":
        return ("profile" if has_profile_dns else "managed", "")
    return (value, "")


def _yaml_string(value):
    return json.dumps(str(value), ensure_ascii=False)


def render_block(
    value,
    proxy_group="PROXY",
    lan_bypass=False,
    dns_enabled=True,
    lan_suffixes=False,
):
    """Render the ``dns:`` block for the generated mihomo config.

    The block deliberately omits ``enhanced-mode``: mihomo then answers with
    real addresses (``redir-host``) and uses the sniffer for domain rules.
    """
    data = normalize(value)
    if not dns_enabled:
        return "dns:\n  enable: false\n"

    group = str(proxy_group or "PROXY").strip() or "PROXY"
    lines = [
        "dns:\n",
        "  enable: true\n",
        "  ipv6: %s\n" % ("true" if data["ipv6"] else "false"),
        "  use-hosts: true\n",
    ]

    lines.append("  default-nameserver:\n")
    lines.extend("    - %s\n" % _yaml_string(server) for server in data["bootstrap"])
    lines.append("  proxy-server-nameserver:\n")
    lines.extend("    - %s\n" % _yaml_string(server) for server in data["proxy_server"])
    lines.append("  direct-nameserver:\n")
    lines.extend("    - %s\n" % _yaml_string(server) for server in data["direct"])
    lines.append("  nameserver:\n")
    for server in data["remote"]:
        lines.append("    - %s\n" % _yaml_string("%s#%s" % (server, group)))

    if lan_bypass or lan_suffixes:
        lines.append("  nameserver-policy:\n")
        for domain in (LAN_POLICY if lan_bypass else LAN_SUFFIXES):
            lines.append("    %s: system\n" % _yaml_string(domain))
    return "".join(lines)


def query_name(value):
    """Return an IDNA ASCII query name or raise ``ValueError``."""
    text = str(value or "").strip().rstrip(".")
    if not text or len(text) > 253:
        raise ValueError("dns query name is invalid")
    try:
        ascii_name = text.encode("idna").decode("ascii")
    except UnicodeError:
        raise ValueError("dns query name is invalid") from None
    for label in ascii_name.split("."):
        if not label or len(label) > 63 or not _DOMAIN_LABEL.match(label):
            raise ValueError("dns query name is invalid")
    return ascii_name


def query_type(value):
    text = str(value or "A").strip().upper()
    if text not in ("A", "AAAA"):
        raise ValueError("dns query type is invalid")
    return text


def _block_values(block):
    """Read the keys a profile's ``dns:`` block declares.

    Indentation is relative: providers format the same YAML with two, four or
    eight spaces, and treating only two-space keys as values silently dropped
    the provider's DNS servers.
    """
    values = {}
    current = ""
    key_indent = None
    for raw_line in str(block or "").splitlines():
        line = raw_line.rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        match = re.match(r"^([A-Za-z0-9-]+):\s*(.*?)\s*$", line.lstrip(" "))
        if match and indent > 0 and (key_indent is None or indent == key_indent):
            key_indent = indent
            current = match.group(1)
            value = match.group(2)
            inline = _inline_list(value)
            if inline is not None:
                values[current] = inline
            elif value:
                values[current] = _unquote(value)
            else:
                values[current] = []
            continue
        if current and indent >= (key_indent or 0) and line.lstrip().startswith("-"):
            item = _unquote(re.sub(r"^-\s*", "", line.lstrip()))
            if item and isinstance(values.get(current), list):
                values[current].append(item)
    return values


_MERGE_KEY = re.compile(
    r"""^(?:-\s+)?(?:[&!]\S+\s+)*(?:"<<"|'<<'|<<)\s*:"""
)
_EXPLICIT_MERGE_KEY = re.compile(
    r"""^(?:-\s+)?\?\s*(?:"<<"|'<<'|<<)\s*(?:#.*)?$"""
)


def has_merge_key(block):
    """Whether a block hides mapping keys behind a YAML ``<<`` merge key.

    The renderer keeps a native profile's ``dns:`` block as text and strips
    ``listen`` by scanning mapping keys.  YAML merge keys inject keys the
    scanner never sees (for example ``fallback-filter: &f`` on one line and
    ``<<: *f`` with a nested ``listen``), so a merged block cannot be trusted
    as flat DNS configuration.  Anchored merges and quoted/explicit spellings
    are handled as well.
    """
    for raw in str(block or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        rounded = re.sub(r"^-\s+", "", line)
        if _MERGE_KEY.match(rounded) or _EXPLICIT_MERGE_KEY.match(rounded):
            return True
    return False


def unsafe_block(block):
    """Reject YAML that can hide or rewrite a mapping key from the scanner.

    ``listen`` is stripped by reading mapping keys line by line.  Merge keys
    inject a ``listen`` mapping from an anchor, and a double-quoted key such as
    ``"\\x6cisten"`` is decoded by YAML to ``listen`` while the scanner still
    sees a different token.  Both forms are rejected instead of being rendered
    verbatim.
    """
    if has_merge_key(block):
        return True
    for raw in str(block or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "\\" in raw:
            return True
    return False


def usable_block(block):
    """Whether a profile's ``dns:`` block can actually resolve names.

    A bare ``dns:`` or ``dns: enable: false`` is not a DNS source.  Treating
    it as one made Auto force ``enable: true`` without any nameserver.
    """
    text = str(block or "")
    if not text.strip() or text.strip() == "dns:":
        return False
    if unsafe_block(text):
        return False
    values = _block_values(text)
    if not values:
        return False
    if "enable" in values and not _bool(values.get("enable")):
        return False
    nameserver = values.get("nameserver")
    if isinstance(nameserver, (list, tuple)):
        return any(isinstance(item, str) and item.strip() for item in nameserver)
    if isinstance(nameserver, str):
        return bool(nameserver.strip())
    return False


def profile_summary(block):
    """Read the DNS values a native profile declares, for display only."""
    values = _block_values(block)
    result = {}
    for key, field in (
        ("nameserver", "remote"),
        ("direct-nameserver", "direct"),
        ("default-nameserver", "bootstrap"),
        ("proxy-server-nameserver", "proxy_server"),
    ):
        value = values.get(key)
        if isinstance(value, list):
            result[field] = [item[:MAX_SERVER_LENGTH] for item in value[:MAX_SERVERS]]
        elif isinstance(value, str) and value:
            result[field] = [value[:MAX_SERVER_LENGTH]]
    if "ipv6" in values:
        result["ipv6"] = _bool(values.get("ipv6"))
    return result
