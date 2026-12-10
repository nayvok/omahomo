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

ROUTE_EXCLUDE = [
    "10.0.0.0/8",
    "100.64.0.0/10",
    "127.0.0.0/8",
    "169.254.0.0/16",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "224.0.0.0/3",
    "fc00::/7",
    "fe80::/10",
    "ff00::/8",
]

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
    if re.search(r"^proxies:", body, re.MULTILINE) and re.search(
        r"^(mixed-port|proxy-groups|rules|port):", body, re.MULTILINE
    ):
        return "clash"
    if re.search(r"^vless://", body, re.MULTILINE):
        return "links"
    if re.search(r"^[A-Za-z0-9+/=\s]{80,}$", body) and len(body) < 4 * 1024 * 1024:
        import base64

        try:
            decoded = base64.b64decode(body, validate=False).decode("utf-8", errors="replace")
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
        match = re.match(r"^  - name:\s*(.+)$", line)
        if match:
            names.append(unquote_yaml(match.group(1)))
    return names


def count_proxies(source):
    return len(proxy_names(source))


def _quote(value):
    return json.dumps(str(value), ensure_ascii=False)


def _proxy_names_block(block):
    names = []
    for line in str(block or "").splitlines():
        match = re.match(r"^  - name:\s*(.+)$", line)
        if match:
            names.append(unquote_yaml(match.group(1)))
    return names


def _dns_block(overrides):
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
    remote_ns = values("nameserver", ["https://8.8.8.8/dns-query#PROXY"])
    lines = [
        "dns:\n",
        "  enable: true\n",
        "  ipv6: false\n",
        "  enhanced-mode: fake-ip\n",
        "  fake-ip-range: 198.18.0.1/16\n",
        "  use-hosts: true\n",
        "  fake-ip-filter:\n",
        "    - rule-set:private-domains\n",
        "    - \"*.lan\"\n",
        "    - \"*.local\"\n",
        "    - \"*.msftconnecttest.com\"\n",
        "    - \"*.msftncsi.com\"\n",
        "  default-nameserver:\n",
    ]
    lines.extend("    - %s\n" % item for item in default_ns)
    lines.append("  proxy-server-nameserver:\n")
    lines.extend(["    - 77.88.8.8\n", "    - 1.1.1.1\n"])
    lines.append("  direct-nameserver:\n")
    lines.extend("    - %s\n" % item for item in direct_ns)
    lines.append("  nameserver:\n")
    lines.extend("    - %s\n" % item for item in remote_ns)
    hosts = overrides.get("hosts")
    if isinstance(hosts, dict) and hosts:
        lines.append("  hosts:\n")
        for key, value in list(hosts.items())[:512]:
            lines.append("    %s: %s\n" % (_quote(key), _quote(value)))
    return "".join(lines)


def _providers_block(providers):
    rows = []
    for item in providers or []:
        if not isinstance(item, dict):
            continue
        key = str(item.get("key") or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", key):
            continue
        behavior = str(item.get("behavior") or "").strip()
        if behavior not in ("domain", "ipcidr"):
            continue
        url = str(item.get("url") or "").strip()
        if not url.startswith(("http://", "https://")) or "\n" in url or "\r" in url:
            continue
        try:
            interval = max(3600, min(2592000, int(item.get("interval") or 86400)))
        except (TypeError, ValueError):
            interval = 86400
        rows.append(
            "  %s:\n"
            "    type: http\n"
            "    behavior: %s\n"
            "    format: mrs\n"
            "    url: %s\n"
            "    path: ./ruleset/%s.mrs\n"
            "    proxy: PROXY\n"
            "    interval: %d\n" % (key, behavior, _quote(url), key, interval)
        )
    if not rows:
        return ""
    return "rule-providers:\n" + "".join(rows)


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


def build_from_proxies(proxies, secret, socket_path, mixed_port=0, routing_plan=None):
    """Render a full mihomo profile around an existing ``proxies:`` block.

    ``routing_plan`` comes from :mod:`omahomo.routing`; the built-in RoscomVPN
    policy is used when it is omitted so existing callers keep their behaviour.
    """
    plan = routing_plan or routing.builtin_plan()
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
    chunks.append("ipv6: true\n")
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

    chunks.append(
        "tun:\n"
        "  enable: false\n"
        "  stack: gvisor\n"
        "  device: Meta\n"
        "  auto-route: true\n"
        "  auto-detect-interface: true\n"
        "  strict-route: true\n"
        "  dns-hijack:\n"
        "    - any:53\n"
        "  route-exclude-address:\n"
        + "".join("    - %s\n" % item for item in ROUTE_EXCLUDE)
    )

    chunks.append(_dns_block(plan.get("dns") or {}))

    chunks.append(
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

    chunks.append(_providers_block(plan.get("providers") or []))
    chunks.append(_rules_block(plan.get("rules") or []))

    chunks.append("\n")
    chunks.append(proxies)
    return "".join(chunks)


def build(source, secret, socket_path, mixed_port=0, routing_plan=None):
    blocks = split_blocks(source)
    proxies = blocks.get("proxies")
    if not proxies:
        raise ValueError("subscription has no proxies block")
    names = validate_proxy_names(proxy_names(source))
    if not names:
        raise ValueError("subscription has no proxies")
    return build_from_proxies(proxies, secret, socket_path, mixed_port, routing_plan)


def build_check(source, secret, socket_path, routing_plan=None):
    """A variant safe to run through ``mihomo -t`` while the daemon owns ports."""
    blocks = split_blocks(source)
    proxies = blocks.get("proxies", "")
    text = build(source, secret, socket_path, mixed_port=0, routing_plan=routing_plan)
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


def write(source, secret, socket_path, target=None, routing_plan=None):
    target = Path(target or paths.config_file())
    text = build(source, secret, socket_path, mixed_port=0, routing_plan=routing_plan)
    atomic_write(target, text, 0o600)
    atomic_write(paths.check_file(), build_check(source, secret, socket_path, routing_plan=routing_plan), 0o600)
    return target


def commit(source, secret, socket_path, mihomo_bin, target=None, routing_plan=None):
    """Validate the candidate first, then replace the runtime config."""
    target = Path(target or paths.config_file())
    atomic_write(paths.check_file(), build_check(source, secret, socket_path, routing_plan=routing_plan), 0o600)
    ok, output = validate(mihomo_bin, paths.check_file())
    if not ok:
        raise ValueError("mihomo rejected the generated config: %s" % tail(output, lines=6))
    atomic_write(target, build(source, secret, socket_path, mixed_port=0, routing_plan=routing_plan), 0o600)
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


def commit_from_proxies(proxies, secret, socket_path, mihomo_bin, target=None, routing_plan=None):
    target = Path(target or paths.config_file())
    atomic_write(paths.check_file(), build_check_from_proxies(proxies, secret, socket_path, routing_plan=routing_plan), 0o600)
    ok, output = validate(mihomo_bin, paths.check_file())
    if not ok:
        raise ValueError("mihomo rejected the generated config: %s" % tail(output, lines=6))
    atomic_write(target, build_from_proxies(proxies, secret, socket_path, routing_plan=routing_plan), 0o600)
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
