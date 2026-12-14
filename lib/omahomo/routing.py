"""Native mihomo routing profiles.

A routing profile is a mihomo YAML document.  Omahomo reads only the routing
part of that document -- ``rules``, ``proxy-groups`` and ``rule-providers`` --
and ignores everything else, exactly like a mihomo client that keeps its own
proxies and inbound settings.  There is no conversion from app-specific JSON,
share links or Xray routing: if a provider does not publish mihomo YAML, there
is nothing to import.

Two built-in policies are always available: Global (everything through the
selected server) and Bypass LAN (private and local destinations stay direct).
"""

import hashlib
import json
import re
import time
import urllib.parse

from . import paths

BUILTIN_GLOBAL = "builtin:global"
BUILTIN_LAN = "builtin:lan"
BUILTIN_DEFAULT = BUILTIN_GLOBAL
BUILTIN_IDS = (BUILTIN_GLOBAL, BUILTIN_LAN)
BUILTIN_NAMES = {
    BUILTIN_GLOBAL: "Global",
    BUILTIN_LAN: "Bypass LAN",
}

BUILTIN_TARGETS = {
    "PROXY",
    "AUTO",
    "DIRECT",
    "REJECT",
    "REJECT-DROP",
    "REJECT-TINYGIF",
    "PASS",
    "GLOBAL",
}
ALLOWED_FORMATS = {"mrs", "yaml", "text"}
ALLOWED_BEHAVIORS = {"domain", "ipcidr", "classical"}
ALLOWED_PROVIDER_TYPES = {"http"}
TOP_LEVEL_KEYS = {"rules", "proxy-groups", "rule-providers"}

# A routing profile is a full mihomo document, but Omahomo owns the inbound,
# TUN, DNS and controller side.  Keep that boundary explicit in the details UI
# instead of silently discarding most of the file.
MANAGED_TOP_LEVEL = {
    "mixed-port": "port",
    "port": "port",
    "socks-port": "port",
    "redir-port": "port",
    "tproxy-port": "port",
    "allow-lan": "lan",
    "bind-address": "lan",
    "lan-allowed-ips": "lan",
    "lan-disallowed-ips": "lan",
    "mode": "mode",
    "log-level": "log",
    "ipv6": "ipv6",
    "unified-delay": "performance",
    "tcp-concurrent": "performance",
    "find-process-mode": "process",
    "external-controller": "controller",
    "external-controller-tls": "controller",
    "external-controller-unix": "controller",
    "external-controller-pipe": "controller",
    "external-controller-cors": "controller",
    "external-controller-routing-mark": "controller",
    "external-doh-server": "controller",
    "external-ui": "controller",
    "external-ui-name": "controller",
    "external-ui-url": "controller",
    "secret": "controller",
    "profile": "cache",
    "tun": "tun",
    "sniffer": "sniffer",
    "tls": "controller",
}
IGNORED_TOP_LEVEL = {
    "proxies": "proxies",
    "proxy-providers": "proxy_providers",
    "dns": "dns",
    "hosts": "hosts",
}
UNSUPPORTED_TOP_LEVEL = {
    "listeners": "unsupported",
    "tunnels": "unsupported",
    "experimental": "unsupported",
    "ntp": "unsupported",
    "sub-rule": "unsupported",
    "authentication": "unsupported",
    "skip-auth-prefixes": "unsupported",
    "custom-certifactes": "unsupported",
}

MAX_YAML_BYTES = 512 * 1024
MAX_RULES = 5000
MAX_RULE_LENGTH = 400
MAX_GROUPS = 64
MAX_PROVIDERS = 64
MAX_GROUP_TARGETS = 256
MAX_STORED_PROFILES = 200
MAX_URL_LENGTH = 2048
MIN_PROVIDER_INTERVAL = 3600
MAX_PROVIDER_INTERVAL = 2592000

TOP_KEY = re.compile(r"^([A-Za-z][A-Za-z0-9_-]*):(.*)$")
SAFE_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
SAFE_GROUP_TARGET = re.compile(r"^[^,\r\n]{1,120}$")
SAFE_GEO = re.compile(r"^[a-z0-9._-]{1,80}$")
RULE_TYPE = re.compile(r"^[A-Z][A-Z0-9-]{0,31}$")
MERGE_KEY = re.compile(r"""^\s*(?:-\s+)?(?:[&!]\S+\s+)*(?:"<<"|'<<'|<<)\s*:""")
EXPLICIT_MERGE_KEY = re.compile(r"""^\s*(?:-\s+)?\?\s*(?:"<<"|'<<'|<<)\s*(?:#.*)?$""")
SPACED_KEY = re.compile(r"^\s*(?:-\s+)?[A-Za-z][A-Za-z0-9_-]*\s+:(?:\s|$)")


class RoutingError(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# Small YAML helpers
#
# A routing document is untrusted and deliberately limited.  Parsing only the
# routing subset is safer than adding a YAML dependency and accepting tags,
# anchors or merge keys.
# ---------------------------------------------------------------------------


def _text(value, limit=MAX_YAML_BYTES):
    text = str(value or "").replace("\r\n", "\n").replace("\r", "\n")
    text = text.lstrip("\ufeff")
    if len(text.encode("utf-8", errors="replace")) > limit:
        raise RoutingError("routing yaml is too large")
    return text


def _unquote(value):
    text = str(value or "").strip()
    if not text:
        return ""
    if text.startswith('"'):
        escaped = False
        for index in range(1, len(text)):
            char = text[index]
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                try:
                    return json.loads(text[: index + 1])
                except ValueError:
                    return text[1:index]
        return text[1:]
    if text.startswith("'"):
        index = 1
        result = []
        while index < len(text):
            char = text[index]
            if char == "'":
                if index + 1 < len(text) and text[index + 1] == "'":
                    result.append("'")
                    index += 2
                    continue
                return "".join(result)
            result.append(char)
            index += 1
        return "".join(result)
    for index, char in enumerate(text):
        if char == "#" and (index == 0 or text[index - 1].isspace()):
            text = text[:index].rstrip()
            break
    return text


def _bool(value, default=False):
    if isinstance(value, bool):
        return value
    text = str(value or "").strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off"):
        return False
    return default


def _int(value, default, low, high):
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number))


def _split_top(text):
    """Split a mihomo document into top-level blocks."""
    blocks = {}
    order = []
    current = None
    preamble = []
    for line in _text(text).split("\n"):
        match = TOP_KEY.match(line)
        if match:
            current = match.group(1)
            if current not in blocks:
                order.append(current)
            blocks[current] = [line]
            continue
        if current is None:
            preamble.append(line)
        else:
            blocks[current].append(line)
    return blocks, order, preamble


def _clean_lines(block):
    if isinstance(block, str):
        lines = block.splitlines()
    else:
        lines = list(block or [])
    if lines:
        lines = lines[1:]
    return lines


def _is_empty(line):
    return not str(line or "").strip() or str(line).lstrip().startswith("#")


def _shift_block(key, block):
    """Return a block whose list/map body starts at two spaces."""
    lines = list(block or [])
    body = _clean_lines(lines)
    indents = []
    for line in body:
        if _is_empty(line):
            continue
        indents.append(len(line) - len(line.lstrip(" ")))
    if not indents:
        return "%s:\n" % key
    shift = 2 - min(indents)
    shifted = []
    for line in body:
        if not line.strip():
            shifted.append("")
        elif shift > 0:
            shifted.append(" " * shift + line)
        elif shift < 0:
            remove = min(-shift, len(line) - len(line.lstrip(" ")))
            shifted.append(line[remove:])
        else:
            shifted.append(line)
    return "%s:\n%s\n" % (key, "\n".join(shifted).rstrip())


def _line_has_unsafe_yaml(line):
    """Detect YAML syntax the line parser cannot see, beyond quoted scalars.

    The routing importer reads groups and providers line by line and keeps the
    group text verbatim in the generated config.  A key written as
    ``"url": ...``, an explicit ``? url`` key, an anchor or tag at the start of
    an indented line, or a block scalar indicator with chomping (``|+``,
    ``|-``) looked like an ordinary line to the scanner while mihomo still
    applied it.  Walk the line instead, distinguishing quoted scalars and flow
    collections from plain scalars, and reject those constructs.
    """
    text = str(line)
    length = len(text)
    index = 0
    while index < length and text[index] == " ":
        index += 1
    flow = 0
    at_start = True
    while index < length:
        char = text[index]
        if char == "#" and (index == 0 or text[index - 1].isspace()):
            break
        if char in "'\"" and at_start:
            quote = char
            index += 1
            while index < length:
                current = text[index]
                if quote == '"' and current == "\\":
                    index += 2
                    continue
                if quote == "'" and current == "'" and index + 1 < length and text[index + 1] == "'":
                    index += 2
                    continue
                if current == quote:
                    index += 1
                    break
                index += 1
            else:
                # A multiline quoted scalar cannot be validated line by line.
                return False
            following = index
            while following < length and text[following] == " ":
                following += 1
            if flow == 0 and following < length and text[following] == ":":
                return True
            at_start = False
            continue
        if char in "[{" and at_start:
            flow += 1
            at_start = True
            index += 1
            continue
        if char in "]}" and flow:
            flow -= 1
            at_start = False
            index += 1
            continue
        if char == ",":
            if flow:
                at_start = True
            index += 1
            continue
        if char == ":":
            if index + 1 >= length or text[index + 1].isspace() or text[index + 1] in "[{":
                at_start = True
            index += 1
            continue
        if char in "-?" and at_start and (index + 1 >= length or text[index + 1].isspace()):
            if char == "?":
                return True
            at_start = True
            index += 1
            continue
        if char.isspace():
            index += 1
            continue
        if at_start and char in "&*!|>":
            return True
        at_start = False
        index += 1
    return False


def _reject_unsafe_yaml(text):
    for number, line in enumerate(text.split("\n"), 1):
        if "\t" in line:
            raise RoutingError("routing yaml line %d contains a tab" % number)
        if any(ord(char) < 32 or ord(char) == 127 for char in line):
            raise RoutingError("routing yaml contains control characters")
        if MERGE_KEY.match(line) or EXPLICIT_MERGE_KEY.match(line):
            raise RoutingError("routing yaml uses unsupported merge keys")
        if _line_has_unsafe_yaml(line) or SPACED_KEY.match(line):
            raise RoutingError("routing yaml uses an unsupported YAML feature on line %d" % number)


def _https_url(value, label="url"):
    text = _unquote(value)
    if not text or len(text) > MAX_URL_LENGTH:
        raise RoutingError("routing %s is missing or too long" % label)
    if re.search(r"[\x00-\x20\x7f]", text):
        raise RoutingError("routing %s contains whitespace" % label)
    if "\\" in text:
        # YAML double-quoted scalars accept escapes JSON does not (for example
        # ``\x6c``); parsing one with a JSON fallback can validate a public
        # host while mihomo later decodes ``localhost``.  Reject backslashes
        # instead of trying to emulate every YAML escape.
        raise RoutingError("routing %s contains unsupported characters" % label)
    parsed = urllib.parse.urlsplit(text)
    if parsed.scheme != "https" or not parsed.netloc:
        raise RoutingError("routing %s must be https" % label)
    if parsed.username or parsed.password:
        raise RoutingError("routing %s must not embed credentials" % label)
    try:
        host = parsed.hostname
    except ValueError as exc:
        raise RoutingError("routing %s is invalid" % label) from exc
    if _local_host(host):
        raise RoutingError("routing %s points to a local address" % label)
    return text


def _local_host(host):
    from .util import is_local_host

    return is_local_host(host)


def _block_values(block):
    values = {}
    lines = list(block or [])
    if lines:
        match = TOP_KEY.match(lines[0])
        if match and match.group(2).strip():
            values[match.group(1)] = _unquote(match.group(2))
    for line in lines[1:]:
        match = re.match(r"^  ([a-z0-9-]+):\s*(.*?)\s*$", line)
        if match:
            values[match.group(1)] = _unquote(match.group(2))
    return values


def _block_summary(key, block, rules, groups, providers):
    values = _block_values(block)
    if key == "rules":
        return str(len(rules))
    if key == "proxy-groups":
        return str(len(groups)) if groups else "PROXY + AUTO"
    if key == "rule-providers":
        return str(len(providers))
    if key == "proxy-providers":
        return str(
            sum(
                1
                for line in _clean_lines(block)
                if re.match(r"^  [A-Za-z0-9_-]{1,64}:\s*$", line)
            )
        )
    if key == "proxies":
        return str(
            sum(1 for line in _clean_lines(block) if re.match(r"^\s*-\s+name:\s*", line))
        )
    if key == "tun":
        stack = values.get("stack") or "gvisor"
        return "%s, %s" % (stack, "on" if _bool(values.get("enable")) else "off")
    if key == "dns":
        mode = values.get("enhanced-mode") or ""
        return mode or ("on" if _bool(values.get("enable")) else "off")
    if key == "sniffer":
        return "on" if _bool(values.get("enable")) else "off"
    if key == "profile":
        parts = []
        if _bool(values.get("store-selected")):
            parts.append("selected")
        if _bool(values.get("store-fake-ip")):
            parts.append("fake-ip")
        return ", ".join(parts)
    return values.get(key, "")


def _config_blocks(blocks, order, rules, groups, providers):
    result = []
    seen = set()
    for key in order:
        if key in seen:
            continue
        seen.add(key)
        if key == "proxy-groups" and not groups:
            # Only PROXY/AUTO were declared; both are owned by Omahomo.
            status, reason = "managed", "groups"
        elif key in TOP_LEVEL_KEYS:
            status, reason = "used", key
        elif key in MANAGED_TOP_LEVEL:
            status, reason = "managed", MANAGED_TOP_LEVEL[key]
        elif key in IGNORED_TOP_LEVEL:
            status, reason = "ignored", IGNORED_TOP_LEVEL[key]
        else:
            status, reason = "unsupported", UNSUPPORTED_TOP_LEVEL.get(key, "unknown")
        result.append(
            {
                "key": key,
                "status": status,
                "summary": _block_summary(key, blocks.get(key, []), rules, groups, providers),
                "reason": reason,
            }
        )
    if "rules" not in seen and rules:
        result.insert(
            0,
            {
                "key": "rules",
                "status": "used",
                "summary": str(len(rules)),
                "reason": "rules",
            },
        )
    return result


def _source_label(url):
    try:
        parsed = urllib.parse.urlsplit(str(url or ""))
        host = (parsed.hostname or "").lower()
        parts = [part for part in parsed.path.split("/") if part]
    except ValueError:
        return ""
    if not parts:
        return host
    leaf = parts[-1]
    if host == "cdn.jsdelivr.net" and "gh" in parts:
        index = parts.index("gh")
        if index + 2 < len(parts):
            repo = parts[index + 2].split("@", 1)[0]
            return ("jsDelivr · %s/%s" % (repo, leaf))[:120]
    if host == "raw.githubusercontent.com" and len(parts) >= 2:
        return ("GitHub · %s/%s" % (parts[1], leaf))[:120]
    return ("%s · %s" % (host, leaf))[:120]


def _rule_meta_for(rules, providers=None):
    provider_map = {
        str(provider.get("name") or ""): provider
        for provider in (providers or [])
        if isinstance(provider, dict)
    }
    result = []
    for rule in rules or []:
        try:
            kind, payload, target = _rule_target(rule)
        except RoutingError:
            continue
        parts = _rule_parts(rule)
        options = []
        if kind not in ("MATCH", "AND", "OR", "NOT"):
            options = [part for part in parts[3:] if part]
        provider = payload if kind == "RULE-SET" else ""
        meta = provider_map.get(provider) or {}
        result.append(
            {
                "text": rule,
                "type": kind,
                "payload": payload,
                "target": target,
                "options": options,
                "provider": provider,
                "provider_behavior": str(meta.get("behavior") or ""),
            }
        )
    return result


# ---------------------------------------------------------------------------
# Rule and target parsing
# ---------------------------------------------------------------------------


def _rule_parts(rule):
    parts = []
    current = []
    depth = 0
    quote = ""
    for char in rule:
        if quote:
            current.append(char)
            if char == quote:
                quote = ""
            continue
        if char in ("'", '"'):
            quote = char
            current.append(char)
            continue
        if char == "(":
            depth += 1
        elif char == ")" and depth:
            depth -= 1
        if char == "," and depth == 0:
            parts.append("".join(current).strip())
            current = []
            continue
        current.append(char)
    parts.append("".join(current).strip())
    return parts


def _rule_target(rule):
    parts = _rule_parts(rule)
    if not parts or not RULE_TYPE.match(parts[0].upper()):
        raise RoutingError("routing rule has no valid type: %s" % rule[:80])
    kind = parts[0].upper()
    if kind == "MATCH":
        if len(parts) < 2 or not parts[1]:
            raise RoutingError("routing MATCH rule has no target")
        return kind, "", parts[1]
    if kind == "RULE-SET":
        if len(parts) < 3 or not parts[1] or not parts[2]:
            raise RoutingError("routing RULE-SET rule is incomplete")
        return kind, parts[1], parts[2]
    if len(parts) < 3 or not parts[2]:
        raise RoutingError("routing rule has no target: %s" % rule[:80])
    return kind, parts[1], parts[2]


def _parse_rules(lines):
    rules = []
    for line in lines:
        if _is_empty(line):
            continue
        match = re.match(r"^\s*-\s+(.+?)\s*$", line)
        if match:
            value = _unquote(match.group(1))
        elif line.lstrip().startswith("-"):
            raise RoutingError("routing rule list item is empty")
        else:
            raise RoutingError("routing rules must be a YAML list")
        if not value:
            continue
        if len(value) > MAX_RULE_LENGTH:
            raise RoutingError("routing rule is too long")
        if any(ord(char) < 32 or ord(char) == 127 for char in value):
            raise RoutingError("routing rule contains control characters")
        if value[0] in "&*!|>":
            raise RoutingError("routing rule uses an unsupported YAML feature")
        rules.append(value)
        if len(rules) > MAX_RULES:
            raise RoutingError("routing yaml has too many rules")
    if not rules:
        raise RoutingError("routing yaml has no rules")
    return rules


def _parse_plain_rules(lines):
    rules = []
    for line in lines:
        text = str(line or "").strip()
        if not text or text.startswith("#"):
            continue
        if text.startswith("- "):
            text = text[2:].strip()
        if not text:
            continue
        value = _unquote(text)
        if len(value) > MAX_RULE_LENGTH:
            raise RoutingError("routing rule is too long")
        if any(ord(char) < 32 or ord(char) == 127 for char in value):
            raise RoutingError("routing rule contains control characters")
        if value and value[0] in "&*!|>":
            raise RoutingError("routing rule uses an unsupported YAML feature")
        rules.append(value)
        if len(rules) > MAX_RULES:
            raise RoutingError("routing yaml has too many rules")
    if not rules:
        raise RoutingError("routing yaml has no rules")
    return rules


# ---------------------------------------------------------------------------
# Proxy groups and rule providers
# ---------------------------------------------------------------------------


def _entry_lines(block):
    body = _clean_lines(block)
    for line in body:
        # A flow-style entry mixed into a block-style list is not normalised
        # (the normaliser only handles an all-flow block) and would bypass the
        # field scanner while mihomo still applies its url/use fields.
        if re.match(r"^\s*-\s*[\{\[]", line):
            raise RoutingError("routing proxy-groups must not mix flow and block entries")
    starts = [
        index
        for index, line in enumerate(body)
        if re.match(r"^  - name:\s*", line)
    ]
    if not starts:
        raise RoutingError("routing proxy-groups has no entries")
    entries = []
    for position, start in enumerate(starts):
        end = starts[position + 1] if position + 1 < len(starts) else len(body)
        entries.append(body[start:end])
        if len(entries) > MAX_GROUPS:
            raise RoutingError("routing yaml has too many proxy groups")
    return entries


def _flow_list(value):
    text = _unquote(value)
    if not text.startswith("[") or not text.endswith("]"):
        return None
    inner = text[1:-1].strip()
    if not inner:
        return []
    return [_unquote(item) for item in inner.split(",") if item.strip()]


def _parse_groups(block):
    groups = []
    names = []
    for lines in _entry_lines(block):
        name_match = re.match(r"^  - name:\s*(.+?)\s*$", lines[0])
        if not name_match:
            raise RoutingError("routing proxy group has no name")
        name = _unquote(name_match.group(1))
        if name.startswith("-"):
            raise RoutingError("routing proxy group has an invalid name")
        if not name or len(name) > 120 or any(ord(char) < 32 for char in name):
            raise RoutingError("routing proxy group has an invalid name")
        if name in names:
            raise RoutingError("routing proxy group is duplicated: %s" % name)
        names.append(name)
        group_type = ""
        proxies = []
        include_all = False
        include_all_proxies = False
        include_all_providers = False
        hidden = False
        group_url = ""
        group_interval = 0
        default_selected = ""
        in_proxies = False
        proxies_indent = 0
        seen_use = False
        for line in lines[1:]:
            if _is_empty(line):
                continue
            if re.match(r"^\s+use:", line):
                seen_use = True
            if in_proxies:
                match = re.match(r"^(\s*)-\s*(.+?)\s*$", line)
                if match and len(match.group(1)) >= proxies_indent:
                    proxies.append(_unquote(match.group(2)))
                    continue
                in_proxies = False
            if re.match(r"^ {0,2}-\s", line) or not re.match(
                r"^    [A-Za-z0-9_-]+:", line
            ):
                # Nested mappings, multiline scalars and other indentation
                # tricks are kept verbatim in the emitted group text, so the
                # line scanner must reject anything it cannot account for.
                raise RoutingError(
                    "routing proxy group %s has unsupported YAML structure" % name
                )
            if re.match(r"^    url:\s*(?:#.*)?$", line):
                raise RoutingError("routing proxy group %s has an invalid url" % name)
            match = re.match(r"^    type:\s*(.+?)\s*$", line)
            if match and not group_type:
                group_type = _unquote(match.group(1))
                continue
            match = re.match(r"^    (include-all|include-all-proxies):\s*(.+?)\s*$", line)
            if match:
                include_all = _bool(_unquote(match.group(2)))
                if match.group(1) == "include-all-proxies":
                    include_all_proxies = include_all
                continue
            match = re.match(r"^    include-all-providers:\s*(.+?)\s*$", line)
            if match:
                include_all_providers = _bool(_unquote(match.group(1)))
                continue
            match = re.match(r"^    hidden:\s*(.+?)\s*$", line)
            if match:
                hidden = _bool(_unquote(match.group(1)))
                continue
            match = re.match(r"^    default-selected:\s*(.+?)\s*$", line)
            if match:
                default_selected = _unquote(match.group(1))
                continue
            match = re.match(r"^    interval:\s*(.+?)\s*$", line)
            if match:
                group_interval = _int(_unquote(match.group(1)), 0, 0, 86400)
                continue
            match = re.match(r"^    proxies:\s*(.+?)\s*$", line)
            if match:
                raw = match.group(1)
                flow = _flow_list(raw)
                if flow is not None:
                    proxies.extend(flow)
                elif _unquote(raw):
                    raise RoutingError("routing proxy group %s has invalid proxies" % name)
                else:
                    proxies_indent = len(line) - len(line.lstrip(" "))
                    in_proxies = True
                continue
            match = re.match(r"^    proxies:\s*$", line)
            if match:
                proxies_indent = len(line) - len(line.lstrip(" "))
                in_proxies = True
                continue
            match = re.match(r"^    url:\s*(.+?)\s*$", line)
            if match:
                group_url = _https_url(match.group(1), "proxy group url")
                continue
        if seen_use:
            raise RoutingError("routing proxy group %s uses a proxy provider" % name)
        if not group_type:
            raise RoutingError("routing proxy group %s has no type" % name)
        if len(proxies) > MAX_GROUP_TARGETS:
            raise RoutingError("routing proxy group %s has too many targets" % name)
        if not proxies and not include_all:
            raise RoutingError("routing proxy group %s has no proxies" % name)
        if name in ("PROXY", "AUTO"):
            continue
        groups.append(
            {
                "name": name,
                "type": group_type,
                "proxies": proxies,
                "include_all": include_all,
                "include_all_proxies": include_all_proxies,
                "include_all_providers": include_all_providers,
                "hidden": hidden,
                "url": group_url,
                "interval": group_interval,
                "default_selected": default_selected,
                "text": "\n".join(lines).rstrip() + "\n",
            }
        )
    return groups, names


def _provider_entries(block):
    body = _clean_lines(block)
    for line in body:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if len(line) - len(line.lstrip(" ")) == 2 and not re.match(
            r"^  [A-Za-z0-9_-]{1,64}:\s*$", line
        ):
            # A provider name the renderer will not accept (for example
            # "bad.name:") used to be skipped by the splitter and rendered by
            # mihomo.  Check YAML would pass and applying would then fail.
            raise RoutingError("routing rule provider has an invalid entry")
    starts = [
        index
        for index, line in enumerate(body)
        if re.match(r"^  [A-Za-z0-9_-]{1,64}:\s*$", line)
    ]
    if not starts:
        raise RoutingError("routing rule-providers has no entries")
    entries = []
    for position, start in enumerate(starts):
        end = starts[position + 1] if position + 1 < len(starts) else len(body)
        entries.append(body[start:end])
        if len(entries) > MAX_PROVIDERS:
            raise RoutingError("routing yaml has too many rule providers")
    return entries


def _provider_path(name, fmt, value):
    text = _unquote(value).replace("\\", "/")
    extension = {"mrs": "mrs", "yaml": "yaml", "text": "txt"}.get(fmt, "mrs")
    fallback = "./ruleset/%s.%s" % (name, extension)
    if not text:
        return fallback
    if text.startswith("./"):
        text = text[2:]
    if text.startswith("ruleset/"):
        text = text[len("ruleset/"):]
    if not text or text.startswith("/") or ".." in text.split("/") or "~" in text:
        return fallback
    if not re.fullmatch(r"[A-Za-z0-9._-]+", text):
        return fallback
    return "./ruleset/" + text


def _parse_providers(block):
    providers = []
    for lines in _provider_entries(block):
        name_match = re.match(r"^  ([A-Za-z0-9_-]{1,64}):\s*$", lines[0])
        if not name_match:
            raise RoutingError("routing rule provider has an invalid name")
        name = name_match.group(1)
        if not SAFE_NAME.match(name):
            raise RoutingError("routing rule provider has an invalid name")
        values = {}
        for line in lines[1:]:
            match = re.match(r"^    ([a-z-]+):\s*(.+?)\s*$", line)
            if match:
                values[match.group(1)] = _unquote(match.group(2))
        provider_type = values.get("type", "").lower()
        if provider_type not in ALLOWED_PROVIDER_TYPES:
            raise RoutingError("routing rule provider %s must use type: http" % name)
        behavior = values.get("behavior", "").lower()
        if behavior not in ALLOWED_BEHAVIORS:
            raise RoutingError("routing rule provider %s has an invalid behavior" % name)
        fmt = values.get("format", "").lower()
        if fmt not in ALLOWED_FORMATS:
            raise RoutingError("routing rule provider %s has an invalid format" % name)
        url = _https_url(values.get("url", ""), "rule provider url")
        path = _provider_path(name, fmt, values.get("path", ""))
        interval = _int(values.get("interval"), 86400, MIN_PROVIDER_INTERVAL, MAX_PROVIDER_INTERVAL)
        proxy = values.get("proxy") or "PROXY"
        try:
            source_host = (urllib.parse.urlsplit(url).hostname or "").lower()
        except ValueError:
            source_host = ""
        providers.append(
            {
                "name": name,
                "type": provider_type,
                "behavior": behavior,
                "format": fmt,
                "url": url,
                "path": path,
                "interval": interval,
                "proxy": proxy,
                "source_host": source_host,
                "source_label": _source_label(url),
                "text": "\n".join(lines).rstrip() + "\n",
            }
        )
    return providers


def _provider_text(provider):
    """Keep the original provider fields, but normalise the cache path."""
    lines = provider["text"].splitlines()
    replaced = False
    result = []
    for line in lines:
        path_match = re.match(r"^(\s+)path:\s*", line)
        interval_match = re.match(r"^(\s+)interval:\s*", line)
        if path_match:
            result.append("%spath: %s" % (path_match.group(1), json.dumps(provider["path"])))
            replaced = True
        elif interval_match:
            result.append("%sinterval: %d" % (interval_match.group(1), int(provider["interval"])))
        else:
            result.append(line)
    if not replaced:
        result.append("    path: %s" % json.dumps(provider["path"]))
    return "\n".join(result).rstrip() + "\n"


# ---------------------------------------------------------------------------
# Flow-style YAML
#
# mihomo accepts flow mappings and sequences for the routing blocks, and some
# providers publish ``rules: ["...", "..."]`` or a one-line
# ``proxy-groups: [{...}]``.  The line-oriented importer below only understood
# block style, so a valid profile was rejected as malformed.  These helpers
# parse the small YAML flow subset Omahomo accepts and normalise it back to
# block style before the validated importer runs.
# ---------------------------------------------------------------------------

FLOW_KEYS = ("rules", "proxy-groups", "rule-providers")


def _flow_skip(text, index):
    while index < len(text) and text[index] in " \t\r\n":
        index += 1
    return index


def _flow_scalar(text, index):
    if index >= len(text):
        raise RoutingError("routing flow value is incomplete")
    quote = text[index]
    if quote in ("'", '"'):
        start = index
        index += 1
        while index < len(text):
            char = text[index]
            if quote == '"' and char == "\\":
                index += 2
                continue
            if char == quote:
                if quote == "'" and index + 1 < len(text) and text[index + 1] == "'":
                    index += 2
                    continue
                index += 1
                return _unquote(text[start:index]), index
            index += 1
        raise RoutingError("routing flow value has an unterminated string")
    start = index
    while index < len(text) and text[index] not in ",]}":
        index += 1
    raw = text[start:index].strip()
    if not raw:
        raise RoutingError("routing flow value is empty")
    return _unquote(raw), index


def _flow_key(text, index):
    index = _flow_skip(text, index)
    if index >= len(text):
        raise RoutingError("routing flow mapping is incomplete")
    if text[index] in ("'", '"'):
        key, index = _flow_scalar(text, index)
    else:
        start = index
        while index < len(text) and text[index] not in ":,{}[]":
            index += 1
        key = text[start:index].strip()
        if not key:
            raise RoutingError("routing flow mapping has an empty key")
    index = _flow_skip(text, index)
    if index >= len(text) or text[index] != ":":
        raise RoutingError("routing flow mapping key has no value")
    return key, index + 1


def _flow_value(text, index, depth=0):
    if depth > 32:
        raise RoutingError("routing flow value is nested too deeply")
    index = _flow_skip(text, index)
    if index >= len(text):
        raise RoutingError("routing flow value is incomplete")
    char = text[index]
    if char == "[":
        values = []
        index = _flow_skip(text, index + 1)
        if index < len(text) and text[index] == "]":
            return values, index + 1
        while True:
            value, index = _flow_value(text, index, depth + 1)
            values.append(value)
            index = _flow_skip(text, index)
            if index >= len(text):
                raise RoutingError("routing flow sequence is unterminated")
            if text[index] == "]":
                return values, index + 1
            if text[index] != ",":
                raise RoutingError("routing flow sequence is malformed")
            index = _flow_skip(text, index + 1)
            if index < len(text) and text[index] == "]":
                return values, index + 1
    if char == "{":
        values = {}
        index = _flow_skip(text, index + 1)
        if index < len(text) and text[index] == "}":
            return values, index + 1
        while True:
            key, index = _flow_key(text, index)
            value, index = _flow_value(text, index, depth + 1)
            values[key] = value
            index = _flow_skip(text, index)
            if index >= len(text):
                raise RoutingError("routing flow mapping is unterminated")
            if text[index] == "}":
                return values, index + 1
            if text[index] != ",":
                raise RoutingError("routing flow mapping is malformed")
            index = _flow_skip(text, index + 1)
            if index < len(text) and text[index] == "}":
                return values, index + 1
    return _flow_scalar(text, index)


def _flow_document(text):
    value, index = _flow_value(text, 0)
    if _flow_skip(text, index) != len(text):
        raise RoutingError("routing flow document has trailing content")
    return value


def _flow_dump(value):
    if isinstance(value, dict):
        parts = []
        for key, item in value.items():
            name = str(key)
            if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
                name = json.dumps(name, ensure_ascii=False)
            parts.append("%s: %s" % (name, _flow_dump(item)))
        return "{" + ", ".join(parts) + "}"
    if isinstance(value, list):
        return "[" + ", ".join(_flow_dump(item) for item in value) + "]"
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    if isinstance(value, (int, float)):
        return str(value)
    return json.dumps(str(value), ensure_ascii=False)


def _flow_boolean(value):
    return bool(value)


def _emit_flow_rules(value):
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise RoutingError("routing rules must be a list of strings")
    return "rules:\n" + "".join(
        "  - %s\n" % json.dumps(item, ensure_ascii=False) for item in value
    )


def _emit_flow_groups(value):
    if not isinstance(value, list):
        raise RoutingError("routing proxy-groups must be a list")
    lines = ["proxy-groups:\n"]
    for group in value:
        if not isinstance(group, dict):
            raise RoutingError("routing proxy group must be a mapping")
        if group.get("use"):
            raise RoutingError(
                "routing proxy group %s uses a proxy provider" % group.get("name", "")
            )
        lines.append("  - name: %s\n" % _flow_dump(group.get("name", "")))
        field = group.get("type")
        if field is not None:
            lines.append("    type: %s\n" % _flow_dump(field))
        for key in ("include-all", "include-all-proxies", "include-all-providers", "hidden"):
            if key in group:
                lines.append("    %s: %s\n" % (key, "true" if _flow_boolean(group[key]) else "false"))
        for key in ("url", "default-selected"):
            if key in group:
                lines.append("    %s: %s\n" % (key, _flow_dump(group[key])))
        if "interval" in group:
            lines.append("    interval: %s\n" % _flow_dump(group["interval"]))
        proxies = group.get("proxies")
        if proxies is not None:
            if not isinstance(proxies, list):
                raise RoutingError("routing proxy group proxies must be a list")
            lines.append("    proxies:\n")
            for proxy in proxies:
                lines.append("      - %s\n" % _flow_dump(proxy))
    return "".join(lines)


def _emit_flow_providers(value):
    if not isinstance(value, dict):
        raise RoutingError("routing rule-providers must be a mapping")
    lines = ["rule-providers:\n"]
    for name, provider in value.items():
        if not isinstance(name, str) or not SAFE_NAME.match(name):
            raise RoutingError("routing rule provider has an invalid name")
        if not isinstance(provider, dict):
            raise RoutingError("routing rule provider must be a mapping")
        lines.append("  %s:\n" % name)
        for key in (
            "type",
            "behavior",
            "format",
            "url",
            "path",
            "interval",
            "proxy",
        ):
            if key in provider:
                lines.append("    %s: %s\n" % (key, _flow_dump(provider[key])))
    return "".join(lines)


def _emit_flow_section(key, value):
    if key == "rules":
        return _emit_flow_rules(value)
    if key == "proxy-groups":
        return _emit_flow_groups(value)
    if key == "rule-providers":
        return _emit_flow_providers(value)
    raise RoutingError("routing flow section is unsupported: %s" % key)


def _normalize_flow_section(key, block):
    lines = block.split("\n")
    if not lines or ":" not in lines[0]:
        return block
    payload = lines[0].split(":", 1)[1] + "\n" + "\n".join(lines[1:])
    index = _flow_skip(payload, 0)
    if index >= len(payload) or payload[index] not in "[{":
        return block
    try:
        value, end = _flow_value(payload, index)
        if _flow_skip(payload, end) != len(payload):
            return block
        return _emit_flow_section(key, value)
    except RoutingError:
        return block


def _normalize_flow_group_entries(block):
    lines = block.split("\n")
    body = [
        line
        for line in lines[1:]
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if not body or not all(re.match(r"^\s*-\s*[\{\[]", line) for line in body):
        return block
    groups = []
    for line in body:
        match = re.match(r"^\s*-\s*(.+?)\s*$", line)
        if not match:
            return block
        try:
            value, end = _flow_value(match.group(1), 0)
        except RoutingError:
            return block
        if _flow_skip(match.group(1), end) != len(match.group(1)):
            return block
        groups.append(value)
    return _emit_flow_groups(groups)


def _normalize_flow_provider_entries(block):
    lines = block.split("\n")
    body = [
        line
        for line in lines[1:]
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if not body:
        return block
    providers = {}
    for line in body:
        match = re.match(r"^\s*([A-Za-z0-9_-]+):\s*([\{\[].*)$", line)
        if not match:
            return block
        try:
            value, end = _flow_value(match.group(2), 0)
        except RoutingError:
            return block
        if _flow_skip(match.group(2), end) != len(match.group(2)):
            return block
        providers[match.group(1)] = value
    return _emit_flow_providers(providers)


def _normalize_flow_entries(key, block):
    if key == "proxy-groups":
        return _normalize_flow_group_entries(block)
    if key == "rule-providers":
        return _normalize_flow_provider_entries(block)
    return block


def _emit_flow_document(value):
    if not isinstance(value, dict):
        raise RoutingError("routing flow document must be a mapping")
    if not any(key in value for key in FLOW_KEYS):
        return ""
    parts = []
    for key, item in value.items():
        if key in FLOW_KEYS:
            parts.append(_emit_flow_section(key, item))
        else:
            if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", key):
                raise RoutingError("routing flow document has an invalid top-level key")
            parts.append("%s: %s\n" % (key, _flow_dump(item)))
    return "".join(parts)


def _normalize_flow_routing(text):
    """Rewrite valid flow-style routing sections into block style."""
    stripped = text.lstrip()
    if stripped.startswith("{"):
        try:
            value = _flow_document(stripped)
            emitted = _emit_flow_document(value)
        except RoutingError:
            return text
        return emitted or text
    blocks, order, preamble = _split_top(text)
    changed = False
    for key in FLOW_KEYS:
        if key in blocks:
            current = "\n".join(blocks[key])
            updated = _normalize_flow_section(key, current)
            if updated == current:
                updated = _normalize_flow_entries(key, current)
            if updated != current:
                blocks[key] = updated.rstrip("\n").split("\n")
                changed = True
    if not changed:
        return text
    parts = list(preamble)
    for key in order:
        parts.extend(blocks[key])
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Parsing a routing document
# ---------------------------------------------------------------------------


def parse_yaml(value, name="Mihomo routing"):
    """Parse and validate the routing part of a mihomo YAML document."""
    text = _text(value)
    if not text.strip():
        raise RoutingError("routing yaml is empty")
    if re.search(r"^\s*(?:happ|incy)://", text, re.MULTILINE):
        raise RoutingError("routing profile must be mihomo YAML, not a share link")
    _reject_unsafe_yaml(text)
    text = _normalize_flow_routing(text)
    # The flow normaliser rebuilds sections from unescaped provider names and
    # scalar values, so validate its output again before the line parser sees
    # it.
    _reject_unsafe_yaml(text)
    if text.lstrip().startswith(("{", "[")):
        raise RoutingError("routing profile must be mihomo YAML, not JSON")

    blocks, order, preamble = _split_top(text)
    if not order:
        rules = _parse_plain_rules(preamble)
        return _finish_plan(name, rules, [], [], blocks=blocks, order=order)

    if "rules" not in blocks:
        raise RoutingError("routing yaml has no rules")
    rules = _parse_rules(_clean_lines(blocks["rules"]))

    groups = []
    group_names = []
    if "proxy-groups" in blocks:
        groups, group_names = _parse_groups(_shift_block("proxy-groups", blocks["proxy-groups"]))
    providers = []
    if "rule-providers" in blocks:
        providers = _parse_providers(
            _shift_block("rule-providers", blocks["rule-providers"])
        )
    return _finish_plan(
        name,
        rules,
        groups,
        providers,
        group_names,
        blocks=blocks,
        order=order,
    )


def _finish_plan(
    name,
    rules,
    groups,
    providers,
    group_names=None,
    blocks=None,
    order=None,
):
    group_names = list(group_names or [group["name"] for group in groups])
    targets = set(group_names) | BUILTIN_TARGETS
    provider_names = {provider["name"] for provider in providers}

    for group in groups:
        for target in group["proxies"]:
            if target not in targets:
                raise RoutingError(
                    "routing proxy group %s references unknown target %s"
                    % (group["name"], target)
                )
    for provider in providers:
        if provider["proxy"] not in targets:
            raise RoutingError(
                "routing rule provider %s references unknown target %s"
                % (provider["name"], provider["proxy"])
            )

    seen_match = False
    for rule in rules:
        kind, value, target = _rule_target(rule)
        if kind == "MATCH":
            seen_match = True
        if kind == "RULE-SET" and value not in provider_names:
            raise RoutingError("routing rule uses missing rule provider %s" % value)
        if target not in targets:
            raise RoutingError("routing rule references unknown target %s" % target)
    if not seen_match:
        if len(rules) >= MAX_RULES:
            # _rules_block() caps its output at MAX_RULES.  Appending a
            # generated MATCH here would make it the 5001st rule, which that
            # cap would silently drop, leaving unmatched traffic with no
            # explicit target.
            raise RoutingError("routing yaml has too many rules")
        rules.append("MATCH,PROXY")

    provider_text = ""
    if providers:
        provider_text = "rule-providers:\n" + "".join(
            _provider_text(provider) for provider in providers
        )
    provider_meta = [
        {key: value for key, value in provider.items() if key != "text"}
        for provider in providers
    ]
    group_meta = [
        {
            "name": group["name"],
            "type": group["type"],
            "proxies": list(group["proxies"]),
            "include_all": group["include_all"],
            "include_all_proxies": group["include_all_proxies"],
            "include_all_providers": group["include_all_providers"],
            "hidden": group["hidden"],
            "url": group["url"],
            "interval": group["interval"],
            "default_selected": group["default_selected"],
            "member_count": len(group["proxies"]),
        }
        for group in groups
    ]
    group_text = [group.pop("text") for group in groups]
    config_blocks = _config_blocks(
        blocks or {}, order or [], rules, groups, providers
    )
    ignored = sorted(
        item["key"] for item in config_blocks if item["status"] == "ignored"
    )
    return {
        "id": "",
        "name": str(name or "Mihomo routing")[:120],
        "rules": rules,
        "rule_meta": _rule_meta_for(rules, provider_meta),
        "groups": group_text,
        "group_meta": group_meta,
        "providers": provider_text,
        "provider_meta": provider_meta,
        "config_blocks": config_blocks,
        "ignored": ignored,
        "lan_bypass": False,
    }


# ---------------------------------------------------------------------------
# Built-in policies
# ---------------------------------------------------------------------------

BYPASS_LAN_RULES = [
    # Local names, including mDNS and single-label hosts such as ``nas``.
    "DOMAIN,localhost,DIRECT",
    "DOMAIN-SUFFIX,localhost,DIRECT",
    "DOMAIN-SUFFIX,local,DIRECT",
    "DOMAIN-SUFFIX,lan,DIRECT",
    "DOMAIN-SUFFIX,home.arpa,DIRECT",
    "DOMAIN-SUFFIX,internal,DIRECT",
    "DOMAIN-SUFFIX,home,DIRECT",
    "DOMAIN-SUFFIX,localdomain,DIRECT",
    # Tailscale MagicDNS names resolve to the CGNAT range above.
    "DOMAIN-SUFFIX,ts.net,DIRECT",
    "DOMAIN-REGEX,^[^.]+$,DIRECT",
    # Private, carrier-grade NAT, loopback, link-local and multicast.
    "IP-CIDR,10.0.0.0/8,DIRECT,no-resolve",
    "IP-CIDR,100.64.0.0/10,DIRECT,no-resolve",
    "IP-CIDR,127.0.0.0/8,DIRECT,no-resolve",
    "IP-CIDR,169.254.0.0/16,DIRECT,no-resolve",
    "IP-CIDR,172.16.0.0/12,DIRECT,no-resolve",
    "IP-CIDR,192.168.0.0/16,DIRECT,no-resolve",
    "IP-CIDR,224.0.0.0/4,DIRECT,no-resolve",
    "IP-CIDR,255.255.255.255/32,DIRECT,no-resolve",
    "IP-CIDR6,::/128,DIRECT,no-resolve",
    "IP-CIDR6,::1/128,DIRECT,no-resolve",
    "IP-CIDR6,fc00::/7,DIRECT,no-resolve",
    "IP-CIDR6,fe80::/10,DIRECT,no-resolve",
    "IP-CIDR6,ff00::/8,DIRECT,no-resolve",
    "MATCH,PROXY",
]


def _builtin_entries(st):
    value = st.get("routing_builtin")
    if not isinstance(value, dict):
        value = {}
        st["routing_builtin"] = value
    return value


def builtin_override(st, profile_id):
    if profile_id not in BUILTIN_IDS:
        return None
    entry = _builtin_entries(st).get(profile_id)
    if not isinstance(entry, dict):
        return None
    yaml = entry.get("yaml")
    if not isinstance(yaml, str) or not yaml.strip():
        return None
    return entry


def builtin_name(st, profile_id):
    entry = builtin_override(st, profile_id)
    return str(entry.get("name") or "") if entry else ""


def builtin_customized(st, profile_id):
    return builtin_override(st, profile_id) is not None


def builtin_plan(profile_id=BUILTIN_DEFAULT, st=None):
    """Return the effective built-in plan, including a saved override."""
    if profile_id == BUILTIN_LAN:
        rules = list(BYPASS_LAN_RULES)
        base = {
            "id": BUILTIN_LAN,
            "name": "Bypass LAN",
            "rules": rules,
            "rule_meta": _rule_meta_for(rules),
            "groups": [],
            "group_meta": [],
            "providers": "",
            "provider_meta": [],
            "config_blocks": [],
            "ignored": [],
            "lan_bypass": True,
        }
    else:
        rules = ["MATCH,PROXY"]
        base = {
            "id": BUILTIN_GLOBAL,
            "name": "Global",
            "rules": rules,
            "rule_meta": _rule_meta_for(rules),
            "groups": [],
            "group_meta": [],
            "providers": "",
            "provider_meta": [],
            "config_blocks": [],
            "ignored": [],
            "lan_bypass": False,
        }
    if st is None:
        return base
    entry = builtin_override(st, profile_id)
    if entry is None:
        return base
    try:
        parsed = parse_yaml(entry.get("yaml") or "", entry.get("name") or base["name"])
    except RoutingError:
        return base
    parsed["id"] = profile_id
    parsed["name"] = entry.get("name") or base["name"]
    parsed["lan_bypass"] = base["lan_bypass"]
    return parsed


def builtin_yaml(profile_id=BUILTIN_DEFAULT):
    """A valid starting document for editing a built-in policy."""
    plan = builtin_plan(profile_id)
    if profile_id == BUILTIN_LAN:
        comment = "# Local names and addresses stay direct."
    else:
        comment = "# All traffic uses the selected server."
    rows = [comment, "rules:"]
    rows.extend("  - %s" % rule for rule in plan["rules"])
    return "\n".join(rows) + "\n"


def builtin_ids():
    return list(BUILTIN_IDS)


# ---------------------------------------------------------------------------
# Stored profiles
# ---------------------------------------------------------------------------


def _digest(value, length=10):
    return hashlib.sha256(str(value).encode("utf-8")).hexdigest()[:length]


def _profile_id(url, yaml, name):
    seed = url or ("%s|%s" % (name, _digest(yaml, 32)))
    return "route-" + _digest(seed, 12)


def _profiles(st):
    value = st.get("routing_profiles")
    if not isinstance(value, list):
        value = []
        st["routing_profiles"] = value
    clean = [item for item in value if isinstance(item, dict)]
    if len(clean) != len(value):
        st["routing_profiles"] = clean
        value = clean
    return value


def find(st, profile_id):
    wanted = str(profile_id or "")
    for profile in _profiles(st):
        if profile.get("id") == wanted:
            return profile
    return None


def editable(profile):
    return bool(profile) and profile.get("id") not in BUILTIN_IDS and profile.get("source") == "manual"


def public(profile):
    if not profile:
        return None
    source = profile.get("source") or "manual"
    auto_update = bool(profile.get("auto_update", source == "url"))
    interval = _int(profile.get("interval_hours"), 24 if source == "url" else 0, 0, 168)
    last_checked = _int(profile.get("last_checked"), 0, 0, 4102444800)
    next_check = 0
    if auto_update and interval > 0 and last_checked > 0:
        next_check = last_checked + interval * 3600
    return {
        "id": profile.get("id") or "",
        "name": profile.get("name") or "Mihomo routing",
        "source": source,
        "url": profile.get("url") or "",
        "updated_at": int(profile.get("updated_at") or 0),
        "auto_update": auto_update,
        "interval_hours": interval,
        "last_checked": last_checked,
        "next_check": next_check,
        "error": profile.get("error") or "",
        "editable": editable(profile),
    }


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


def status(st):
    selected_id = selected(st)
    profiles = [public(profile) for profile in _profiles(st)]
    active = None
    if selected_id not in BUILTIN_IDS:
        active = next((item for item in profiles if item["id"] == selected_id), None)
    error = ""
    if selected_id not in BUILTIN_IDS:
        try:
            plan_for(st, selected_id)
        except Exception as exc:
            # A stored profile can become invalid after a manual edit or a bad
            # download. Report it and keep the app usable with the built-in plan.
            error = "routing profile is invalid: %s" % exc
    if error:
        meta = st.get("meta") if isinstance(st.get("meta"), dict) else {}
        meta["routing_error"] = error[:400]
        st["meta"] = meta
    else:
        meta = st.get("meta") if isinstance(st.get("meta"), dict) else {}
        if meta.pop("routing_error", None) is not None:
            st["meta"] = meta
    builtin_names = {}
    builtin_custom = {}
    for profile_id in BUILTIN_IDS:
        builtin_names[profile_id] = builtin_name(st, profile_id)
        builtin_custom[profile_id] = builtin_customized(st, profile_id)
    return {
        "selected": selected_id,
        "builtins": builtin_ids(),
        "builtin_names": builtin_names,
        "builtin_customized": builtin_custom,
        "profiles": profiles,
        "active": active,
        "error": error or str(meta.get("routing_error") or ""),
    }


def plan_for(st, profile_id):
    profile_id = str(profile_id or "")
    if profile_id in BUILTIN_IDS:
        return builtin_plan(profile_id, st)
    profile = find(st, profile_id)
    if not profile:
        return builtin_plan()
    return parse_yaml(profile.get("yaml") or "", profile.get("name") or "Mihomo routing")


def plan(st):
    """Return the selected plan, falling back to Global on a broken profile.

    Connect, reconcile and every settings change render through this function;
    one invalid stored profile must not make the whole app unusable.
    """
    try:
        return plan_for(st, selected(st))
    except Exception as exc:
        meta = st.get("meta") if isinstance(st.get("meta"), dict) else {}
        meta["routing_error"] = ("routing profile is invalid: %s" % exc)[:400]
        st["meta"] = meta
        return builtin_plan()


def normalize_source(url):
    """Turn a GitHub file page into the raw URL that actually returns YAML.

    Users often copy the address bar (``github.com/.../blob/...``) instead of
    the raw link.  Fetching that page returns HTML, so accept it and rewrite it
    before the HTTPS checks and the download.
    """
    text = str(url or "").strip()
    try:
        parsed = urllib.parse.urlsplit(text)
    except ValueError:
        return text
    host = (parsed.hostname or "").lower()
    parts = [part for part in parsed.path.split("/") if part]
    if host in ("github.com", "www.github.com") and len(parts) >= 5:
        if parts[2] in ("blob", "raw"):
            owner, repo, ref = parts[0], parts[1], parts[3]
            rest = parts[4:]
            if rest:
                quoted = "/".join(
                    urllib.parse.quote(urllib.parse.unquote(part), safe="")
                    for part in rest
                )
                return "https://raw.githubusercontent.com/%s/%s/%s/%s" % (
                    urllib.parse.quote(urllib.parse.unquote(owner), safe=""),
                    urllib.parse.quote(urllib.parse.unquote(repo), safe=""),
                    urllib.parse.quote(urllib.parse.unquote(ref), safe=""),
                    quoted,
                )
    if host == "raw.githubusercontent.com" and len(parts) >= 4:
        # raw URLs for the same file exist with and without refs/heads.  Treat
        # them as one source so adding a blob page cannot create a duplicate.
        if parts[2] == "refs" and parts[3] == "heads":
            tail = "/".join(parts[4:])
            if tail:
                return "https://raw.githubusercontent.com/%s/%s/%s" % (
                    parts[0], parts[1], tail
                )
    return text


def _name_from_url(url):
    try:
        parsed = urllib.parse.urlsplit(url)
        path = parsed.path
    except ValueError:
        parsed = None
        path = ""
    parts = [part for part in path.split("/") if part]
    if not parts:
        return "Mihomo routing"
    stem = parts[-1]
    if "." in stem:
        stem = stem.rsplit(".", 1)[0]
    host = (parsed.hostname or "").lower() if parsed else ""
    if host == "raw.githubusercontent.com" and len(parts) >= 2:
        # owner/repository/refs/heads/branch/dir/file.yaml -> repository/file
        name = "%s/%s" % (parts[1], stem)
    else:
        parent = parts[-2] if len(parts) > 1 else ""
        name = "%s/%s" % (parent, stem) if parent and parent.lower() not in ("main", "master") else stem
    return name[:80] or "Mihomo routing"


def _store_profile(st, parsed, name, source, url, etag="", last_modified=""):
    profile_id = _profile_id(url, parsed.get("yaml") or "", name)
    existing = find(st, profile_id)
    if existing is None and url:
        existing = next(
            (
                item
                for item in _profiles(st)
                if item.get("url")
                and normalize_source(item.get("url")) == normalize_source(url)
            ),
            None,
        )
    if existing is None and not url:
        existing = next(
            (
                item
                for item in _profiles(st)
                if item.get("name") == name and item.get("source") == "manual"
            ),
            None,
        )
    now = int(time.time())
    created = existing is None
    if existing is None:
        if len(_profiles(st)) >= MAX_STORED_PROFILES:
            raise RoutingError("too many routing profiles")
        existing = {
            "id": profile_id,
            "name": name,
            "source": source,
            "url": url,
            "yaml": "",
            "sha256": "",
            "etag": "",
            "last_modified": "",
            "updated_at": 0,
            "last_checked": 0,
            "auto_update": source == "url",
            "interval_hours": 24 if source == "url" else 0,
            "error": "",
        }
        _profiles(st).append(existing)
    before = (existing.get("yaml"), existing.get("name"))
    existing.update(
        {
            "name": name or existing.get("name") or "Mihomo routing",
            "source": source,
            "url": url or existing.get("url") or "",
            "yaml": parsed.get("yaml") or "",
            "sha256": hashlib.sha256((parsed.get("yaml") or "").encode("utf-8")).hexdigest(),
            "etag": etag or "",
            "last_modified": last_modified or "",
            "error": "",
        }
    )
    if created or before != (existing.get("yaml"), existing.get("name")):
        existing["updated_at"] = now
    return existing, created or before != (existing.get("yaml"), existing.get("name"))


def _fetch_yaml(url, etag="", last_modified=""):
    from . import subscription

    checked = _https_url(url)
    try:
        body, headers, final = subscription.fetch(
            checked,
            timeout=20,
            attempts=1,
            etag=etag,
            last_modified=last_modified,
        )
    except Exception as exc:
        raise RoutingError("routing download failed: %s" % exc) from exc
    if body is None:
        return None, headers or {}, final or checked
    try:
        final_url = _https_url(final or checked)
    except RoutingError as exc:
        raise RoutingError("routing download redirected to an unsafe url") from exc
    if len(body.encode("utf-8", errors="replace")) > MAX_YAML_BYTES:
        raise RoutingError("routing yaml is too large")
    return body, headers or {}, final_url


def import_value(st, value, name=""):
    text = str(value or "").strip()
    if not text:
        raise RoutingError("routing profile is empty")
    if text.startswith(("http://", "https://")) and "\n" not in text:
        url = _https_url(normalize_source(text))
        body, headers, _final = _fetch_yaml(url)
        if body is None:
            raise RoutingError("routing source returned no content")
        existing = next(
            (
                item
                for item in _profiles(st)
                if item.get("url")
                and normalize_source(item.get("url")) == url
            ),
            None,
        )
        # Re-importing the same source must not overwrite a name the user has
        # already chosen; only an explicit --name does that.
        profile_name = (
            str(name or "").strip()
            or str((existing or {}).get("name") or "").strip()
            or _name_from_url(url)
        )
        parsed = parse_yaml(body, profile_name)
        parsed["yaml"] = _text(body)
        return _store_profile(
            st,
            parsed,
            profile_name,
            "url",
            url,
            str(headers.get("etag") or ""),
            str(headers.get("last-modified") or ""),
        )
    parsed = parse_yaml(text, name or "Mihomo routing")
    parsed["yaml"] = _text(text)
    return _store_profile(st, parsed, name or "Mihomo routing", "manual", "")


def _update_builtin(st, profile_id, value, name=None):
    current_name = (str(name or "").strip()
                    or builtin_name(st, profile_id)
                    or BUILTIN_NAMES[profile_id])
    parsed = parse_yaml(value, current_name)
    yaml = _text(value)
    parsed["yaml"] = yaml
    entries = _builtin_entries(st)
    before = entries.get(profile_id) if isinstance(entries.get(profile_id), dict) else {}
    changed = before.get("yaml") != yaml or before.get("name") != parsed["name"]
    now = int(time.time())
    entry = {
        "name": parsed["name"],
        "yaml": yaml,
        "updated_at": now if changed or not before else int(before.get("updated_at") or 0),
    }
    entries[profile_id] = entry
    return {
        "id": profile_id,
        "name": parsed["name"],
        "source": "builtin",
        "url": "",
        "updated_at": entry["updated_at"],
        "error": "",
        "editable": True,
    }, changed


def rename(st, profile_id, name):
    """Change only the display name; the source and YAML stay untouched."""
    profile_id = str(profile_id or "")
    if profile_id in BUILTIN_IDS:
        raise RoutingError("built-in routing is renamed while editing it")
    profile = find(st, profile_id)
    if profile is None:
        raise RoutingError("unknown routing profile")
    clean = " ".join(str(name or "").split())[:120]
    if not clean:
        raise RoutingError("routing profile name is empty")
    if profile.get("name") == clean:
        return profile, False
    profile["name"] = clean
    return profile, True


def update(st, profile_id, value, name=None):
    profile_id = str(profile_id or "")
    if profile_id in BUILTIN_IDS:
        return _update_builtin(st, profile_id, value, name)
    profile = find(st, profile_id)
    if profile is None:
        raise RoutingError("unknown routing profile")
    if not editable(profile):
        raise RoutingError("routing profile is managed")
    parsed = parse_yaml(value, name or profile.get("name") or "Mihomo routing")
    parsed["yaml"] = _text(value)
    changed = profile.get("yaml") != parsed["yaml"] or profile.get("name") != parsed["name"]
    profile["name"] = parsed["name"]
    profile["yaml"] = parsed["yaml"]
    profile["sha256"] = hashlib.sha256(parsed["yaml"].encode("utf-8")).hexdigest()
    profile["error"] = ""
    if changed:
        profile["updated_at"] = int(time.time())
    return profile, changed


def reset_builtin(st, profile_id):
    if profile_id not in BUILTIN_IDS:
        raise RoutingError("unknown routing profile")
    entries = _builtin_entries(st)
    return entries.pop(profile_id, None) is not None


def set_options(st, profile_id, options):
    """Update the background-check settings of a URL-backed routing profile."""
    profile_id = str(profile_id or "")
    if profile_id in BUILTIN_IDS:
        raise RoutingError("built-in routing cannot auto-update")
    profile = find(st, profile_id)
    if profile is None:
        raise RoutingError("unknown routing profile")
    if profile.get("source") != "url" or not profile.get("url"):
        raise RoutingError("routing profile has no update url")
    options = options if isinstance(options, dict) else {}
    changed = False
    if "auto_update" in options:
        value = bool(options.get("auto_update"))
        if profile.get("auto_update") != value:
            profile["auto_update"] = value
            changed = True
    if "interval_hours" in options:
        try:
            hours = int(options.get("interval_hours"))
        except (TypeError, ValueError):
            raise RoutingError("routing update interval is invalid")
        hours = max(1, min(168, hours))
        if profile.get("interval_hours") != hours:
            profile["interval_hours"] = hours
            changed = True
    if profile.get("auto_update") and int(profile.get("interval_hours") or 0) <= 0:
        profile["interval_hours"] = 24
        changed = True
    return profile, changed


def refresh(st, profile_id, now=None):
    now = int(time.time() if now is None else now)
    profile = find(st, profile_id)
    if profile is None:
        raise RoutingError("unknown routing profile")
    url = profile.get("url") or ""
    if not url:
        raise RoutingError("routing profile has no update url")
    body, headers, _final = _fetch_yaml(
        url,
        str(profile.get("etag") or ""),
        str(profile.get("last_modified") or ""),
    )
    if body is None:
        profile["last_checked"] = now
        profile["error"] = ""
        return profile, False
    parsed = parse_yaml(body, profile.get("name") or _name_from_url(url))
    parsed["yaml"] = _text(body)
    record, changed = _store_profile(
        st,
        parsed,
        profile.get("name") or _name_from_url(url),
        "url",
        url,
        str(headers.get("etag") or ""),
        str(headers.get("last-modified") or ""),
    )
    record["last_checked"] = now
    record["error"] = ""
    return record, changed


def refresh_due(st, now=None, force=False):
    """Check URL routing profiles whose interval has elapsed.

    Only the stored document is updated here; the caller decides whether the
    selected profile needs a config reload.  A failed download keeps
    ``last_checked`` unchanged, so the next periodic poll retries it.
    """
    now = int(time.time() if now is None else now)
    due = []
    for profile in _profiles(st):
        if profile.get("source") != "url" or not profile.get("url"):
            continue
        if not profile.get("auto_update"):
            continue
        interval = _int(profile.get("interval_hours"), 24, 1, 168)
        if interval <= 0:
            continue
        checked = _int(profile.get("last_checked"), 0, 0, 4102444800)
        if force or checked <= 0 or now - checked >= interval * 3600:
            due.append(profile)
    checked_ids = []
    updated_ids = []
    failed = []
    for profile in due:
        url = str(profile.get("url") or "")
        try:
            body, headers, _final = _fetch_yaml(
                url,
                str(profile.get("etag") or ""),
                str(profile.get("last_modified") or ""),
            )
            if body is None:
                profile["last_checked"] = now
                profile["error"] = ""
                checked_ids.append(str(profile.get("id") or ""))
                continue
            parsed = parse_yaml(body, profile.get("name") or _name_from_url(url))
            parsed["yaml"] = _text(body)
        except RoutingError as exc:
            profile["error"] = str(exc)[:400]
            failed.append({"id": str(profile.get("id") or ""), "error": str(exc)[:400]})
            continue
        record, changed = _store_profile(
            st,
            parsed,
            profile.get("name") or _name_from_url(url),
            "url",
            url,
            str(headers.get("etag") or ""),
            str(headers.get("last-modified") or ""),
        )
        record["last_checked"] = now
        record["error"] = ""
        checked_ids.append(str(record.get("id") or ""))
        if changed:
            updated_ids.append(str(record.get("id") or ""))
    return {"checked": checked_ids, "updated": updated_ids, "failed": failed}


def remove(st, profile_id):
    profile = find(st, profile_id)
    if profile is None:
        return False
    was_selected = selected(st) == profile_id
    _profiles(st).remove(profile)
    if was_selected:
        settings = st.get("settings")
        if not isinstance(settings, dict):
            settings = {}
            st["settings"] = settings
        settings["routing"] = BUILTIN_DEFAULT
    return True


def describe(profile_id, st=None):
    if profile_id in BUILTIN_IDS:
        if st is not None and builtin_name(st, profile_id):
            return builtin_name(st, profile_id)
        return builtin_plan(profile_id)["name"]
    if st is not None:
        profile = find(st, profile_id)
        if profile:
            return profile.get("name") or "Mihomo routing"
    return "Mihomo routing"


def _cache_file(path):
    name = str(path or "").replace("\\", "/").rsplit("/", 1)[-1]
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,120}", name):
        return None
    return paths.runtime_dir() / "ruleset" / name


def ruleset_summary(plan_value, now=None):
    now = int(time.time() if now is None else now)
    providers = []
    updated_at = 0
    next_update = 0
    cached = 0
    for meta in (plan_value or {}).get("provider_meta") or []:
        if not isinstance(meta, dict):
            continue
        item = dict(meta)
        target = _cache_file(item.get("path"))
        item["cached"] = False
        item["size"] = 0
        item["updated_at"] = 0
        item["next_update"] = 0
        item["stale"] = False
        if target is not None:
            try:
                stat = target.stat()
            except OSError:
                pass
            else:
                item["cached"] = True
                item["size"] = int(stat.st_size)
                item["updated_at"] = int(stat.st_mtime)
                cached += 1
                updated_at = max(updated_at, int(stat.st_mtime))
                interval = _int(
                    item.get("interval"),
                    86400,
                    MIN_PROVIDER_INTERVAL,
                    MAX_PROVIDER_INTERVAL,
                )
                item["next_update"] = int(stat.st_mtime) + interval
                item["stale"] = now > item["next_update"]
                if next_update == 0 or item["next_update"] < next_update:
                    next_update = item["next_update"]
        providers.append(item)
    return {
        "sets": len(providers),
        "cached": cached,
        "missing": max(0, len(providers) - cached),
        "updated_at": updated_at,
        "next_update": next_update,
        "providers": providers,
        "warnings": [],
    }


# ---------------------------------------------------------------------------
# State migration
# ---------------------------------------------------------------------------


def _clean_builtin_entries(st):
    raw = st.get("routing_builtin")
    changed = not isinstance(raw, dict)
    if not isinstance(raw, dict):
        raw = {}
    clean = {}
    for profile_id in BUILTIN_IDS:
        item = raw.get(profile_id)
        if item is None:
            continue
        if not isinstance(item, dict):
            changed = True
            continue
        name = str(item.get("name") or "").strip()[:120]
        yaml = item.get("yaml")
        if not isinstance(yaml, str) or not yaml.strip():
            changed = True
            continue
        try:
            parsed = parse_yaml(yaml, name or BUILTIN_NAMES[profile_id])
        except RoutingError:
            changed = True
            continue
        clean_item = {
            "name": name or parsed["name"],
            "yaml": yaml,
            "updated_at": _int(item.get("updated_at"), 0, 0, 4102444800),
        }
        clean[profile_id] = clean_item
        if clean_item != item:
            changed = True
    if set(clean) != set(raw):
        changed = True
    return clean, changed


def needs_normalize(st):
    if not isinstance(st, dict):
        return False
    try:
        version = int(st.get("version") or 1)
    except (TypeError, ValueError):
        version = 1
    if version < 8:
        return True
    settings = st.get("settings") if isinstance(st.get("settings"), dict) else {}
    if "routing_switch" in settings or "routing_suggestion" in settings:
        return True
    value = settings.get("routing")
    if value == "builtin:direct":
        return True
    profiles = st.get("routing_profiles")
    if not isinstance(profiles, list):
        return True
    if any(not isinstance(item, dict) or not item.get("yaml") for item in profiles):
        return True
    for item in profiles:
        if not isinstance(item.get("auto_update"), bool):
            return True
        if not isinstance(item.get("interval_hours"), int):
            return True
        if not isinstance(item.get("last_checked"), int):
            return True
    if value and value not in BUILTIN_IDS and not find(st, value):
        return True
    if not value:
        return True
    _clean, changed = _clean_builtin_entries(st)
    return changed


def normalize_state(st):
    changed = False
    try:
        version = int(st.get("version") or 1)
    except (TypeError, ValueError):
        version = 1
    if version < 8:
        st["version"] = 8
        changed = True
    settings = st.get("settings")
    if not isinstance(settings, dict):
        settings = {}
        st["settings"] = settings
        changed = True
    for key in ("routing_switch", "routing_suggestion"):
        if key in settings:
            settings.pop(key, None)
            changed = True
    profiles = st.get("routing_profiles")
    if not isinstance(profiles, list):
        profiles = []
        st["routing_profiles"] = profiles
        changed = True
    clean = []
    for item in profiles:
        if not isinstance(item, dict):
            changed = True
            continue
        profile_id = str(item.get("id") or "")
        yaml = item.get("yaml")
        if not re.fullmatch(r"route-[a-f0-9]{12}", profile_id) or not isinstance(yaml, str) or not yaml.strip():
            changed = True
            continue
        source = str(item.get("source") or "manual")
        if source not in ("manual", "url"):
            changed = True
            source = "manual"
        url = str(item.get("url") or "")
        if source == "url" and not url:
            changed = True
            source = "manual"
        auto_update = item.get("auto_update")
        if not isinstance(auto_update, bool):
            auto_update = source == "url"
            changed = True
        interval = _int(
            item.get("interval_hours"),
            24 if source == "url" else 0,
            0,
            168,
        )
        if source == "url" and interval <= 0:
            interval = 24
        if item.get("interval_hours") != interval:
            changed = True
        last_checked = _int(item.get("last_checked"), 0, 0, 4102444800)
        if item.get("last_checked") != last_checked:
            changed = True
        clean.append(
            {
                "id": profile_id,
                "name": str(item.get("name") or "Mihomo routing")[:120],
                "source": source,
                "url": url[:MAX_URL_LENGTH],
                "yaml": str(yaml)[:MAX_YAML_BYTES],
                "sha256": str(item.get("sha256") or "")[:64],
                "etag": str(item.get("etag") or "")[:512],
                "last_modified": str(item.get("last_modified") or "")[:128],
                "updated_at": _int(item.get("updated_at"), 0, 0, 4102444800),
                "last_checked": last_checked,
                "auto_update": auto_update,
                "interval_hours": interval,
                "error": str(item.get("error") or "")[:400],
            }
        )
    if clean != profiles:
        st["routing_profiles"] = clean
        changed = True
    builtins, builtins_changed = _clean_builtin_entries(st)
    if builtins_changed:
        st["routing_builtin"] = builtins
        changed = True
    value = str(settings.get("routing") or "")
    if value == "builtin:direct":
        settings["routing"] = BUILTIN_LAN
        changed = True
    elif not value:
        settings["routing"] = BUILTIN_DEFAULT
        changed = True
    elif value not in BUILTIN_IDS and not find(st, value):
        settings["routing"] = BUILTIN_DEFAULT
        changed = True
    return changed
