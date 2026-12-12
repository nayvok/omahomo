import json
import os
import re
import tempfile
from pathlib import Path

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
        match = re.match(r"^\s{2,8}-\s+name:\s*(.+)$", line)
        if match:
            names.append(unquote_yaml(match.group(1)))
    return names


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
        match = re.match(r"^  -\s*MATCH\s*,\s*(.+?)\s*$", line)
        if match:
            target = unquote_yaml(match.group(1))
    return target


def has_provider_routing(source):
    """Whether a YAML carries routing/DNS worth preserving in native mode."""
    blocks = split_blocks(source)
    return any(
        key in blocks
        for key in ("proxy-groups", "rules", "rule-providers", "dns", "hosts", "sniffer")
    )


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
    output = []
    seen = False
    skip_listen = False
    for line in lines:
        if re.match(r"^  listen\s*:", line):
            skip_listen = True
            continue
        if skip_listen:
            if line.startswith("    ") or not line.strip():
                continue
            skip_listen = False
        if re.match(r"^  enable\s*:", line):
            output.append("  enable: true")
            seen = True
        else:
            output.append(line)
    if not seen:
        output.insert(1, "  enable: true")
    return "\n".join(output).rstrip() + "\n"


def _tun_block(settings, lan_bypass=False):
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
    return (
        "tun:\n"
        "  enable: false\n"
        "  stack: %s\n"
        "  device: Meta\n"
        "  mtu: %d\n"
        "  auto-route: true\n"
        "  auto-detect-interface: true\n"
        "  strict-route: %s\n"
        "  dns-hijack:\n"
        "    - any:53\n"
        "  route-exclude-address:\n"
        % (stack, mtu, "true" if strict else "false")
        + "".join("    - %s\n" % item for item in exclude)
    )


def compose_native(source, secret, socket_path, settings=None, profile=None):
    """Render a provider YAML into a safe runtime config.

    Provider-owned blocks are kept verbatim.  Only Omahomo's control surface
    (ports, controller, TUN, mode, DNS toggle) is replaced.
    """
    settings = settings if isinstance(settings, dict) else {}
    blocks = split_blocks(source)
    if "proxy-providers" in blocks:
        raise ValueError("profile uses proxy-providers; native mode is unavailable")
    if not blocks.get("proxies"):
        raise ValueError("profile has no proxies block")
    names = validate_proxy_names(proxy_names(source))
    if not names:
        raise ValueError("profile has no proxies")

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
        "  store-fake-ip: true\n"
    )
    blocks["tun"] = _tun_block(settings, lan_bypass=True)

    groups = blocks.get("proxy-groups", "")
    main_name = last_match_target(source)
    if not groups:
        groups = _generated_groups(names)
        main_name = "PROXY"
    else:
        groups = _inject_auto(groups, main_name)
        entries = group_entries(groups)
        names_set = {entry["name"] for entry in entries}
        if main_name not in names_set:
            main_name = next(
                (entry["name"] for entry in entries if entry["type"] == "select"),
                entries[0]["name"] if entries else "",
            )
        if not main_name:
            raise ValueError("profile has no usable proxy group")
    blocks["proxy-groups"] = groups

    rules = blocks.get("rules", "")
    if not rules:
        blocks["rules"] = "rules:\n  - MATCH,%s\n" % main_name
    else:
        blocks["rules"] = rules

    if blocks.get("rule-providers"):
        blocks["rule-providers"] = _secure_rule_providers(blocks["rule-providers"])

    has_private = _has_rule_provider(source, "private-domains")
    if settings.get("use_provider_dns", True) and blocks.get("dns"):
        dns = _force_dns_enabled(blocks["dns"])
        blocks["dns"] = dns or _dns_block({}, private_filter=has_private, proxy_group=main_name)
    else:
        blocks["dns"] = _dns_block({}, private_filter=has_private, proxy_group=main_name)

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
    primitive.
    """
    result = []
    key = ""
    extension = "mrs"
    for line in str(block or "").splitlines():
        match = re.match(r"^  ([A-Za-z0-9_-]{1,64}):\s*$", line)
        if match:
            key = match.group(1)
            extension = "mrs"
        match = re.match(r"^    type:\s*(.+?)\s*$", line)
        if match and unquote_yaml(match.group(1)).lower() != "http":
            raise ValueError("native rule-providers must use type: http")
        match = re.match(r"^    format:\s*(.+?)\s*$", line)
        if match:
            extension = {"mrs": "mrs", "yaml": "yaml", "text": "txt"}.get(
                unquote_yaml(match.group(1)).lower(), "mrs"
            )
        match = re.match(r"^    path:\s*(.+?)\s*$", line)
        if match:
            path = unquote_yaml(match.group(1))
            unsafe = (
                not key
                or path.startswith(("/", "~"))
                or ".." in path.replace("\\", "/").split("/")
                or "\\" in path
            )
            if unsafe:
                line = "    path: %s" % _quote("./ruleset/%s.%s" % (key, extension))
        result.append(line)
    return "\n".join(result).rstrip() + "\n"


def _has_rule_provider(source, key):
    block = split_blocks(source).get("rule-providers", "")
    return bool(re.search(r"^  %s:\s*$" % re.escape(key), block, re.MULTILINE))


def _dns_block(overrides, proxy_group="PROXY", private_filter=False, lan_bypass=False):
    overrides = overrides if isinstance(overrides, dict) else {}

    def values(key, fallback):
        raw = overrides.get(key)
        if not isinstance(raw, (list, tuple)) or not raw:
            return list(fallback)
        result = []
        for item in raw[:8]:
            text = str(item or "").strip()
            if text and "\n" not in text and "\r" not in text:
                result.append(text)
        return result or list(fallback)

    default_ns = values("default-nameserver", ["77.88.8.8", "8.8.8.8"])
    direct_ns = values("direct-nameserver", ["https://77.88.8.8/dns-query"])
    remote_ns = values(
        "nameserver", ["https://8.8.8.8/dns-query#%s" % (proxy_group or "PROXY")]
    )
    local_filter = [
        '    - "+.lan"\n',
        '    - "+.local"\n',
        '    - "+.home.arpa"\n',
        '    - "localhost"\n',
    ]
    local_policy = []
    if lan_bypass:
        # A hostname without a dot is a local name on a home network.  Resolve
        # it through the system resolver and never hand it a fake IP.
        local_filter = [
            '    - "*"\n',
            '    - "+.lan"\n',
            '    - "+.local"\n',
            '    - "+.home.arpa"\n',
            '    - "+.internal"\n',
            '    - "+.home"\n',
            '    - "+.localdomain"\n',
            '    - "+.ts.net"\n',
            '    - "localhost"\n',
        ]
        local_policy = [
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
    lines = [
        "dns:\n",
        "  enable: true\n",
        "  ipv6: false\n",
        "  enhanced-mode: fake-ip\n",
        "  fake-ip-range: 198.18.0.1/16\n",
        "  use-hosts: true\n",
        "  fake-ip-filter:\n",
        ("    - rule-set:private-domains\n" if private_filter else ""),
    ]
    lines.extend(local_filter)
    lines.extend(
        [
            '    - "*.msftconnecttest.com"\n',
            '    - "*.msftncsi.com"\n',
            "  default-nameserver:\n",
        ]
    )
    lines.extend("    - %s\n" % item for item in default_ns)
    lines.append("  proxy-server-nameserver:\n")
    lines.extend(["    - 77.88.8.8\n", "    - 1.1.1.1\n"])
    lines.append("  direct-nameserver:\n")
    lines.extend("    - %s\n" % item for item in direct_ns)
    lines.append("  nameserver:\n")
    lines.extend("    - %s\n" % item for item in remote_ns)
    if lan_bypass:
        lines.append("  nameserver-policy:\n")
        for domain in local_policy:
            lines.append("    %s: system\n" % json.dumps(domain))
    hosts = overrides.get("hosts")
    if isinstance(hosts, dict) and hosts:
        lines.append("  hosts:\n")
        for key, value in list(hosts.items())[:512]:
            lines.append("    %s: %s\n" % (_quote(key), _quote(value)))
    return "".join(lines)


def _rules_block(rules):
    rows = []
    for rule in rules or []:
        text = str(rule or "").strip()
        if not text or "\n" in text or "\r" in text or len(text) > 400:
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
        "  store-fake-ip: true\n"
    )

    chunks.append(_tun_block(settings, bool(plan.get("lan_bypass"))))

    private_filter = any(
        str(provider.get("name") or "") == "private-domains"
        for provider in (plan.get("provider_meta") or [])
        if isinstance(provider, dict)
    )
    chunks.append(
        _dns_block(
            plan.get("dns") or {},
            lan_bypass=bool(plan.get("lan_bypass")),
            private_filter=private_filter,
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
    mode = str((profile or {}).get("config_mode") or "managed")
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


def build_check_from_proxies(proxies, secret, socket_path, routing_plan=None):
    text = build_from_proxies(proxies, secret, socket_path, mixed_port=0, routing_plan=routing_plan)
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
