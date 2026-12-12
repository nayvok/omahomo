# Omahomo — VPN for the Omarchy bar

[![tests](https://github.com/nayvok/omahomo/actions/workflows/tests.yml/badge.svg)](https://github.com/nayvok/omahomo/actions/workflows/tests.yml)
[![release](https://img.shields.io/github/v/release/nayvok/omahomo)](https://github.com/nayvok/omahomo/releases)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Omarchy 4.5+](https://img.shields.io/badge/Omarchy-4.5%2B-6f42c1)](https://omarchy.org)

Omahomo is a VPN client for the Omarchy bar. It drives **mihomo** and keeps
**mihomo / Clash subscriptions, Xray-style share links and YAML profiles** in one
panel: switch servers without restarting the core, pick a routing policy, and
choose how traffic is captured — SOCKS5, the desktop proxy, TUN, or a
combination.

It speaks **VLESS, VMess, Trojan, Shadowsocks, Hysteria2, TUIC and XHTTP**,
including REALITY and the common Xray transports. No second VPN daemon, no
telemetry, no bundled core.

![The Omahomo routing panel with Global and Bypass LAN, native mihomo YAML import and rule sets](preview.png)

Plugin id: `io.github.nayvok.omahomo`. Built for **Omarchy 4.5 / 4.6+** and
[Quickshell](https://quickshell.org/).

## Why Omahomo

- **Provider links just work.** Subscriptions may return Clash/Mihomo YAML or a
  plain/base64 Xray link list. Omahomo asks for the full link list first, so
  transports such as XHTTP are not lost, and falls back to YAML when needed.
- **Your core, your rules.** mihomo stays the engine. Omahomo owns the panel,
  the profile cache and the control surface; the upstream package is untouched.
- **Routing is separate from the provider.** Built-in *Global* and *Bypass LAN*
  policies, plus native mihomo routing YAML added by URL or pasted directly.
- **Three capture layers, independently.** SOCKS5, the desktop system proxy and
  TUN can be combined or turned off one by one.
- **Honest state.** A partial response from a latency test or a layer change
  never wipes the profile or server list.

## Requirements

- **Omarchy 4.5 / 4.6+** with the Quickshell shell.
- **mihomo** installed. Omahomo looks on `PATH`, then `/usr/bin/mihomo` and
  `~/.local/bin/mihomo`; set `OMAHOMO_MIHOMO=/path/to/mihomo` to override.

  ```bash
  omarchy pkg aur add mihomo-bin
  ```

  XHTTP needs a current mihomo 1.19.x; `mihomo -v` shows the version.
- `python3`, `curl`, `gsettings` and `systemctl` — all part of a normal Omarchy
  install.
- For TUN: a one-time system service setup with `CAP_NET_ADMIN`,
  `CAP_NET_RAW` and `CAP_NET_BIND_SERVICE`. SOCKS5 and the desktop proxy work
  without it.

## Install

```bash
omarchy plugin add https://github.com/nayvok/omahomo --enable --yes
omarchy restart shell
```

Click the shield in the bar. If it is missing, see
[Troubleshooting](#troubleshooting).

## First connect

1. **Add a profile.** Open Settings → **Add profile** and paste anything: a
   Clash/Mihomo subscription URL, one or more share links (`vless://`,
   `vmess://`, `trojan://`, `ss://`, `hysteria2://`, `tuic://`) or a YAML
   profile. The field recognises the type while you type.
2. **Connect** with the switch in the panel header. The first connect starts
   the core; if `omarchy-vpn.service` exists it is used, otherwise a per-user
   mihomo process starts.
3. **Set up TUN** if you want transparent capture. A **Set up TUN** button
   stays visible until TUN access is configured.
4. **Point apps at the tunnel.** In SOCKS5 mode, apps that do not use the
   desktop proxy use `127.0.0.1:7890`, configurable in Settings. TUN needs no
   per-app configuration.

## Supported

| Input | What Omahomo accepts |
| --- | --- |
| **Subscriptions** | Clash/Mihomo YAML, or a plain/base64 Xray link list |
| **VLESS** | TCP, WS, gRPC, HTTP/2, XHTTP; TLS, REALITY, `xtls-rprx-vision` |
| **VMess** | WS, gRPC, HTTP/2, TLS |
| **Trojan** | TCP, WS, gRPC, HTTP/2, XHTTP |
| **Shadowsocks** | SIP002 and legacy links, without plugins |
| **Hysteria2 / TUIC** | Hysteria2 and TUIC v5 share links |

Malformed lines are reported without discarding valid ones; duplicates are
ignored and names are kept unique. Every server row shows protocol, transport
and security under its name (`VLESS · TCP · REALITY`).

## Profiles and subscriptions

**One profile is active.** Subscriptions, local YAML profiles and **My servers**
(manual links) are equal citizens; switching validates the generated config
with `mihomo -t`, reloads the core, re-applies capture and restores the previous
profile and config if anything fails.

A subscription remembers its own update interval, traffic and expiry. The
interval comes from the provider's `profile-update-interval` header when valid;
otherwise Omahomo uses 6 hours. ETag/Last-Modified are sent when available and a
`304` leaves the cached profile untouched. After a reboot, auto-updating
subscriptions are fetched once when the shell starts, then on their normal
interval. Auto-updating routing YAML sources use the same startup cycle.
**Refresh all** reports partial failures instead of hiding them.

A subscription is **managed** by default: Omahomo uses its servers but builds
its own `PROXY`/`AUTO` groups and routes. A full local YAML profile keeps its
own groups, rules and DNS; the Routing page warns that those override routing
profiles. Managed profiles always override ports, TUN, the controller and other
security-sensitive keys.

## Routing

A routing profile is a standalone policy, not a provider setting. Two built-in
policies are always present and can be renamed, edited and reset to their
defaults:

- **Global** — everything goes through the selected server. LAN traffic is not
  excluded.
- **Bypass LAN** — local names and private destinations stay direct. The
  built-in rules cover RFC1918, CGNAT (including Tailscale), loopback,
  link-local, multicast/broadcast and IPv6 ULA/link-local, plus `.local`,
  `.lan`, `.home.arpa`, `.internal`, `.home`, `.localdomain`, Tailscale
  MagicDNS (`.ts.net`), `localhost` and single-label hostnames.

In managed mode Bypass LAN also asks the system resolver for local names and
keeps them out of the fake-IP range; TUN excludes the same LAN ranges. A native
full profile owns its own DNS and is not changed this way.

Imported policies live alongside them. Omahomo accepts **native mihomo routing
YAML** only: `rules`, `proxy-groups` and `rule-providers`. This is the same
shape as the Clash/Mihomo routing field in panels such as 3x-ui. App-specific
JSON, base64 links, deeplinks and Xray routing are not converted; if a provider
does not publish mihomo YAML, there is nothing to import.

Add a profile from one HTTPS URL or paste the YAML in the editor. GitHub file
pages are accepted too: a `github.com/.../blob/...` address is rewritten to the
raw URL before download. URL profiles update in the background: **Update this
profile automatically** is on by default with a 24-hour interval (1–168 hours
in the details page). ETag/Last-Modified are sent when available; a `304` only
moves the next-check time. **Refresh from source** remains available for a
manual check. Rule sets declared by the profile are different: mihomo refreshes
them itself on their declared interval, and **Refresh rule sets** forces an
update now; that button requires the profile to be selected. Pasted profiles
and both built-ins are editable in place; an imported profile can be renamed
from its details page without changing its source or YAML. The editor keeps the
profile name in an editable field, with **Cancel** and **Save** in the header.
It also starts from **Global**, **Rule sets** or **Empty** templates and can add
a rule set through a small form instead of hand-writing `rule-providers`.
**Check YAML** parses the draft without saving and reports rule, set and group
counts. The link field clears after a successful add. The URL must be public,
use HTTPS and return at most 512 KiB.

Routing profiles are deliberately routing-only. The details page classifies
every top-level block:

| Block | What happens |
| --- | --- |
| `rules`, `proxy-groups`, `rule-providers` | Applied by the profile |
| `mixed-port`, `port`, `socks-port`, `redir-port`, `tproxy-port`, `allow-lan`, `bind-address`, `mode`, `log-level`, `ipv6`, `unified-delay`, `tcp-concurrent`, `find-process-mode`, `profile`, `tun`, `dns`, `sniffer`, `hosts`, controller/secret/tls/external-ui keys | Shown with the value from the YAML, but managed by Omahomo; change them in **Advanced** |
| `proxies`, `proxy-providers` | Ignored; servers come from the active profile |
| `listeners`, `tunnels`, `experimental`, `ntp`, `sub-rule`, `authentication` | Not part of routing and ignored |

That keeps a full mihomo document usable as a routing source without letting it
widen the local control surface. For example:

```yaml
proxy-groups:
  - name: Streaming
    type: select
    proxies: [PROXY, DIRECT]

rule-providers:
  ads:
    type: http
    behavior: domain
    format: mrs
    url: https://example.com/ads.mrs
    path: ./ruleset/ads.mrs
    interval: 86400

rules:
  - RULE-SET,ads,REJECT
  - DOMAIN-SUFFIX,netflix.com,Streaming
  - MATCH,PROXY
```

`PROXY` and `AUTO` are owned by Omahomo. A definition with those names is
ignored, while rules may target them. Rules without a final `MATCH` get
`MATCH,PROXY`. A rule or group that points at an undeclared name is rejected
before the config is applied.

### Rule sets and geo data

`rule-providers` are mihomo's native geo data. Each entry declares its own
`url`, `format`, `behavior`, `path` and `interval`; mihomo downloads it on use,
refreshes it on that interval and caches it under
`~/.config/omarchy-vpn/mihomo/ruleset/`. The details page shows the declared
interval (24 hours, 30 days and so on), the cache size/date and an approximate
next refresh. **Refresh rule sets** asks the running core to update them
immediately; the profile must be selected, because the core only loads rule
providers for the active config. Omahomo does not bundle rule data, does not
keep a second GeoIP/GeoSite downloader and has no hard-coded catalogue URLs.

## Capture layers

| Layer | What it does |
| --- | --- |
| **SOCKS5** | Opens a mixed SOCKS5 + HTTP listener on `127.0.0.1:<port>`. |
| **System proxy** | The same listener plus the desktop proxy (`gsettings`) and proxy environment for newly started apps. Implies SOCKS5. |
| **TUN** | A transparent `Meta` interface for every app. Needs the system service. |

At least one layer stays on, the system proxy cannot be enabled without the
local listener, and TUN is applied last so a failed TUN setup does not tear down
the listener. A failed change rolls the stack back and shows the reason. System
proxy and TUN overlap by design; the panel says so instead of forbidding it.

## Settings and startup

Settings is deliberately small: the profile list, **Add profile**, **Routing**
and **Connect automatically**. **Advanced** holds the local port, TUN stack and
MTU, provider DNS, strict TUN routing, IPv6 and diagnostics.

**Connect automatically** decides whether the saved connection is restored
after a real reboot. The core service can start with the machine so TUN has its
capabilities; with the option off Omahomo leaves the core idle instead of
bringing the tunnel back. A service restart inside one boot still restores the
connection that was already on. A file lock makes concurrent bar instances
harmless, an already connected core is left alone, and the last server is
restored even if the core came up on `AUTO`.

Server latency is never carried over from an earlier session. When the panel
opens, Omahomo measures the visible server once and updates that row, so a
reboot briefly shows an em dash instead of a stale number and then the current
latency. Testing all servers is still a manual action.

## Keyboard and IPC

The whole panel is keyboard-friendly. The main page and every settings page
use the same cursor.

| Key | Action |
| --- | --- |
| `j` / `k`, arrows | Move through rows on the main page and every settings page |
| `h` / `l` | Move within the header, capture chips and TUN stack |
| `Enter` | Toggle, open, select, or start editing the highlighted field |
| `/` | Focus server search (main page) |
| `r` / `t` | Refresh status / test every server (main page) |
| `c` / `d` | Copy the exit IP / disconnect (main page) |
| `s` / `a` | Settings / add profile (main page) |
| `PageUp` / `PageDown` | Scroll the current page |
| `Esc` | Leave a field first, then go back or close the panel |

On Settings, profile details, Routing, Advanced and the routing editor, `Enter`
on a text field starts editing it; `Esc` returns to the row without leaving the
page.

Right-click the bar icon connects or disconnects; middle-click tests latency.

```bash
OMARCHY_PATH="${OMARCHY_PATH:-/usr/share/omarchy}"
qs ipc -p "$OMARCHY_PATH/shell" call io.github.nayvok.omahomo status
qs ipc -p "$OMARCHY_PATH/shell" call io.github.nayvok.omahomo toggle
```

IPC functions: `open`, `close`, `toggle`, `connect`, `disconnect`, `status`,
`refresh`, `servers`, `settingsPage`, `advancedPage`, `routingPage`, `addPage`,
`activeProfileDetails`, `routingDetailsPage(id)`, `doctor`.

## Privacy and files

Omahomo has no telemetry. Network access happens only for features you use:

- **Subscriptions and routing sources** — the URL you paste, with TLS
  verification, a 30-second deadline per attempt (two attempts), an 8 MiB body
  cap and a 512 KiB routing-YAML cap. Subscription URLs may use plain HTTP for
  compatibility; routing sources must use HTTPS. Bodies are parsed, never
  executed.
- **Exit IP** — `https://ipinfo.io/ip` through the tunnel while the panel is
  open and connected.
- **Latency** — `https://www.gstatic.com/generate_204` from mihomo.
- **Rule sets and geo data** — URLs declared by the routing profile, downloaded and refreshed by mihomo.
- **DNS** — 77.88.8.8 / 8.8.8.8 for bootstrap, `https://77.88.8.8/dns-query`
  direct, `https://8.8.8.8/dns-query#PROXY` through the tunnel.

Local state:

| Path | Contents |
| --- | --- |
| `~/.config/omarchy-vpn/state.json` | Profiles, settings, runtime state; schema 6, upgrades keep `.vN.bak` |
| `~/.cache/omarchy-vpn/profiles/<profile>.yaml` | One YAML source per profile |
| `~/.config/omarchy-vpn/mihomo/config.yaml` | Generated config, validated with `mihomo -t` |
| `~/.config/omarchy-vpn/mihomo/ctrl.sock` | Controller socket; never on TCP |
| `~/.config/omarchy-vpn/mihomo/ruleset/` | Rule-provider cache owned by mihomo |
| `~/.local/state/omarchy-vpn/` | PID and mihomo log |
| `/etc/systemd/system/omarchy-vpn.service` | Only when TUN is set up; `0644` |
| `/etc/polkit-1/rules.d/50-omarchy-vpn.rules` | Lets your user manage that one unit; `0644` |

User state, cache and config directories are `0700` and their files `0600`.
Subscription URLs, share links and routing YAML reach the helper over stdin,
not argv, and are not logged. The full threat model is in [SECURITY.md](SECURITY.md).

## Troubleshooting

**The shield is not in the bar.**
```bash
omarchy-shell shell rescanPlugins
omarchy restart shell
```

**“mihomo not installed”.** Install the core from Requirements and reopen the
panel.

**“TUN access is not configured”.** Use **Set up TUN** in the panel; the button
disappears when the service is ready.

**A subscription is rejected.** It must return Clash/Mihomo YAML or a
plain/base64 Xray link list. An unsupported line in a link list is skipped;
if no line is usable, Omahomo retries the provider with its mihomo user agent
and may still get a YAML profile.

**The local port is busy.** Change it under Settings → Advanced. Ports below
1024 are rejected.

**Something else.** Run Settings → Advanced → **Diagnostics**, or from a
terminal:

```bash
~/.config/omarchy/plugins/io.github.nayvok.omahomo/bin/omahomo doctor
~/.config/omarchy/plugins/io.github.nayvok.omahomo/bin/omahomo logs
journalctl --user -t omarchy-shell -n 100 --no-pager
```

## Update and remove

```bash
omarchy plugin update io.github.nayvok.omahomo
```

To remove the plugin and everything it created:

```bash
omarchy plugin remove io.github.nayvok.omahomo --yes

sudo systemctl disable --now omarchy-vpn.service 2>/dev/null || true
sudo rm -f /etc/systemd/system/omarchy-vpn.service
sudo rm -f /etc/polkit-1/rules.d/50-omarchy-vpn.rules
sudo systemctl daemon-reload

rm -rf ~/.config/omarchy-vpn ~/.cache/omarchy-vpn ~/.local/state/omarchy-vpn
```

The user files contain subscriptions, links and profiles. mihomo itself is not
removed.

## Contributing

Bug reports, feature requests, documentation fixes and pull requests are
welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) for the working-copy setup,
checks, code notes and release process, and
[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) for community expectations. For setup
help and the right place to ask, see [SUPPORT.md](SUPPORT.md). Security
issues go through
[GitHub Security Advisories](https://github.com/nayvok/omahomo/security/advisories/new),
not a public issue.

The helper is stdlib-only Python. `bin/omahomo --help` lists the commands;
`bin/omarchy-vpnctl` is a compatibility shim for older scripts and unit files.
The tests mock mihomo, systemd and `gsettings`; nothing touches the network or
live state.

## Credits and license

- [mihomo](https://github.com/MetaCubeX/mihomo) — the proxy core.
- [Omarchy](https://omarchy.org) — the shell, panel components and visual
  language.
- [Nerd Fonts](https://www.nerdfonts.com) — glyphs used in the panel.

MIT — see [LICENSE](LICENSE). Third-party details are in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
