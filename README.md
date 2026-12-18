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

![Omahomo — VPN control for the Omarchy bar](preview.png)

Plugin id: `io.github.nayvok.omahomo`. Built for **Omarchy 4.5 / 4.6+** and
[Quickshell](https://quickshell.org/).

## Why Omahomo

- **Provider links just work.** Subscriptions may return Clash/Mihomo YAML or a
  plain/base64 Xray link list. Omahomo asks for the full link list first, so
  transports such as XHTTP are not lost, and falls back to YAML when needed.
- **Your core, your rules.** mihomo stays the engine. Omahomo owns the panel,
  the profile cache and the control surface; the upstream package is untouched.
- **Routing is an explicit choice.** Use the profile's own rules, a built-in
  *Global* or *Bypass LAN* policy, or native mihomo routing YAML added by URL or
  pasted directly. Switching is reversible from the Routing page.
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
- `python3` (3.10 or newer), `curl`, `gsettings` and `systemctl` — all part of a
  normal Omarchy install. The helper uses only the Python standard library;
  the dependency inventory is in [DEPENDENCIES.md](DEPENDENCIES.md).
- For TUN: a one-time system service setup with `CAP_NET_ADMIN` and
  `CAP_NET_RAW`. Setup looks for `/usr/bin/mihomo` and `/usr/local/bin/mihomo`
  before `PATH`, requires that file and every parent directory to be root-owned
  and not writable by group or others, and copies it to
  `/usr/local/lib/omahomo/mihomo`, so the service never executes a user-writable
  file. Rerun **Set up TUN** after updating mihomo or after upgrading from an
  older service setup (when the panel hides the button, run
  `~/.config/omarchy/plugins/io.github.nayvok.omahomo/bin/omahomo setup`, or
  `setup --install-core` when `mihomo-bin` is not installed).
  SOCKS5 and the desktop proxy work without it. If no package-owned core is
  available, **Set up TUN** installs `mihomo-bin` in the same terminal step
  before configuring the service. Removing `mihomo-bin` after a current
  service is set up does not remove the unit or its root-owned copy, so that
  service keeps running from `/usr/local/lib/omahomo/mihomo`; creating or
  refreshing it again still needs a package-owned core.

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
3. **Set up TUN** if you want transparent capture. Turn TUN on in the mode
   row; if the system service is not configured yet, a **Set up TUN** button
   appears (or **Install mihomo-bin and set up TUN** when only a user-local
   core is installed). One click opens one terminal step that installs
   `mihomo-bin` if needed, then asks for your administrator password to write
   `omarchy-vpn.service`. TUN is turned on automatically when setup finishes
   if you requested it. SOCKS5 and the system proxy work without it.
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
its own `PROXY`/`AUTO` groups and routes. A local YAML profile with its own
groups or rules is **native** by default. Managed profiles always override
ports, TUN, the controller and other security-sensitive keys. Native profiles
keep their groups, rules and rule sets, but Omahomo still owns ports, TUN, DNS
mode, the controller and the sniffer; a provider-supplied `hosts:` block is not
applied, because it could redirect a name for every app that resolves through
mihomo.

Routing has one explicit choice: **Profile rules** or an Omahomo policy.
Profile rules keep the profile's own groups, rules and rule sets; they also make
the profile's `dns:` block available to the DNS page. Choosing Global, Bypass LAN
or an imported policy switches to managed and turns profile rules and profile
DNS off. **Profile rules** in the same list brings them back. DNS has its own
page; there is no hidden second switch.

## Routing

The list starts with **Profile rules** when the active profile has its own
`proxy-groups`, `rules` or `rule-providers`. That entry keeps the profile's own
routing and makes its `dns:` block available to the DNS page. It is shown even
after a policy was selected, so the choice is always reversible.

Two built-in policies are always present and can be renamed, edited and reset to
their defaults:

- **Global** — everything goes through the selected server. LAN traffic is not
  excluded.
- **Bypass LAN** — local names and private destinations stay direct. The
  built-in rules cover RFC1918, CGNAT (including Tailscale), loopback,
  link-local, multicast/broadcast and IPv6 ULA/link-local, plus `.local`,
  `.lan`, `.home.arpa`, `.internal`, `.home`, `.localdomain`, Tailscale
  MagicDNS (`.ts.net`), `localhost` and single-label hostnames.

Selecting a policy switches the profile to managed: its own rules and DNS stop
being used. **Profile rules** brings them back. In managed mode Bypass LAN asks
the system resolver for every name, so single-label LAN hosts such as `nas`
resolve; DNS via VPN is not used in that policy. TUN excludes the same LAN
ranges.

Profile DNS is part of Profile rules. It is never used while an Omahomo policy
is selected; the DNS page's **Auto** source follows the same rule.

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
| `rules`, `proxy-groups`, `rule-providers` | Applied by the profile. A `proxy-groups` block with only `PROXY`/`AUTO` is owned by Omahomo |
| `mixed-port`, `port`, `socks-port`, `redir-port`, `tproxy-port`, `allow-lan`, `bind-address`, `mode`, `log-level`, `ipv6`, `unified-delay`, `tcp-concurrent`, `find-process-mode`, `profile`, `tun`, `sniffer`, controller/secret/tls/external-ui keys | Shown with the value from the YAML, but set by Omahomo; ports/TUN/IPv6 live in **Advanced** |
| `dns`, `hosts`, `proxies`, `proxy-providers` | Not applied. DNS is configured on **Settings → DNS**; servers come from the active profile |
| `listeners`, `tunnels`, `experimental`, `ntp`, `sub-rule`, `authentication` | Not part of routing and ignored |

The details page shows three groups: **Applied**, **Set by Omahomo** and **Not
applied**. The config section is collapsed by default, and a large rule list is
rendered in pages of 200 with **Show more**.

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

## DNS

DNS is a core setting, not a routing rule. **Settings → DNS** has three sources:

| Source | Behaviour |
| --- | --- |
| **Auto** | Use the active profile's `dns:` block when **Profile rules** are active and that block is usable (enabled and has a `nameserver`); otherwise use Omahomo DNS. |
| **Omahomo** | Always use the editable DNS block, even when the profile declares its own. |
| **System** | Set `dns.enable: false` and use the operating system resolver. TUN stays enabled but its `dns-hijack` is removed. Change the resolver itself in Omarchy's Network panel. |

A fresh state starts with **Omahomo**, so Cloudflare is used until you choose
another source. A profile with a `dns:` block but no usable DNS falls back to
Omahomo and the DNS page explains why. A profile whose own rules are off (a policy is selected)
never contributes DNS; **Profile rules** is the switch that makes its DNS
available.

The Omahomo source separates the same stages as other mihomo clients:

- **DNS via VPN** → `nameserver`; every entry is sent through the selected
  `PROXY` group (or the native profile's main group). Default:
  `https://1.1.1.1/dns-query` (Cloudflare).
- **Direct DNS** → `direct-nameserver`; default `system`, so destinations that
  stay outside the tunnel use the operating system resolver.
- **Node DNS** → `proxy-server-nameserver`; resolves the proxy servers' own
  hostnames before the tunnel exists. Default: Cloudflare `1.1.1.1`/`1.0.0.1`.
- **Bootstrap DNS** → `default-nameserver`; must be IP addresses. Same
  Cloudflare defaults.
- **Resolve IPv6 (AAAA)** is the only exposed DNS toggle. The DNS IPv6 switch
  is separate from the core `ipv6` switch.

Omahomo answers with real addresses. mihomo's sniffer already recovers domains
for rule matching, so SOCKS/HTTP and TUN work without a synthetic `198.18.x.x`
range. Presets (Cloudflare, Google, Quad9, AdGuard, and System for direct) only
fill the fields; **Apply** sends a JSON
document to `omahomo dns set`, validates it, writes a candidate config through
`mihomo -t` and reloads the core. A failed change restores both the previous
state and config.

**Test** calls mihomo's `/dns/query` and shows the answer and latency. **Flush**
clears the core's DNS caches. Both require the core to be connected and are
disabled while the form has unsaved changes; the system source has no core DNS
to test and hides the check section. Switching a source or applying DNS clears
the previous test result.

A routing profile is still routing-only: its `dns:` block is shown in the
details page's Config section under **Not applied** and is never imported. This
is deliberate: routing profiles are untrusted YAML and may be swapped
independently of the server profile. DNS belongs to the server profile (only
with **Profile rules**) or to the explicit Omahomo/System choice.

CLI equivalents:

```bash
OMAHOMO=~/.config/omarchy/plugins/io.github.nayvok.omahomo/bin/omahomo
$OMAHOMO dns show
printf '%s' '{"mode":"managed","remote":["https://1.1.1.1/dns-query"],"direct":["system"]}' | $OMAHOMO dns set --stdin
$OMAHOMO dns test example.com --type A
$OMAHOMO dns flush
```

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
Turning the listener off, and disconnecting, also closes its established
connections. Without that, an app with its own saved SOCKS setting could keep
using an already-open socket after the panel said **Disconnected**; a new
connection is refused immediately.

## Settings and startup

Settings is deliberately small: the profile list, **Add profile**, **Routing**,
**DNS** and **Connect automatically**. **Advanced** holds the local port, TUN
stack and MTU, strict TUN routing, IPv6 and diagnostics.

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
latency. Refreshing the active subscription replaces every server and clears
their delay history; the panel then tests the whole list once, so the numbers
come back without pressing **Test** manually. The exit IP is re-read at the
same time, and a failed read is called out instead of leaving a stale address.

## Keyboard and IPC

The whole panel is keyboard-friendly. The main page and every settings page
use the same cursor.

| Key | Action |
| --- | --- |
| `j` / `k`, arrows | Move through rows on the main page and every settings page |
| `h` / `l` | Move within the header, capture chips, TUN stack and DNS source/presets |
| `Enter` | Toggle, open, select, or start editing the highlighted field |
| `/` | Focus server search (main page) |
| `r` / `t` | Refresh status / test every server (main page) |
| `c` / `d` | Copy the exit IP / disconnect (main page) |
| `s` / `a` | Settings / add profile (main page) |
| `PageUp` / `PageDown` | Scroll the current page |
| `Esc` | Leave a field first, then go back or close the panel |

On Settings, profile details, Routing, DNS, Advanced and the routing editor,
`Enter` on a text field starts editing it; `Esc` returns to the row without
leaving the page.

Right-click the bar icon connects or disconnects; middle-click tests latency.

```bash
OMARCHY_PATH="${OMARCHY_PATH:-/usr/share/omarchy}"
qs ipc -p "$OMARCHY_PATH/shell" call io.github.nayvok.omahomo status
qs ipc -p "$OMARCHY_PATH/shell" call io.github.nayvok.omahomo toggle
```

IPC functions stay read-only or open a panel: `open`, `close`, `toggle`,
`status`, `refresh`, `servers`, `settingsPage`, `advancedPage`, `routingPage`,
`dnsPage`, `addPage`, `activeProfileDetails`, `routingDetailsPage(id)` and
`doctor`.

## Privacy and files

Omahomo has no telemetry. Network access happens only for features you use:

- **Subscriptions** — the URL you paste, fetched with TLS verification, two
  30-second attempts and an 8 MiB body cap.
- **Routing sources** — one 20-second attempt for the URL you paste; the
  accepted YAML is capped at 512 KiB. Subscription and routing URLs must use
  HTTPS, must resolve to public addresses (local, private, shared and other
  non-global destinations are refused), and every redirect is checked before it
  is followed. Direct downloads connect to the address that was checked.
  Helper downloads do not use the shell's proxy environment; a subscription
  profile can opt into the local mihomo proxy. Bodies are parsed, never
  executed.
- **Exit IP** — `https://ipinfo.io/ip` through the tunnel while the panel is
  open and connected.
- **Latency** — `https://www.gstatic.com/generate_204` from mihomo.
- **Rule sets and geo data** — URLs declared by the routing profile, downloaded and refreshed by mihomo. Native provider health-check URLs are also fetched by mihomo. The helper checks the declared URL before rendering it, but mihomo performs the download and follows redirects itself.
- **DNS** — the resolvers you select on the DNS page. Defaults are Cloudflare
  `1.1.1.1`/`1.0.0.1` for bootstrap and node DNS, the system resolver for
  direct traffic, and `https://1.1.1.1/dns-query` through the tunnel. A
  profile's own DNS is used only with **Profile rules** and the **Auto**
  source. **Test** asks mihomo to resolve one name; **Flush** clears the core's
  DNS caches.

Local state:

| Path | Contents |
| --- | --- |
| `~/.config/omarchy-vpn/state.json` | Profiles, settings, runtime state; schema 8, upgrades keep `.vN.bak` |
| `~/.cache/omarchy-vpn/profiles/<profile>.yaml` | One YAML source per profile |
| `~/.config/omarchy-vpn/mihomo/config.yaml` | Generated config, validated with `mihomo -t` |
| `~/.config/omarchy-vpn/mihomo/ctrl.sock` | Controller socket; never on TCP |
| `~/.config/omarchy-vpn/mihomo/ruleset/` | Rule-provider cache owned by mihomo |
| `~/.local/state/omarchy-vpn/` | PID and mihomo log |
| `/usr/local/lib/omahomo/mihomo` | Root-owned copy used by the TUN service; `0755` |
| `/etc/systemd/system/omarchy-vpn.service` | Only when TUN is set up; `0644` |
| `/etc/polkit-1/rules.d/50-omarchy-vpn.rules` | Lets your user start that one unit; `0644` |

Plugin-created state, cache, config and log directories are `0700`; the files
Omahomo creates in them are `0600`. The `mihomo/ruleset/` cache and controller
socket inside the runtime directory are managed by mihomo. Subscription URLs,
share links and routing YAML reach the helper over stdin, not argv, and are not
logged. The full threat model is in [SECURITY.md](SECURITY.md).

## Troubleshooting

**The shield is not in the bar.**
```bash
omarchy-shell shell rescanPlugins
omarchy restart shell
```

**“mihomo not installed”.** Use **Install mihomo** in the panel; it opens a
terminal for the AUR package and the panel updates itself when the install
finishes. If the terminal reports a failure, install `mihomo-bin` manually and
reopen the panel.

**“TUN access is not configured”.** Use **Set up TUN** in the panel; it asks
for your administrator password, writes `omarchy-vpn.service` and starts it.
If only a user-local mihomo is installed, the same button reads **Install
mihomo-bin and set up TUN** and installs `mihomo-bin` in that terminal step
before setup; you can also run `omarchy pkg aur add mihomo-bin` yourself.
Setup prefers `/usr/bin/mihomo` and
`/usr/local/bin/mihomo` over `PATH`, and refuses a core that is not owned by
root, writable by group or others, or inside a directory that is not locked
down by root. A user-local mihomo in `~/.local/bin` is fine for SOCKS5 and the
desktop proxy, but not for TUN. The button disappears when the service is
ready. If the service does not start, run `systemctl status omarchy-vpn` and
`journalctl -u omarchy-vpn -n 50 --no-pager`.

**“The TUN service needs to be set up again”.** The installed
`omarchy-vpn.service` was created by an older release. Run **Set up TUN** (or
`~/.config/omarchy/plugins/io.github.nayvok.omahomo/bin/omahomo setup --install-core`)
once;
TUN is disabled until setup replaces the outdated unit. An active outdated
unit also blocks reconnecting (including autoconnect) until it is replaced.

**A subscription is rejected.** It must return Clash/Mihomo YAML or a
plain/base64 Xray link list. An unsupported line in a link list is skipped;
if no line is usable, Omahomo retries the provider with its mihomo user agent
and may still get a YAML profile.

**The local port is busy.** Change it under Settings → Advanced. Ports below
1024 are rejected.

**Exit IP stays empty.** The probe goes through the selected server. A dead
node, a provider that blocks `ipinfo.io`, or a routing policy that sends that
domain direct can leave it empty; pick another server or run **Diagnostics**.
**DNS Test is unavailable** in **System** mode: switch the DNS source to
**Auto** or **Omahomo** to query through mihomo.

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

A TUN unit is treated as outdated when it runs the user-writable core, keeps
the post-start script, lacks `NoNewPrivileges=true` or `UMask=0077`, or still
carries `CAP_NET_BIND_SERVICE`. After updating from a release that created such
a unit, the setup card appears when you request TUN (or when TUN is already
part of the capture), and Diagnostics flags the unit until you run
**Set up TUN** again (or
`~/.config/omarchy/plugins/io.github.nayvok.omahomo/bin/omahomo setup --install-core`)
once.
While that outdated unit is installed, TUN is not treated as ready even if its
old service is still running, the helper refuses to enable TUN through it, and
connecting through an active outdated unit fails with the same message until
setup replaces it. Setup installs the root-owned-core version. If you used TUN
from any release before 1.9.1, run **Set up TUN** once after updating to install
the narrowed start-only polkit rule and recheck the core path. After updating
mihomo, rerun setup as well so the root-owned copy is refreshed.

`omarchy plugin update` only replaces plugin files owned by your user. The
service unit, its polkit rule and the root-owned core are never rewritten by a
plugin update: Omahomo adds no passwordless root or auto-elevation, so setup
stays an explicit terminal action that asks for your administrator password
once. That is why a unit changed by a security release is detected and
offered for setup again.

To remove the plugin and everything it created:

1. Remove the TUN service, its passwordless polkit rule and the root-owned
   core while the plugin directory still exists. The command asks for your
   administrator password:

   ```bash
   ~/.config/omarchy/plugins/io.github.nayvok.omahomo/bin/omahomo setup --uninstall
   ```

2. Remove the plugin:

   ```bash
   omarchy plugin remove io.github.nayvok.omahomo --yes
   ```

3. Remove the profiles, settings and caches it kept:

   ```bash
   rm -r -- ~/.config/omarchy-vpn ~/.cache/omarchy-vpn ~/.local/state/omarchy-vpn
   ```

Step 1 removes `/etc/systemd/system/omarchy-vpn.service`,
`/etc/polkit-1/rules.d/50-omarchy-vpn.rules` and `/usr/local/lib/omahomo`.
If systemd cannot stop and disable the service, the command aborts before
removing the unit or core. The directories in step 3 contain subscriptions,
links and profiles; nothing deletes them automatically. The mihomo package
itself is not removed.

If the plugin directory is already gone, run these commands instead of step 1.
If the first command fails, stop there; do not continue until the service has
actually stopped:

```bash
sudo systemctl disable --now omarchy-vpn.service
sudo rm -f -- /etc/systemd/system/omarchy-vpn.service /etc/polkit-1/rules.d/50-omarchy-vpn.rules
sudo rm -rf -- /usr/local/lib/omahomo
sudo systemctl daemon-reload
```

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
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md); the dependency inventory and
where to watch for advisories are in [DEPENDENCIES.md](DEPENDENCIES.md).
