# Omahomo

A VPN control panel for the Omarchy bar. Keep Clash/Mihomo subscriptions,
local YAML profiles and standalone servers in one panel, switch servers
without restarting the core, and choose how traffic is captured — SOCKS5, the
desktop proxy, TUN, or any combination.

![The Omahomo panel connected to a VPN, showing the exit IP, capture modes and selected server](preview.png)

The plugin adds a **VPN** shield to the right side of the bar. Plugin id:
`io.github.nayvok.omahomo`. Built for **Omarchy 4.5 / 4.6+** and
[Quickshell](https://quickshell.org/).

## What you get

**A VPN panel that stays out of the way.** Open the shield, see the current
server and exit IP, and get on with your day. The panel has no daemon of its
own: mihomo is the core, and the helper only tells it what to do.

- **Profiles, not loose links.** Keep several subscriptions and one “My
  servers” profile for manual server links. Exactly one profile is active.
- **Any link your provider gives you.** Subscriptions use the provider's full
  Xray link list when it is available and fall back to Clash/Mihomo YAML; the
  manual profile accepts VLESS, VMess, Trojan, Shadowsocks, Hysteria2 and TUIC
  share links.
- **Three capture layers, independently.** SOCKS5, the desktop system proxy
  and a transparent TUN interface can be combined or turned off one by one.
- **Server switching without a restart.** Search, test latency, and pick a
  server from the provider’s own order. The last server comes back after a
  restart.
- **Login is a setting, not a surprise.** Turn on *Connect automatically* and
  Omahomo reconnects with the last profile and server when your session
  starts.
- **Honest state.** A partial response from a latency test or layer change
  never wipes the profile or server list.

![The connected panel with the current server, exit IP and capture layers](screenshots/main.png)

## Requirements

- **Omarchy 4.5 / 4.6+** with the Quickshell shell.
- **mihomo** installed. The plugin does not bundle or build it:

  ```bash
  omarchy pkg aur add mihomo-bin clash-geoip
  ```

  Omahomo looks for `mihomo` on `PATH`, then `/usr/bin/mihomo` and
  `~/.local/bin/mihomo`. Set `OMAHOMO_MIHOMO=/path/to/mihomo` to override.
- `python3`, `curl`, `gsettings` and `systemctl` — all part of a normal
  Omarchy install.
- For TUN: a one-time system service setup with `CAP_NET_ADMIN` and
  `CAP_NET_RAW`. SOCKS5 and the desktop proxy work without it.

## Install

```bash
omarchy plugin add https://github.com/nayvok/omahomo --enable --yes
omarchy restart shell
```

Then click the shield in the bar. If you do not see it, see
[Troubleshooting](#troubleshooting).

## First connect

1. **Add a profile.** Open Settings → **Add profile** and paste anything:
   a Clash/Mihomo subscription URL, one or more share links (`vless://`,
   `vmess://`, `trojan://`, `ss://`, `hysteria2://`, `tuic://`) or a YAML
   profile. The field recognises the type while you type; there is no mode to
   choose first.
2. **Connect** with the switch in the panel header. The first connect starts
   the core; if `omarchy-vpn.service` exists it is used, otherwise a per-user
   mihomo process starts.
3. **Set up TUN** if you want transparent capture. A **Set up TUN** button
   stays visible in the panel until TUN access is configured.
4. **Point apps at the tunnel.** In SOCKS5 mode, apps that do not use the
   desktop proxy should use `127.0.0.1:7890` — the port is configurable in
   Settings. TUN needs no per-app configuration.

![The add page accepts a subscription URL, any supported share link or a YAML profile](screenshots/onboarding.png)

## Capture layers

| Layer | What it does |
| --- | --- |
| **SOCKS5** | Opens a mixed SOCKS5 + HTTP listener on `127.0.0.1:<port>`. Apps pointed at it use the tunnel. |
| **System proxy** | The same listener plus the desktop proxy (`gsettings`) and proxy environment for newly started apps. Implies SOCKS5. |
| **TUN** | A transparent `Meta` interface for every app. Needs the system service. |

The layers are independent, but not arbitrary: at least one stays on, the
system proxy cannot be enabled without the local listener, and TUN is applied
last so a failed TUN setup does not tear down the listener. A failed change
rolls the stack back to the previous layers and shows the reason in the panel.

System proxy and TUN overlap by design; the panel says so instead of
forbidding the combination. The usual setups are SOCKS5 alone, SOCKS5 + system
proxy, or SOCKS5 + TUN.

## Profiles

**Subscriptions** may return a Clash/Mihomo YAML profile or an Xray link list,
plain or base64. Omahomo asks for the link list first because some providers
only include transports such as XHTTP there, and falls back to the mihomo YAML
when the list cannot be parsed. Both become the same local mihomo source, so
the rest of the app does not care which one the provider chose. Each
subscription remembers its own last server, update interval and
traffic/expiry metadata. The interval comes from the provider's
`profile-update-interval` header when it is valid; otherwise Omahomo uses 6
hours.

A subscription is **managed** by default: Omahomo uses its servers, but builds
its own `PROXY`/`AUTO` groups and route rules. The provider's YAML may contain
its own groups and rules; those are not applied while a routing profile is
selected. Routing is a separate set of standalone profiles, described below,
not a provider setting. Omahomo always overrides ports, TUN, the controller and
other security-sensitive keys.

**Local YAML** is added through the same field: paste a profile and Omahomo
stores it. A file with only `proxies:` starts managed. A full profile
(`proxies` + groups/rules/DNS) keeps its own groups and rules by default, so
the Routing page warns that its YAML overrides routing profiles; selecting a
routing profile there switches it back to managed. Local profiles can be
edited later; a subscription's YAML stays an implementation detail, so its
details page shows traffic and expiry instead of a read-only copy.

**My servers** collects standalone share links. mihomo can speak these
protocols but does not import share links itself, so Omahomo parses each link
into the equivalent mihomo YAML. Supported: VLESS (Reality, TLS, WS, gRPC, H2,
XHTTP, `xtls-rprx-vision`), VMess (WS/gRPC/H2/TLS), Trojan (WS/gRPC/H2/XHTTP),
Shadowsocks
(SIP002 and legacy, without plugins), Hysteria2 and TUIC v5. Malformed lines
are reported without discarding the valid ones; duplicates are ignored,
duplicate names get a numeric suffix, and names are capped at 64 characters.
Every server row shows its protocol, transport and security under the name
(for example `VLESS · TCP · REALITY`), so a list with mixed protocols is
readable at a glance.

One profile is active. Switching profiles validates the generated config with
`mihomo -t`, reloads the core, re-applies the capture layers, and restores the
previous profile and config if anything fails. Removing the active profile
activates the next one, or disconnects and writes an idle config when none is
left. “Refresh all” updates every subscription and reports partial failures.

![Server search and switching, without leaving the panel](screenshots/server-list.png)

## Routing

A routing profile is a standalone rule set: it decides what goes through the
VPN, what goes direct and what is blocked. It is not tied to a provider and is
not a provider setting. Base profiles are always present:

- **Through VPN** — everything through the selected server, private ranges
  stay local.
- **Direct** — everything direct, private ranges stay local.

Profiles can also be imported. A subscription may ship one in its metadata;
it then appears under its provider name (for example, RoscomVPN). A refresh
that no longer carries routing metadata does not delete the last known
profile: the response may be partial or the metadata may have failed to load.
A changed profile is updated in place; a new or renamed one is added. What
happens to the current choice is set under **Subscription routing**:

- **Automatically** — switch to the new profile when the current choice is
  still the untouched default, or when it belongs to the same subscription.
  A profile running its YAML's own rules is left alone.
- **Ask** — import the profile and show a proposal at the top of the Routing
  page; nothing changes until you choose **Switch to it**.
- **Keep current** — import the profile but never switch or ask.

The Routing page lists every profile with the current one marked by a radio
button; the settings row shows the current choice, and a pending proposal is
highlighted there. Selecting a profile does not change the server or
subscription. Each profile opens a details page with its source and its rules
grouped by action: **Direct**, **Through VPN** and **Block**, with domains and
IP addresses in separate lists. Direct and URL profiles can be refreshed or
deleted; locally created profiles can also be edited. There is no separate
**Use** action: the profile is chosen in the Routing list.

**Create a profile** opens a full editor, like the one used for profiles. It
has a name, a switch for what happens to unmatched traffic, and the same three
rule groups. Each group expands to **Domains** and **IP addresses** fields,
one rule per line. Entries accept `domain:`, `full:`, `keyword:`, `geosite:`,
`geoip:`, IP addresses and CIDR ranges. Saving an existing profile updates it
in place; the profile id, DNS fields and route order are preserved.

Happ, Incy, 3x-ui and Remnawave share routing profiles as Happ/INCY JSON
(`DirectSites`, `ProxySites`, `BlockSites`, IP lists, route order and DNS),
delivered through the `Routing`/`autorouting` headers, a `Routing-Enable`
flag, or `happ://routing/add/...` / `incy://routing/onadd/...` body lines.
Omahomo reads that JSON and renders it as mihomo rule-providers and rules; it
does not run Xray. A profile is refreshed when its subscription refreshes, and
a duplicate identical profile is not added twice. `Routing-Enable: false`
stops updating the profile but does not delete the rules already stored.

If a profile was explicitly switched to its YAML's own groups and rules (a
legacy mode available through the helper), the Routing page shows a warning:
those rules override every routing profile. Selecting any routing profile
switches that profile back to managed mode and applies the selected rules.

![Routing profiles: base profiles, imported profiles and the subscription-routing setting](screenshots/routing.png)

![Routing profile details: rules grouped by action, with domains and IP addresses](screenshots/routing-details.png)

![Routing profile editor: name, unmatched-traffic switch and three rule groups](screenshots/routing-editor.png)

## Settings

The settings page is deliberately small. It shows the profile list, one
**Add profile** button, and a **Connection** group with two rows:
**Routing** (current policy on the right) and **Connect automatically**.
**Advanced** holds the local port, TUN stack and MTU, provider DNS, the strict
TUN route, an IPv6 switch, and diagnostics; changing the port or TUN options
restarts the core and briefly drops the connection.

Adding a profile is one page with one paste field and one **Add** button. The
field detects a subscription URL, server links or YAML and shows what it found
before you submit. Subscription auto-update, the per-profile interval, server
count, traffic, expiry, last update time and the provider page live in the
profile's details; local YAML profiles have their editor there. Omahomo writes
the ports, TUN, controller and DNS itself, so the provider YAML's ports are
not used and subscription YAML is not shown. Routing is not mixed into
provider settings: it has its own row and its own page.

![Settings: the profile, Add profile, the Routing row and the connection options](screenshots/settings.png)

Profile details hold the per-profile controls: name, server count,
subscription traffic and expiry, last update time, auto-update and its
interval, refresh, the provider page, and delete. A managed subscription does
not expose its YAML there; only local YAML profiles have the editor.

![Profile details: subscription traffic, expiry, auto-update and interval](screenshots/profile.png)

## At system login

Settings → **Connection** → **Connect automatically**.

The trigger is the start of your Omarchy graphical session, not a system boot.
On startup Omahomo calls `omahomo autoconnect`: a file lock makes concurrent
bar instances harmless, an already connected core is left alone, and the
saved server is restored even if the core came up on `AUTO`. With the toggle
off, the connection is restored only if it was on before logout.

## Keyboard and IPC

The panel is keyboard-friendly on the main page.

| Key | Action |
| --- | --- |
| `j` / `k` (or arrows) | Move through header → capture chips → current server → list |
| `h` / `l` | Move within the header or between capture chips |
| `Enter` | Toggle a chip, the power switch or the gear; expand the list; select a server |
| `/` | Focus server search |
| `r` | Refresh status |
| `t` | Test latency for every server |
| `c` | Copy the exit IP |
| `d` | Disconnect |
| `s` | Open settings |
| `a` | Open the add-profile page |
| `PageUp` / `PageDown` | Scroll the settings page |
| `Esc` | Close the list, leave settings, or close the panel |
| `Tab` | Move to the next bar panel |

Right-click the bar icon connects or disconnects. Middle-click tests latency.

The panel also exposes a small IPC surface:

```bash
qs ipc -p "$OMARCHY_PATH/shell" call io.github.nayvok.omahomo status
qs ipc -p "$OMARCHY_PATH/shell" call io.github.nayvok.omahomo toggle
qs ipc -p "$OMARCHY_PATH/shell" call io.github.nayvok.omahomo servers
```

Functions: `open`, `close`, `toggle`, `connect`, `disconnect`, `status`,
`refresh`, `servers`, `settingsPage`, `advancedPage`, `routingPage`,
`addPage`, `activeProfileDetails`, `doctor`.

## Network access and privacy

Omahomo has no telemetry and sends nothing anywhere by itself. Network access
happens only for features you use:

- **Subscriptions and routing links** — the URL you paste, with TLS
  verification, a 30-second total deadline, an 8 MiB body cap and a 512 KiB
  routing-profile cap. Plain HTTP is accepted for compatibility. Downloaded
  bodies are parsed, never executed. The bar checks for due subscriptions every
  15 minutes even while the panel is closed; each profile keeps its own
  interval. ETag/Last-Modified are sent when the provider supplies them, and a
  `304` leaves the cached profile untouched.
- **Exit IP** — `https://ipinfo.io/ip`, requested through the tunnel while the
  panel is open and connected.
- **Latency tests** — `https://www.gstatic.com/generate_204` from mihomo.
- **Routing data** — MRS catalogues from `cdn.jsdelivr.net`; imported profiles
  may name their own sources. `geosite:` and `geoip:` tokens become one
  mihomo rule-provider per category, not a monolithic `.dat` file. MetaCubeX
  is the default catalogue; profiles that point at RoscomVPN switch to its
  Russian rule sets, with a per-name fallback to MetaCubeX. mihomo downloads
  each category on first use, caches it under
  `~/.config/omarchy-vpn/mihomo/ruleset/` and refreshes it on the provider's
  interval.
- **DNS** — the generated config uses 77.88.8.8 / 8.8.8.8 for bootstrap,
  `https://77.88.8.8/dns-query` for direct lookups and
  `https://8.8.8.8/dns-query#PROXY` for proxied lookups.

State, profiles, generated configs and the controller socket stay local:
`~/.config/omarchy-vpn` and `~/.cache/omarchy-vpn`, owned by your user, with
`0600` files inside `0700` directories.

## Files and permissions

- `~/.config/omarchy-vpn/state.json` — profiles, settings and runtime state.
  Schema version 4; upgrades create `state.json.v1.bak`, `.v2.bak` or
  `.v3.bak` as needed.
- `~/.cache/omarchy-vpn/profiles/<profile>.yaml` — one YAML source per
  profile.
- `~/.config/omarchy-vpn/mihomo/config.yaml` — generated mihomo config,
  validated with `mihomo -t` before it replaces a working one.
- `~/.config/omarchy-vpn/mihomo/ctrl.sock` — the controller socket; never
  exposed on TCP.
- `/etc/systemd/system/omarchy-vpn.service` — only when you set up TUN. Runs as
  your user with `CAP_NET_ADMIN` and `CAP_NET_RAW`.
- `/etc/polkit-1/rules.d/50-omarchy-vpn.rules` — lets your user start, stop,
  restart, enable and disable that one unit without a password prompt.

Subscription URLs and server links go to the helper over stdin, not argv.
Downloaded content is never executed. A failed change restores the previous
config and profile cache. The full threat model and reporting instructions are
in [SECURITY.md](SECURITY.md).

## Troubleshooting

**The shield is not in the bar.**
```bash
omarchy-shell shell rescanPlugins
omarchy restart shell
```

**“mihomo not installed”.** Install the core from Requirements, then reopen
the panel.

**“TUN access is not configured”.** Open the panel and use **Set up TUN**. It
opens a terminal for the one-time `sudo` setup; the button disappears when TUN
is ready.

**A subscription is rejected.** Check that the provider returns a Clash/Mihomo
YAML profile or a plain/base64 Xray link list. A link list with an unsupported
transport is rejected as a whole; add its individual supported links to **My
servers** instead.

**The local port is busy.** Change it under Settings → Advanced → Local port.
Ports below 1024 are not accepted.

**Something else is wrong.** Open Settings → Advanced → **Diagnostics** and
run the checks. The panel’s error banner says what failed and **Settings** takes you to
the controls. From a terminal:

```bash
~/.config/omarchy/plugins/io.github.nayvok.omahomo/bin/omahomo doctor
~/.config/omarchy/plugins/io.github.nayvok.omahomo/bin/omahomo logs
journalctl --user -t omarchy-shell -n 100 --no-pager
```

![Diagnostics for the core, controller, config and TUN](screenshots/diagnostics.png)

![An error state; the banner says what failed and Settings opens the controls](screenshots/error.png)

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

The user files contain subscriptions, server links and local YAML profiles.
The mihomo package is not removed.

## Development

The repository is the working copy; install it as a symlink:

```bash
omarchy plugin remove nayvok.vpn --yes   # only when migrating from the old id
ln -s ~/Projects/omahomo ~/.config/omarchy/plugins/io.github.nayvok.omahomo
omarchy plugin enable io.github.nayvok.omahomo --after omarchy.audio
```

Quickshell’s inotify watcher does not follow symlinks, so restart the shell
after edits:

```bash
omarchy restart shell
```

If the old QML still renders, clear the shell cache once:

```bash
rm -rf ~/.cache/quickshell/qmlcache
omarchy restart shell
```

Checks:

```bash
omarchy plugin validate ~/Projects/omahomo
/usr/lib/qt6/bin/qmllint -I /usr/share/omarchy/shell BarWidget.qml Service.qml
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
node tests/model.test.js
omarchy agent look plugin ~/Projects/omahomo
```

The helper is stdlib-only Python. `bin/omahomo --help` lists the commands;
`bin/omarchy-vpnctl` is a compatibility shim for older scripts and unit files.
The tests mock mihomo, systemd and `gsettings`; nothing in the suite touches
the network or your live state.

## Credits

- [mihomo](https://github.com/MetaCubeX/mihomo) — the proxy core.
- [MetaCubeX rule data](https://github.com/MetaCubeX/meta-rules-dat) — MRS
  catalogues used by the routing profiles.
- [Omarchy](https://omarchy.org) — the shell, panel components and visual
  language.
- [Nerd Fonts](https://www.nerdfonts.com) — glyphs used in the panel.

See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for license details.

## License

MIT — see [LICENSE](LICENSE).
