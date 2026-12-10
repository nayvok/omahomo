import json
import os
import re
import tempfile
from pathlib import Path

from . import paths
from .util import atomic_write, run, tail

TOP_KEY = re.compile(r"^([A-Za-z][A-Za-z0-9_-]*):(.*)$")

# Rule data is maintained by the RoscomVPN routing project and consumed as
# mihomo MRS sets. The generated policy is the DEFAULT RoscomVPN model:
# RU/BY and private destinations direct, blocked services rejected, everything
# else through the selected proxy.
RULE_PROVIDERS = {
    "private-domains": ("domain", "geosite", "private", 2592000),
    "category-ru": ("domain", "geosite", "category-ru", 86400),
    "whitelist": ("domain", "geosite", "whitelist", 86400),
    "microsoft": ("domain", "geosite", "microsoft", 86400),
    "apple": ("domain", "geosite", "apple", 86400),
    "google-play": ("domain", "geosite", "google-play", 86400),
    "epicgames": ("domain", "geosite", "epicgames", 86400),
    "origin": ("domain", "geosite", "origin", 86400),
    "riot": ("domain", "geosite", "riot", 86400),
    "escapefromtarkov": ("domain", "geosite", "escapefromtarkov", 86400),
    "steam": ("domain", "geosite", "steam", 86400),
    "twitch": ("domain", "geosite", "twitch", 86400),
    "pinterest": ("domain", "geosite", "pinterest", 86400),
    "faceit": ("domain", "geosite", "faceit", 86400),
    "github": ("domain", "geosite", "github", 86400),
    "twitch-ads": ("domain", "geosite", "twitch-ads", 86400),
    "youtube": ("domain", "geosite", "youtube", 86400),
    "telegram": ("domain", "geosite", "telegram", 86400),
    "win-spy": ("domain", "geosite", "win-spy", 86400),
    "torrent-domains": ("domain", "geosite", "torrent", 86400),
    "category-ads": ("domain", "geosite", "category-ads", 2592000),
    "private-ips": ("ipcidr", "geoip", "private", 2592000),
    "direct-ips": ("ipcidr", "geoip", "direct", 86400),
}

RULES = [
    "RULE-SET,private-ips,DIRECT,no-resolve",
    "AND,((NETWORK,UDP),(DST-PORT,443)),REJECT-DROP",
    "RULE-SET,private-domains,DIRECT",
    "RULE-SET,category-ads,REJECT-DROP",
    "RULE-SET,win-spy,REJECT-DROP",
    "RULE-SET,torrent-domains,DIRECT",
    "RULE-SET,google-play,PROXY",
    "RULE-SET,twitch-ads,PROXY",
    "RULE-SET,youtube,PROXY",
    "RULE-SET,telegram,PROXY",
    "RULE-SET,github,PROXY",
    "RULE-SET,epicgames,DIRECT",
    "RULE-SET,origin,DIRECT",
    "RULE-SET,riot,DIRECT",
    "RULE-SET,escapefromtarkov,DIRECT",
    "RULE-SET,steam,DIRECT",
    "RULE-SET,faceit,DIRECT",
    "RULE-SET,twitch,DIRECT",
    "RULE-SET,microsoft,DIRECT",
    "RULE-SET,apple,DIRECT",
    "RULE-SET,pinterest,DIRECT",
    "RULE-SET,category-ru,DIRECT",
    "RULE-SET,whitelist,DIRECT",
    "RULE-SET,direct-ips,DIRECT",
    "MATCH,PROXY",
]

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
    for line in str(text or "").replace("\r\n", "\n").split("\n"):
        match = TOP_KEY.match(line)
        if match:
            current = match.group(1)
            blocks[current] = [line]
        elif current is not None:
            blocks[current].append(line)
    return {key: "\n".join(value).rstrip() + "\n" for key, value in blocks.items()}


def detect_format(text):
    body = str(text or "").lstrip()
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
    if value.startswith('"') and value.endswith('"'):
        try:
            return json.loads(value)
        except ValueError:
            return value[1:-1]
    if value.startswith("'") and value.endswith("'"):
        return value[1:-1].replace("''", "'")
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


def _provider_url(kind, name):
    if kind == "geosite":
        return "https://cdn.jsdelivr.net/gh/hydraponique/roscomvpn-geosite/release/mihomo/%s.mrs" % name
    return "https://cdn.jsdelivr.net/gh/hydraponique/roscomvpn-geoip/release/mihomo/%s.mrs" % name


def _proxy_names_block(block):
    names = []
    for line in str(block or "").splitlines():
        match = re.match(r"^  - name:\s*(.+)$", line)
        if match:
            names.append(unquote_yaml(match.group(1)))
    return names


def build_from_proxies(proxies, secret, socket_path, mixed_port=0):
    """Render a full mihomo profile around an existing ``proxies:`` block."""
    proxies = str(proxies or "").strip("\n")
    if not proxies:
        raise ValueError("profile has no proxies")
    names = _proxy_names_block(proxies)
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

    chunks.append(
        "dns:\n"
        "  enable: true\n"
        "  ipv6: false\n"
        "  enhanced-mode: fake-ip\n"
        "  fake-ip-range: 198.18.0.1/16\n"
        "  use-hosts: true\n"
        "  fake-ip-filter:\n"
        "    - rule-set:private-domains\n"
        "    - \"*.lan\"\n"
        "    - \"*.local\"\n"
        "    - \"*.msftconnecttest.com\"\n"
        "    - \"*.msftncsi.com\"\n"
        "  default-nameserver:\n"
        "    - 77.88.8.8\n"
        "    - 8.8.8.8\n"
        "  proxy-server-nameserver:\n"
        "    - 77.88.8.8\n"
        "    - 1.1.1.1\n"
        "  direct-nameserver:\n"
        "    - https://77.88.8.8/dns-query\n"
        "  nameserver:\n"
        "    - https://8.8.8.8/dns-query#PROXY\n"
    )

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

    chunks.append(
        "proxy-groups:\n"
        "  - name: PROXY\n"
        "    type: select\n"
        "    include-all-proxies: true\n"
        "    proxies:\n"
        "      - AUTO\n"
        "  - name: AUTO\n"
        "    type: url-test\n"
        "    include-all-proxies: true\n"
        "    url: https://www.gstatic.com/generate_204\n"
        "    interval: 300\n"
        "    tolerance: 50\n"
    )

    chunks.append("rule-providers:\n")
    for key, (behavior, kind, name, interval) in RULE_PROVIDERS.items():
        chunks.append(
            "  %s:\n"
            "    type: http\n"
            "    behavior: %s\n"
            "    format: mrs\n"
            "    url: %s\n"
            "    path: ./ruleset/%s.mrs\n"
            "    proxy: PROXY\n"
            "    interval: %d\n"
            % (key, behavior, _provider_url(kind, name), key, interval)
        )

    chunks.append("rules:\n")
    for rule in RULES:
        chunks.append("  - %s\n" % rule)

    chunks.append("\n")
    chunks.append(proxies)
    return "".join(chunks)


def build(source, secret, socket_path, mixed_port=0):
    blocks = split_blocks(source)
    proxies = blocks.get("proxies")
    if not proxies:
        raise ValueError("subscription has no proxies block")
    names = proxy_names(source)
    if not names:
        raise ValueError("subscription has no proxies")
    return build_from_proxies(proxies, secret, socket_path, mixed_port)


def build_check(source, secret, socket_path):
    """A variant safe to run through ``mihomo -t`` while the daemon owns ports."""
    blocks = split_blocks(source)
    proxies = blocks.get("proxies", "")
    text = build(source, secret, socket_path, mixed_port=0)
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


def write(source, secret, socket_path, target=None):
    target = Path(target or paths.config_file())
    text = build(source, secret, socket_path, mixed_port=0)
    atomic_write(target, text, 0o600)
    atomic_write(paths.check_file(), build_check(source, secret, socket_path), 0o600)
    return target


def commit(source, secret, socket_path, mihomo_bin, target=None):
    """Validate the candidate first, then replace the runtime config."""
    target = Path(target or paths.config_file())
    atomic_write(paths.check_file(), build_check(source, secret, socket_path), 0o600)
    ok, output = validate(mihomo_bin, paths.check_file())
    if not ok:
        raise ValueError("mihomo rejected the generated config: %s" % tail(output, lines=6))
    atomic_write(target, build(source, secret, socket_path, mixed_port=0), 0o600)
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


def commit_from_proxies(proxies, secret, socket_path, mihomo_bin, target=None):
    target = Path(target or paths.config_file())
    atomic_write(paths.check_file(), build_check_from_proxies(proxies, secret, socket_path), 0o600)
    ok, output = validate(mihomo_bin, paths.check_file())
    if not ok:
        raise ValueError("mihomo rejected the generated config: %s" % tail(output, lines=6))
    atomic_write(target, build_from_proxies(proxies, secret, socket_path), 0o600)
    return target


def build_check_from_proxies(proxies, secret, socket_path):
    text = build_from_proxies(proxies, secret, socket_path, mixed_port=0)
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
