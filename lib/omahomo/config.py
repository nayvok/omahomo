import json
import os
import re
import tempfile
from pathlib import Path

from . import dns as dns_config
from . import paths, routing
from .util import atomic_write, run, tail

TOP_KEY = re.compile(r"^([A-Za-z][A-Za-z0-9_-]*):(.*)$")
MAX_PROXIES = 2000
MAX_PROXY_NAME = 256
RESERVED_PROXY_NAMES = {"PROXY", "AUTO", "DIRECT", "REJECT", "PASS", "COMPATIBLE", "GLOBAL"}

LAN_EXCLUDE = [
    "10.0.0.0/8",
    "100.64.0.0/10",
    "172.16.0.0/12",
    "192.168.0.0/16",
]

ALWAYS_EXCLUDE = [
    "127.0.0.0/8",
    "169.254.0.0/16",
    "224.0.0.0/3",
    "::1/128",
    "fc00::/7",
    "fe80::/10",
    "ff00::/8",
]

ROUTE_EXCLUDE = LAN_EXCLUDE + ALWAYS_EXCLUDE

SNIFF_SKIP = ROUTE_EXCLUDE + ["198.18.0.0/15"]


def split_blocks(text):
    blocks = {}
    current = None
    body = str(text or "").lstrip("\ufeff")
    for line in body.replace("\r\n", "\n").split("\n"):
        match = TOP_KEY.match(line)
        if match:
            current = match.group(1)
            blocks[current] = [line]
        elif current is not None:
            blocks[current].append(line)
    return {key: "\n".join(value).rstrip() + "\n" for key, value in blocks.items()}


def detect_format(text):
    body = str(text or "").lstrip("\ufeff").lstrip()
    if not body:
        return "empty"
    # A profile may legitimately contain only a proxies block.  Providers do
    # this, and the managed renderer can still build a complete config from
    # it.  Requiring mixed-port/proxy-groups/rules here rejected those files.
    if re.search(r"^proxies:", body, re.MULTILINE):
        return "clash"
    if re.search(
        r"^(?:vless|vmess|trojan|ss|hysteria2|hy2|tuic)://", body, re.MULTILINE | re.IGNORECASE
    ):
        return "links"
    if re.search(r"^[A-Za-z0-9+/=_\-\s]{80,}$", body) and len(body) < 4 * 1024 * 1024:
        import base64

        try:
            compact = "".join(body.split()).replace("-", "+").replace("_", "/")
            compact += "=" * (-len(compact) % 4)
            decoded = base64.b64decode(compact, validate=False).decode("utf-8", errors="replace")
            if "://" in decoded:
                return "links"
        except Exception:
            pass
    if body.startswith("{") or body.startswith("["):
        return "json"
    return "unknown"


def unquote_yaml(value):
    value = value.strip()
    if value.startswith('"'):
        # Only the quoted scalar matters; a YAML comment may follow it.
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
        index = 1
        result = []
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
    # An unquoted scalar ends at a whitespace-prefixed comment.
    for index, char in enumerate(value):
        if char == "#" and (index == 0 or value[index - 1].isspace()):
            value = value[:index].rstrip()
            break
    return value


def proxy_names(source):
    block = split_blocks(source).get("proxies", "")
    names = []
    for line in block.splitlines():
        match = re.match(r"^\s*-\s+name:\s*(.+)$", line)
        if match:
            names.append(unquote_yaml(match.group(1)))
    if names:
        return names
    # Flow-style YAML (``proxies: [{name: "A", ...}]``) is valid mihomo input
    # but has no list lines to scan.
    for match in re.finditer(
        r"(?:^|[{,])\s*name:\s*(\"(?:[^\"\\]|\\.)*\"|'(?:[^']|'')*'|[^,}\]]+)",
        block,
    ):
        value = unquote_yaml(match.group(1).strip())
        if value:
            names.append(value)
    return names


def _unique_proxy_name(name, used):
    """Return a mihomo-safe replacement for a reserved or duplicate name."""
    base = " ".join(str(name or "").split()) or "node"
    base = base[: MAX_PROXY_NAME - 16].rstrip() or "node"
    number = 1
    while number < 10000:
        candidate = "%s (%d)" % (base, number)
        if (
            candidate not in used
            and candidate not in RESERVED_PROXY_NAMES
            and len(candidate) <= MAX_PROXY_NAME
        ):
            return candidate
        number += 1
    raise ValueError("profile has no usable server name")


def _proxy_block_span(lines):
    start = None
    for index, line in enumerate(lines):
        match = TOP_KEY.match(line)
        if not match:
            continue
        if start is None:
            if match.group(1) == "proxies":
                start = index
        else:
            return start, index
    return (start, len(lines)) if start is not None else (None, None)


def _rewrite_proxy_block(lines, start, end, replacements):
    """Rewrite proxy name scalars, preserving everything else in the block."""
    name_line = re.compile(r"^(\s*-\s+name:\s*)(.*?)\s*$")
    line_indexes = [
        index
        for index in range(start, end)
        if name_line.match(lines[index])
    ]
    if len(line_indexes) == len(replacements):
        for position, line_index in enumerate(line_indexes):
            replacement = replacements[position]
            if replacement is None:
                continue
            prefix = name_line.match(lines[line_index]).group(1)
            lines[line_index] = prefix + json.dumps(replacement, ensure_ascii=False)
        return lines

    # Flow-style proxies have no list lines. Rewrite each ``name:`` scalar in
    # source order; leave entries that do not need a new name untouched.
    block = "\n".join(lines[start:end])
    pattern = re.compile(
        r"((?:^|[{,])\s*name:\s*)"
        r"(\"(?:[^\"\\]|\\.)*\"|'(?:[^']|'')*'|[^,}\]\n]+)"
    )
    position = 0

    def replace(match):
        nonlocal position
        if position >= len(replacements):
            return match.group(0)
        replacement = replacements[position]
        position += 1
        if replacement is None:
            return match.group(0)
        return match.group(1) + json.dumps(replacement, ensure_ascii=False)

    rewritten = pattern.sub(replace, block)
    if position != len(replacements):
        return None
    return lines[:start] + rewritten.split("\n") + lines[end:]


def sanitize_proxy_names(source):
    """Rename reserved or duplicate proxy names instead of rejecting a profile.

    mihomo rejects a proxy called ``DIRECT``/``PROXY``/``AUTO`` (and the other
    built-in outbounds) with "duplicate name". Subscriptions occasionally ship
    such entries even though the rest of the profile is usable. Renaming only
    the proxy entry keeps the profile importable; provider groups and rules
    that named the built-in keep pointing at the built-in, and the renamed node
    remains available in managed mode.
    """
    text = str(source or "")
    names = proxy_names(text)
    if not names:
        return text, {}

    used = set(names)
    seen = set()
    replacements = []
    for name in names:
        if name not in RESERVED_PROXY_NAMES and name not in seen:
            seen.add(name)
            replacements.append(None)
            continue
        candidate = _unique_proxy_name(name, used)
        used.add(candidate)
        seen.add(candidate)
        replacements.append(candidate)

    if not any(replacements):
        return text, {}

    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    start, end = _proxy_block_span(lines)
    if start is None:
        return text, {}
    rewritten = _rewrite_proxy_block(lines, start, end, replacements)
    if rewritten is None:
        return text, {}
    renamed = {
        old: new
        for old, new in zip(names, replacements)
        if new is not None and old != new
    }
    return "\n".join(rewritten), renamed


def count_proxies(source):
    return len(proxy_names(source))


def proxy_summaries(source):
    """Return protocol metadata for each proxy in a Clash/Mihomo YAML source.

    The helper only needs a compact display line, so this reads the ``proxies``
    block line by line instead of parsing the whole YAML document. Unknown or
    flow-style entries simply get no metadata.
    """
    block = split_blocks(source).get("proxies", "")
    result = {}
    current = None
    for line in block.splitlines():
        match = re.match(r"^\s{2,8}-\s+name:\s*(.+)$", line)
        if match:
            name = unquote_yaml(match.group(1))
            current = {"type": "", "network": "", "tls": False, "reality": False}
            result[name] = current
            continue
        if current is None:
            continue
        match = re.match(r"^\s{4,12}([A-Za-z0-9_-]+):\s*(.*)$", line)
        if not match:
            continue
        key, value = match.group(1), match.group(2).strip()
        if key == "type":
            current["type"] = unquote_yaml(value).lower()
        elif key == "network":
            current["network"] = unquote_yaml(value).lower()
        elif key == "tls":
            current["tls"] = value.lower() in ("true", "yes", "on", "1")
        elif key == "reality-opts":
            current["reality"] = True
    return result


# ---------------------------------------------------------------------------
# Native (provider YAML) composition
#
# A subscription is allowed to carry its own proxy groups, route rules and DNS.
# We keep those blocks verbatim and only replace the keys that own Omahomo's
# control surface.  This is deliberately block-level rather than a YAML parse:
# the provider's formatting, comments and anchors stay intact, and mihomo
# remains the validator.
# ---------------------------------------------------------------------------

NATIVE_ORDER = [
    "mixed-port",
    "port",
    "socks-port",
    "redir-port",
    "tproxy-port",
    "allow-lan",
    "bind-address",
    "mode",
    "log-level",
    "ipv6",
    "unified-delay",
    "tcp-concurrent",
    "find-process-mode",
    "external-controller-unix",
    "secret",
    "profile",
    "tun",
    "dns",
    "sniffer",
    "hosts",
    "proxy-groups",
    "rule-providers",
    "rules",
    "proxies",
]

NATIVE_DROP = {
    "external-controller",
    "external-controller-tls",
    "external-controller-pipe",
    "external-controller-cors",
    "external-controller-routing-mark",
    "external-ui",
    "external-ui-name",
    "external-ui-url",
    "external-doh-server",
    "listeners",
    "tunnels",
    "authentication",
    "skip-auth-prefixes",
    "tls",
    "proxy-providers",
}

SNIFFER_BLOCK = (
    "sniffer:\n"
    "  enable: true\n"
    "  override-destination: false\n"
    "  parse-pure-ip: true\n"
    "  sniff:\n"
    "    HTTP:\n"
    "      ports:\n"
    "        - 80\n"
    "        - 8080-8880\n"
    "    TLS:\n"
    "      ports:\n"
    "        - 443\n"
    "        - 8443\n"
    "  skip-dst-address:\n"
    + "".join("    - %s\n" % item for item in SNIFF_SKIP)
)

AUTO_GROUP_BLOCK = (
    "  - name: AUTO\n"
    "    type: url-test\n"
    "    include-all-proxies: true\n"
    "    url: https://www.gstatic.com/generate_204\n"
    "    interval: 300\n"
    "    tolerance: 50\n"
)


def has_proxy_providers(source):
    return "proxy-providers" in split_blocks(source)


def group_entries(source):
    """Return the provider's proxy-groups in source order.

    Only the fields the panel needs are parsed: name, type and the line span
    of the group inside the block.  The block itself is never re-serialised.
    """
    block = split_blocks(source).get("proxy-groups", "")
    lines = block.splitlines()
    starts = [
        index
        for index, line in enumerate(lines)
        if re.match(r"^  - name:\s*", line)
    ]
    entries = []
    for position, start in enumerate(starts):
        end = starts[position + 1] if position + 1 < len(starts) else len(lines)
        name = ""
        group_type = ""
        for line in lines[start:end]:
            match = re.match(r"^  - name:\s*(.+?)\s*$", line)
            if match:
                name = unquote_yaml(match.group(1))
                continue
            match = re.match(r"^    type:\s*(.+?)\s*$", line)
            if match:
                group_type = unquote_yaml(match.group(1))
        if name:
            entries.append(
                {
                    "name": name,
                    "type": group_type or "select",
                    "start": start,
                    "end": end,
                }
            )
    return entries


def group_names(source):
    return [entry["name"] for entry in group_entries(source)]


def last_match_target(source):
    block = split_blocks(source).get("rules", "")
    target = ""
    for line in block.splitlines():
        match = re.match(r"^\s*-\s*MATCH\s*,\s*(.+?)\s*$", line)
        if match:
            target = unquote_yaml(match.group(1))
    return target


PROVIDER_RULE_KEYS = ("proxy-groups", "rules", "rule-providers")


def has_provider_rules(source):
    """Whether a YAML carries its own proxy groups, rules or rule sets.

    DNS, hosts and the sniffer are not routing.  A profile that only has a
    ``dns:`` block is managed; otherwise it would be labelled "rules from
    YAML" without carrying any rules at all.
    """
    blocks = split_blocks(source)
    return any(key in blocks for key in PROVIDER_RULE_KEYS)


def effective_config_mode(profile, source):
    """Return ``native`` only when the profile can actually own its routing."""
    if not profile or str(profile.get("config_mode") or "managed") != "native":
        return "managed"
    source = str(source or "")
    if not source or has_proxy_providers(source) or not has_provider_rules(source):
        return "managed"
    if not proxy_names(source):
        return "managed"
    return "native"


def dns_block(source):
    """Return the raw ``dns:`` block of a profile, or an empty string."""
    block = split_blocks(source).get("dns", "")
    return block if block.strip() and block.strip() != "dns:" else ""


def has_dns(source):
    return dns_config.usable_block(dns_block(source))


def _generated_groups(names):
    rows = "".join("      - %s\n" % _quote(name) for name in names)
    return (
        "proxy-groups:\n"
        "  - name: PROXY\n"
        "    type: select\n"
        "    proxies:\n"
        "      - AUTO\n"
        + rows
        + AUTO_GROUP_BLOCK
    )


def _inject_auto(block, main_name):
    """Add an AUTO group and make it the first member of the main selector.

    Many providers ship a single select group and no latency group.  The panel
    has always offered Auto, and dropping it in native mode would be a visible
    regression, so native composition adds exactly one app-owned group.
    """
    entries = []
    lines = block.splitlines()
    starts = [
        index
        for index, line in enumerate(lines)
        if re.match(r"^  - name:\s*", line)
    ]
    for position, start in enumerate(starts):
        end = starts[position + 1] if position + 1 < len(starts) else len(lines)
        name = ""
        group_type = ""
        for line in lines[start:end]:
            match = re.match(r"^  - name:\s*(.+?)\s*$", line)
            if match:
                name = unquote_yaml(match.group(1))
                continue
            match = re.match(r"^    type:\s*(.+?)\s*$", line)
            if match:
                group_type = unquote_yaml(match.group(1))
        if name:
            entries.append(
                {"name": name, "type": group_type, "start": start, "end": end}
            )

    if any(entry["name"] == "AUTO" for entry in entries):
        return block

    main = next((entry for entry in entries if entry["name"] == main_name), None)
    if not main or main["type"] != "select":
        main = next(
            (entry for entry in entries if entry["type"] == "select"), None
        )
    if not main:
        return block

    start, end = main["start"], main["end"]
    group_lines = lines[start:end]
    inserted = False
    for offset, line in enumerate(group_lines):
        if re.match(r"^    proxies:\s*$", line):
            group_lines.insert(offset + 1, "      - AUTO")
            inserted = True
            break
        match = re.match(r"^    proxies:\s*\[(.*)\]\s*$", line)
        if match:
            values = [item.strip() for item in match.group(1).split(",") if item.strip()]
            values.insert(0, "AUTO")
            group_lines[offset] = "    proxies: [%s]" % ", ".join(values)
            inserted = True
            break
    if not inserted:
        group_lines.extend(["    proxies:", "      - AUTO"])
    lines[start:end] = group_lines

    lines.extend(AUTO_GROUP_BLOCK.rstrip("\n").splitlines())
    return "\n".join(lines).rstrip() + "\n"


def _force_dns_enabled(block):
    lines = block.splitlines()
    if not lines or lines[0].strip() != "dns:":
        return ""
    key_indent = None
    for line in lines[1:]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or ":" not in stripped:
            continue
        indent = len(line) - len(line.lstrip(" "))
        if indent > 0:
            key_indent = indent
            break
    if key_indent is None:
        return "dns:\n  enable: true\n"
    prefix = " " * key_indent
    output = []
    seen = False
    skip_listen = False
    for line in lines:
        if skip_listen:
            if not line.strip() or len(line) - len(line.lstrip(" ")) > key_indent:
                continue
            skip_listen = False
        if re.match(r"^%slisten\s*:" % prefix, line):
            skip_listen = True
            continue
        if re.match(r"^%senable\s*:" % prefix, line):
            output.append(prefix + "enable: true")
            seen = True
        else:
            output.append(line)
    if not seen:
        output.insert(1, prefix + "enable: true")
    return "\n".join(output).rstrip() + "\n"


def _tun_block(settings, lan_bypass=False, dns_enabled=True):
    settings = settings if isinstance(settings, dict) else {}
    exclude = LAN_EXCLUDE + ALWAYS_EXCLUDE if lan_bypass else ALWAYS_EXCLUDE
    stack = str(settings.get("tun_stack") or "gvisor").strip().lower()
    if stack not in ("gvisor", "mixed", "system", "mips"):
        stack = "gvisor"
    try:
        mtu = int(settings.get("tun_mtu") or 1500)
    except (TypeError, ValueError):
        mtu = 1500
    mtu = max(1280, min(9000, mtu))
    strict = settings.get("tun_strict_route", True)
    strict = bool(strict) if isinstance(strict, (bool, int)) else True
    lines = [
        "tun:\n",
        "  enable: false\n",
        "  stack: %s\n" % stack,
        "  device: Meta\n",
        "  mtu: %d\n" % mtu,
        "  auto-route: true\n",
        "  auto-detect-interface: true\n",
        "  strict-route: %s\n" % ("true" if strict else "false"),
    ]
    if dns_enabled:
        # With dns.enable=false the core has no DNS listener; leaving the
        # hijack in place sends every query to a closed socket.
        lines.extend(["  dns-hijack:\n", "    - any:53\n"])
    lines.append("  route-exclude-address:\n")
    lines.extend("    - %s\n" % item for item in exclude)
    return "".join(lines)


def compose_native(source, secret, socket_path, settings=None, profile=None):
    """Render a provider YAML into a safe runtime config.

    Provider-owned blocks are kept verbatim.  Only Omahomo's control surface
    (ports, controller, TUN, mode, DNS toggle) is replaced.
    """
    source, _ = sanitize_proxy_names(source)
    settings = settings if isinstance(settings, dict) else {}
    blocks = split_blocks(source)
    if "proxy-providers" in blocks:
        raise ValueError("profile uses proxy-providers; native mode is unavailable")
    if not blocks.get("proxies"):
        raise ValueError("profile has no proxies block")
    names = validate_proxy_names(proxy_names(source))
    if not names:
        raise ValueError("profile has no proxies")
    profile_dns = dns_block(source)
    if profile_dns and not dns_config.usable_block(profile_dns):
        profile_dns = ""
    dns_value = dns_config.normalize(settings.get("dns"), settings.get("use_provider_dns"))
    dns_mode, _ = dns_config.resolve_mode(dns_value["mode"], bool(profile_dns))
    dns_enabled = dns_mode != "system"

    for key in NATIVE_DROP:
        blocks.pop(key, None)

    blocks["mixed-port"] = "mixed-port: 0\n"
    blocks["port"] = "port: 0\n"
    blocks["socks-port"] = "socks-port: 0\n"
    blocks["redir-port"] = "redir-port: 0\n"
    blocks["tproxy-port"] = "tproxy-port: 0\n"
    blocks["allow-lan"] = "allow-lan: false\n"
    blocks["bind-address"] = "bind-address: 127.0.0.1\n"
    blocks["mode"] = "mode: rule\n"
    blocks["log-level"] = "log-level: warning\n"
    blocks["ipv6"] = "ipv6: %s\n" % ("true" if settings.get("ipv6", True) else "false")
    blocks["unified-delay"] = "unified-delay: true\n"
    blocks["tcp-concurrent"] = "tcp-concurrent: true\n"
    blocks["find-process-mode"] = "find-process-mode: strict\n"
    blocks["external-controller-unix"] = "external-controller-unix: %s\n" % _quote(socket_path)
    blocks["secret"] = "secret: %s\n" % _quote(secret)
    blocks["profile"] = (
        "profile:\n"
        "  store-selected: true\n"
    )
    blocks["tun"] = _tun_block(settings, lan_bypass=True, dns_enabled=dns_enabled)

    groups = blocks.get("proxy-groups", "")
    main_name = last_match_target(source)
    if not groups:
        groups = _generated_groups(names)
        main_name = "PROXY"
    else:
        entries = group_entries(groups)
        if entries:
            groups = _inject_auto(groups, main_name)
            names_set = {entry["name"] for entry in entries}
            if main_name not in names_set:
                main_name = next(
                    (entry["name"] for entry in entries if entry["type"] == "select"),
                    entries[0]["name"] if entries else "",
                )
            if not main_name:
                raise ValueError("profile has no usable proxy group")
        else:
            # A flow-style proxy-groups document cannot be scanned line by
            # line. Keep it verbatim and let mihomo validate the target; this
            # is better than rejecting an otherwise valid profile.
            main_name = last_match_target(source) or "PROXY"
    blocks["proxy-groups"] = groups

    rules = blocks.get("rules", "")
    if not rules:
        # ``main_name`` is a provider group name and goes into a generated
        # MATCH rule. A quoted name may decode to a newline; without this
        # check it would terminate the rule and inject a top-level key such
        # as ``allow-lan: true`` or ``external-controller``.
        target = str(main_name or "")
        if (
            not target
            or len(target) > 120
            or any(char in target for char in ",\r\n")
            or any(ord(char) < 32 or ord(char) == 127 for char in target)
        ):
            raise ValueError("profile has an invalid proxy group name")
        blocks["rules"] = "rules:\n  - MATCH,%s\n" % target
    else:
        blocks["rules"] = rules

    if blocks.get("rule-providers"):
        blocks["rule-providers"] = _secure_rule_providers(blocks["rule-providers"])

    if dns_mode == "profile" and profile_dns:
        dns_text = _force_dns_enabled(profile_dns)
        blocks["dns"] = dns_text or dns_config.render_block(
            dns_value,
            proxy_group=main_name,
        )
    elif dns_mode == "system":
        blocks["dns"] = dns_config.render_block(
            dns_value,
            proxy_group=main_name,
            dns_enabled=False,
        )
    else:
        # Native TUN excludes LAN destinations; local names must still resolve
        # through the system resolver instead of leaking to the DoH provider.
        tun_enabled = bool((settings.get("capture") or {}).get("tun"))
        blocks["dns"] = dns_config.render_block(
            dns_value,
            proxy_group=main_name,
            lan_suffixes=tun_enabled,
        )

    if not blocks.get("sniffer"):
        blocks["sniffer"] = SNIFFER_BLOCK

    ordered = []
    for key in NATIVE_ORDER:
        if key in blocks:
            ordered.append(blocks.pop(key))
    for key in list(blocks):
        ordered.append(blocks.pop(key))
    return "".join(ordered)


def compose_check_native(source, secret, socket_path, settings=None, profile=None):
    text = compose_native(source, secret, socket_path, settings=settings, profile=profile)
    blocks = split_blocks(text)
    for key in ("tun", "external-controller-unix", "secret"):
        blocks.pop(key, None)
    blocks["tun"] = "tun:\n  enable: false\n"
    blocks["mixed-port"] = "mixed-port: 0\n"
    order = [
        "mixed-port",
        "port",
        "socks-port",
        "redir-port",
        "tproxy-port",
        "allow-lan",
        "bind-address",
        "mode",
        "log-level",
        "ipv6",
        "unified-delay",
        "tcp-concurrent",
        "find-process-mode",
        "profile",
        "tun",
        "dns",
        "sniffer",
        "hosts",
        "proxy-groups",
        "rule-providers",
        "rules",
        "proxies",
    ]
    return "".join(blocks[key] for key in order if key in blocks)


def _quote(value):
    return json.dumps(str(value), ensure_ascii=False)


def _proxy_names_block(block):
    names = []
    for line in str(block or "").splitlines():
        match = re.match(r"^\s{2,8}-\s+name:\s*(.+)$", line)
        if match:
            names.append(unquote_yaml(match.group(1)))
    return names


def _secure_rule_providers(block):
    """Keep native rule-provider files inside the runtime directory.

    A provider YAML is untrusted. Its ``path`` values must not escape the
    mihomo directory (``../../`` or an absolute path), and ``type: file`` must
    not read arbitrary local files. Rewriting an unsafe path to the normal
    cache location keeps the provider's rule usable without the write-outside
    primitive. The guard reads relative indentation instead of assuming a
    two-space layout: a valid YAML profile may indent its maps differently.
    """
    lines = str(block or "").splitlines()
    if lines and "{" in lines[0]:
        raise ValueError("native rule-providers must use block style")
    entry_indent = None
    field_indent = None
    entries = []
    current = None
    for index, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        if ":" not in stripped:
            continue
        key, _value = stripped.split(":", 1)
        key = key.strip().strip("\"'")
        if indent <= 0:
            continue
        if entry_indent is None:
            entry_indent = indent
        if indent == entry_indent:
            if "{" in stripped:
                raise ValueError("native rule-providers must use block style")
            # The provider name becomes part of the cache path. A name such as
            # ``../../.ssh/authorized_keys`` would otherwise escape the
            # runtime directory even when the path field is rewritten.
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", key):
                raise ValueError("native rule-provider name is invalid")
            current = {"key": key, "indent": indent, "format": "mrs", "fields": []}
            entries.append(current)
            field_indent = None
            continue
        if current is None:
            continue
        if field_indent is None:
            field_indent = indent
        if indent != field_indent:
            raise ValueError("native rule-providers must use consistent indentation")
        current["fields"].append((index, key, indent))
    if not entries:
        for line in lines[1:]:
            if line.strip() and not line.lstrip().startswith("#"):
                raise ValueError("native rule-providers must use block style")
        return str(block or "").rstrip() + "\n"

    result = list(lines)
    for entry in entries:
        key = entry["key"]
        extension = "mrs"
        for index, field, indent in entry["fields"]:
            raw = lines[index].split(":", 1)[1].strip()
            value = unquote_yaml(raw)
            if field == "type" and value.lower() != "http":
                raise ValueError("native rule-providers must use type: http")
            if field == "format":
                extension = {"mrs": "mrs", "yaml": "yaml", "text": "txt"}.get(value.lower(), "mrs")
            if field == "path":
                unsafe = (
                    not key
                    or value.startswith(("/", "~"))
                    or ".." in value.replace("\\", "/").split("/")
                    or "\\" in value
                )
                if unsafe:
                    result[index] = "%spath: %s" % (" " * indent, _quote("./ruleset/%s.%s" % (key, extension)))
    return "\n".join(result).rstrip() + "\n"


def _dns_block(settings=None, proxy_group="PROXY", lan_bypass=False, dns_enabled=True):
    """Compatibility wrapper around the DNS renderer."""
    return dns_config.render_block(
        settings,
        proxy_group=proxy_group,
        lan_bypass=lan_bypass,
        dns_enabled=dns_enabled,
    )


def _rules_block(rules):
    rows = []
    for rule in rules or []:
        text = str(rule or "").strip()
        if (
            not text
            or len(text) > 400
            or any(ord(char) < 32 or ord(char) == 127 for char in text)
        ):
            continue
        rows.append("  - %s\n" % text)
        if len(rows) >= 5000:
            break
    if not rows:
        rows = ["  - MATCH,DIRECT\n"]
    return "rules:\n" + "".join(rows)


def validate_proxy_names(names):
    """Reject node sets that would make the generated config or UI unusable."""
    if len(names) > MAX_PROXIES:
        raise ValueError("profile has too many servers")
    seen = set()
    for name in names:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("profile has an empty server name")
        if len(name) > MAX_PROXY_NAME:
            raise ValueError("profile server name is too long")
        if any(ord(char) < 32 or ord(char) == 127 for char in name):
            raise ValueError("profile server name contains control characters")
        if name in RESERVED_PROXY_NAMES:
            raise ValueError("profile uses a reserved server name")
        if name in seen:
            raise ValueError("profile has duplicate server names")
        seen.add(name)
    return names


def build_from_proxies(
    proxies, secret, socket_path, mixed_port=0, routing_plan=None, settings=None
):
    """Render a full mihomo profile around an existing ``proxies:`` block.

    ``routing_plan`` comes from :mod:`omahomo.routing`; the built-in Global
    policy is used when it is omitted so existing callers keep their behaviour.
    """
    plan = routing_plan or routing.builtin_plan()
    settings = settings if isinstance(settings, dict) else {}
    proxies = str(proxies or "").strip("\n")
    if not proxies:
        raise ValueError("profile has no proxies")
    names = validate_proxy_names(_proxy_names_block(proxies))
    if not names:
        raise ValueError("profile has no proxies")

    chunks = []
    chunks.append("# Generated by omahomo. Do not edit: rewritten on every refresh.\n")
    chunks.append("mixed-port: %d\n" % int(mixed_port))
    chunks.append("port: 0\n")
    chunks.append("socks-port: 0\n")
    chunks.append("redir-port: 0\n")
    chunks.append("tproxy-port: 0\n")
    chunks.append("allow-lan: false\n")
    chunks.append("bind-address: 127.0.0.1\n")
    chunks.append("mode: rule\n")
    chunks.append("log-level: warning\n")
    chunks.append("ipv6: %s\n" % ("true" if settings.get("ipv6", True) else "false"))
    chunks.append("unified-delay: true\n")
    chunks.append("tcp-concurrent: true\n")
    chunks.append("find-process-mode: strict\n")
    chunks.append("external-controller-unix: %s\n" % _quote(socket_path))
    chunks.append("secret: %s\n" % _quote(secret))
    chunks.append(
        "profile:\n"
        "  store-selected: true\n"
    )

    dns_value = dns_config.normalize(settings.get("dns"), settings.get("use_provider_dns"))
    dns_mode, _ = dns_config.resolve_mode(dns_value["mode"], False)
    dns_enabled = dns_mode != "system"
    chunks.append(
        _tun_block(
            settings,
            bool(plan.get("lan_bypass")),
            dns_enabled=dns_enabled,
        )
    )

    chunks.append(
        _dns_block(
            dns_value,
            lan_bypass=bool(plan.get("lan_bypass")),
            dns_enabled=dns_enabled,
        )
    )

    chunks.append(SNIFFER_BLOCK)

    # List the proxies explicitly in source order. include-all-proxies would
    # let mihomo order them itself (alphabetically), and providers often put
    # their auto entry, regions and whitelists in a deliberate order that the
    # panel should show as-is.
    group_rows = "".join("      - %s\n" % _quote(name) for name in names)
    chunks.append(
        "proxy-groups:\n"
        "  - name: PROXY\n"
        "    type: select\n"
        "    proxies:\n"
        "      - AUTO\n"
        + group_rows
        + "  - name: AUTO\n"
        "    type: url-test\n"
        "    include-all-proxies: true\n"
        "    url: https://www.gstatic.com/generate_204\n"
        "    interval: 300\n"
        "    tolerance: 50\n"
    )
    for group in plan.get("groups") or []:
        text = str(group or "").strip("\n")
        if text:
            chunks.append(text + "\n")

    provider_block = str(plan.get("providers") or "")
    if provider_block.strip():
        chunks.append(_secure_rule_providers(provider_block))
    chunks.append(_rules_block(plan.get("rules") or []))

    chunks.append("\n")
    chunks.append(proxies)
    return "".join(chunks)


def build(source, secret, socket_path, mixed_port=0, routing_plan=None, settings=None):
    source, _ = sanitize_proxy_names(source)
    blocks = split_blocks(source)
    proxies = blocks.get("proxies")
    if not proxies:
        raise ValueError("subscription has no proxies block")
    names = validate_proxy_names(proxy_names(source))
    if not names:
        raise ValueError("subscription has no proxies")
    return build_from_proxies(
        proxies, secret, socket_path, mixed_port, routing_plan, settings=settings
    )


def build_check(source, secret, socket_path, routing_plan=None, settings=None):
    """A variant safe to run through ``mihomo -t`` while the daemon owns ports."""
    blocks = split_blocks(source)
    proxies = blocks.get("proxies", "")
    text = build(
        source,
        secret,
        socket_path,
        mixed_port=0,
        routing_plan=routing_plan,
        settings=settings,
    )
    blocks = split_blocks(text)
    for key in ("tun", "external-controller-unix", "secret"):
        blocks.pop(key, None)
    blocks["tun"] = "tun:\n  enable: false\n"
    order = [
        "mixed-port",
        "port",
        "socks-port",
        "redir-port",
        "tproxy-port",
        "allow-lan",
        "bind-address",
        "mode",
        "log-level",
        "ipv6",
        "unified-delay",
        "tcp-concurrent",
        "find-process-mode",
        "profile",
        "tun",
        "dns",
        "sniffer",
        "proxy-groups",
        "rule-providers",
        "rules",
        "proxies",
    ]
    blocks["mixed-port"] = "mixed-port: 0\n"
    return "".join(blocks[key] for key in order if key in blocks)


def render(source, secret, socket_path, profile=None, settings=None, routing_plan=None):
    """Return ``(runtime_text, check_text)`` for the profile's config mode."""
    mode = effective_config_mode(profile, source)
    if mode == "native":
        return (
            compose_native(source, secret, socket_path, settings=settings, profile=profile),
            compose_check_native(source, secret, socket_path, settings=settings, profile=profile),
        )
    return (
        build(source, secret, socket_path, mixed_port=0, routing_plan=routing_plan, settings=settings),
        build_check(source, secret, socket_path, routing_plan=routing_plan, settings=settings),
    )


def write_text(text, check_text, target=None):
    """Write an already rendered config pair without invoking mihomo."""
    target = Path(target or paths.config_file())
    atomic_write(target, text, 0o600)
    atomic_write(paths.check_file(), check_text, 0o600)
    return target


def commit_text(text, check_text, mihomo_bin, target=None):
    """Validate a rendered config first, then replace the runtime config."""
    target = Path(target or paths.config_file())
    atomic_write(paths.check_file(), check_text, 0o600)
    ok, output = validate(mihomo_bin, paths.check_file())
    if not ok:
        raise ValueError("mihomo rejected the generated config: %s" % tail(output, lines=6))
    atomic_write(target, text, 0o600)
    return target


def write(source, secret, socket_path, target=None, routing_plan=None, settings=None):
    target = Path(target or paths.config_file())
    text = build(
        source, secret, socket_path, mixed_port=0, routing_plan=routing_plan, settings=settings
    )
    atomic_write(target, text, 0o600)
    atomic_write(
        paths.check_file(),
        build_check(source, secret, socket_path, routing_plan=routing_plan, settings=settings),
        0o600,
    )
    return target


def commit(
    source, secret, socket_path, mihomo_bin, target=None, routing_plan=None, settings=None
):
    """Validate the candidate first, then replace the runtime config."""
    target = Path(target or paths.config_file())
    atomic_write(
        paths.check_file(),
        build_check(source, secret, socket_path, routing_plan=routing_plan, settings=settings),
        0o600,
    )
    ok, output = validate(mihomo_bin, paths.check_file())
    if not ok:
        raise ValueError("mihomo rejected the generated config: %s" % tail(output, lines=6))
    atomic_write(
        target,
        build(source, secret, socket_path, mixed_port=0, routing_plan=routing_plan, settings=settings),
        0o600,
    )
    return target


IDLE_CONFIG = """\
# Generated by omahomo. Idle config: no profiles yet.
mixed-port: 0
port: 0
socks-port: 0
redir-port: 0
tproxy-port: 0
allow-lan: false
bind-address: 127.0.0.1
mode: rule
log-level: warning
external-controller-unix: {socket}
secret: {secret}
rules:
  - MATCH,DIRECT
"""


def idle(secret, socket_path):
    """A minimal, safe profile used when no profile is active."""
    return IDLE_CONFIG.format(socket=_quote(socket_path), secret=_quote(secret))


def write_idle(secret, socket_path, target=None):
    target = Path(target or paths.config_file())
    atomic_write(target, idle(secret, socket_path), 0o600)
    return target


def commit_idle(secret, socket_path, mihomo_bin, target=None):
    """Validate the idle config first, then replace the runtime config."""
    target = Path(target or paths.config_file())
    text = idle(secret, socket_path)
    atomic_write(paths.check_file(), text, 0o600)
    ok, output = validate(mihomo_bin, paths.check_file())
    if not ok:
        raise ValueError("mihomo rejected the idle config: %s" % tail(output, lines=6))
    atomic_write(target, text, 0o600)
    return target


def build_check_from_proxies(proxies, secret, socket_path, routing_plan=None, settings=None):
    text = build_from_proxies(
        proxies,
        secret,
        socket_path,
        mixed_port=0,
        routing_plan=routing_plan,
        settings=settings,
    )
    blocks = split_blocks(text)
    for key in ("tun", "external-controller-unix", "secret"):
        blocks.pop(key, None)
    blocks["tun"] = "tun:\n  enable: false\n"
    order = [
        "mixed-port", "port", "socks-port", "redir-port", "tproxy-port",
        "allow-lan", "bind-address", "mode", "log-level", "ipv6",
        "unified-delay", "tcp-concurrent", "find-process-mode", "profile",
        "tun", "dns", "sniffer", "proxy-groups", "rule-providers", "rules",
        "proxies",
    ]
    blocks["mixed-port"] = "mixed-port: 0\n"
    return "".join(blocks[key] for key in order if key in blocks)


def validate(mihomo_bin, target=None):
    target = Path(target or paths.check_file())
    if not mihomo_bin:
        return False, "mihomo binary not found"
    paths.ensure_dirs()
    proc = run([mihomo_bin, "-t", "-f", str(target), "-d", str(paths.runtime_dir())], timeout=40)
    output = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
    return proc.returncode == 0, output
