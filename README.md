# Omahomo

A native VPN control panel for the Omarchy bar, powered by
[mihomo](https://github.com/MetaCubeX/mihomo). It runs independent capture
layers (SOCKS5, system proxy and TUN in any combination), keeps several
profiles — subscriptions and single VLESS links — with exactly one active,
applies routing profiles shipped by a subscription or added by hand, and can
bring the connection up when you log in.

The plugin id is `io.github.nayvok.omahomo`. The bar widget is called **VPN**
and lives in the right section of the bar.

## What it does

- **Independent capture layers.** SOCKS5, the desktop system proxy and a
  transparent TUN interface can be enabled together; the choice is saved and
  re-applied on every start.
- **Profiles.** Any number of Clash/Mihomo subscriptions plus one “My servers”
  profile that collects standalone `vless://` links. One profile is active and
  decides the server list and the generated config.
- **Server switching** without restarting the core; latency test for the whole
  profile; search; automatic subscription refresh.
- **Connect at system login** with the last profile, capture layers and node.
- **Honest status.** The panel polls at the configured interval (default 5 s)
  and merges partial responses, so a latency test or a layer change never
  wipes the profile or server list.

## Screenshots

| | |
| --- | --- |
| ![Connected panel](screenshots/main.png) | ![Server list](screenshots/server-list.png) |
| Connected with the current server and traffic | Search and switch servers without leaving the panel |
| ![Settings](screenshots/settings.png) | ![Diagnostics](screenshots/diagnostics.png) |
| Profiles, capture, login and routing | Built-in diagnostics for the core, controller and TUN |

More states: [onboarding](screenshots/onboarding.png),
[error handling](screenshots/error.png),
[settings with diagnostics](screenshots/settings-diagnostics.png), and the
[bar widget](screenshots/bar-widget.png). The marketplace preview is
[`preview.png`](preview.png).

## Requirements

- Omarchy 4.5 / 4.6 or newer with the Quickshell shell.
- `mihomo` installed. The plugin does not bundle it:

  ```bash
  omarchy pkg aur add mihomo-bin clash-geoip
  ```

  The core is expected at `/usr/bin/mihomo` or `~/.local/bin/mihomo`; set
  `OMAHOMO_MIHOMO=/path/to/mihomo` to override.
- `python3`, `curl`, `gsettings` and `systemctl` (all part of a normal Omarchy
  install).
- TUN needs a one-time system service setup with `CAP_NET_ADMIN`; SOCKS5 and
  the system proxy work without it.

## Install

```bash
omarchy plugin add https://github.com/nayvok/omahomo --enable --yes
# optional: place the widget between audio and network
omarchy bar put io.github.nayvok.omahomo --before omarchy.network
```

Then open the shield icon. First-run flow:

1. **Add a profile.** Paste a Clash/Mihomo subscription URL (settings → Add
   profile) or one `vless://` link per line. If the subscription ships a
   routing profile, it is installed and selected automatically. Secrets are
   sent to the helper over stdin and never appear in a process command line.
2. **Connect** with the switch in the panel header. The first connect starts
   the core; if `omarchy-vpn.service` exists it is used, otherwise a
   per-user mihomo process is started.
3. **Set up TUN** if you want transparent capture. A short terminal `sudo`
   session writes `omarchy-vpn.service` (runs as your user with
   `CAP_NET_ADMIN`/`CAP_NET_RAW`) and a polkit rule that lets your user
   start, stop, restart, enable and disable that one unit without a password
   prompt. The panel keeps a **Set up TUN** button visible until this is done.
4. Point apps that do not use TUN or the desktop proxy at
   `127.0.0.1:7890` (the port is configurable in Settings).

## Capture layers

| Layer | What it does |
| --- | --- |
| **SOCKS5** | Opens a mixed SOCKS5 + HTTP listener on `127.0.0.1:<port>`. Apps pointed at it use the tunnel. |
| **System proxy** | The same listener plus the desktop proxy (`gsettings`) and proxy environment for newly started apps. Implies SOCKS5. |
| **TUN** | A transparent `Meta` interface for every app. Needs the system service. |

Combinations are allowed and saved: SOCKS5 + TUN is the usual “local apps plus
everything else” setup; all three work too. At least one layer stays on, SOCKS5
cannot be switched off while the system proxy is on, and TUN is applied last so
a failed TUN setup does not tear down the listener. A failed change rolls the
stack back to the previous layers and the reason is shown in the panel for a
few seconds. The system proxy is intentionally redundant with TUN; the panel
mentions it instead of forbidding it.

## Profiles

**Subscriptions** must return a Clash/Mihomo YAML profile. Link lists and
base64 payloads are rejected with a clear message. Each subscription remembers
its own last node, update interval and traffic/expiry metadata.

**My servers** collects standalone `vless://` links. mihomo supports VLESS as
an outbound protocol, but it does not import `vless://` share links itself; the
helper parses each link and renders the equivalent mihomo YAML. Supported:
Reality, TLS, WS, gRPC and H2 transports, `xtls-rprx-vision` flow. `quic`,
`kcp`, HTTP header transport and malformed links are rejected per line; the
valid lines are still added and the panel reports “added N, errors M”.
Duplicate links are ignored, duplicate names get a ` 2`, ` 3` suffix, and
names are limited to 64 characters.

One profile is active. Switching profiles validates the generated config with
`mihomo -t`, reloads the core, re-applies the capture layers and leaves the
previous profile/state untouched if anything fails. Removing the active
profile activates the next one, or disconnects and writes an idle config when
none is left. “Refresh all” updates every subscription and reports partial
failures.

The active subscription is refreshed in the background when the panel is open
and the profile is older than its `profile-update-interval`.

## Routing

The generated mihomo config has two neutral built-in policies:

- **Through VPN** (default) — every connection goes through the selected
  server; private ranges stay local.
- **Direct** — every connection goes direct; private ranges stay local.

RoscomVPN is not hardcoded as the default. It is an ordinary imported routing
profile: paste the published `INCY/DEFAULT.JSON` raw URL into Settings →
Routing, or add your own URL. Imported profiles are listed under the two
built-in choices; the list grows with as many profiles as you add, so there is
no fixed grid to run out of cells. Adding a profile does not switch the active
policy: click its row to use it. A routing profile delivered by a subscription
is selected automatically when it arrives and the current choice is still the
neutral default.

A subscription can ship its own routing profile exactly the way Happ and INCY
do:

- `routing: <base64 JSON>` — a static Happ/INCY routing profile.
- `autorouting: <url>` or `incy://autorouting/onadd/<url>` — an auto-updating
  profile by URL.
- `://routing/onadd/<base64>` / `incy://routing/onadd/<url>` in the body.

When the panel sees one of these while adding or refreshing a subscription, it
imports the profile, keeps the provider name and update timestamp, and selects
it if the user had not chosen a custom policy yet. Profiles with the same
`Name` are updated in place; a newer `LastUpdated` wins. Removing the
subscription removes the routes that came with it.

The same JSON can be imported by hand from Settings → Routing: a URL (GitHub
blob links are converted to raw), an `incy://`/Happ deeplink, base64, or the
JSON itself. Rules become mihomo `rule-providers` (MRS) plus inline
domain/CIDR rules; `DirectSites`/`DirectIp`, `ProxySites`/`ProxyIp`,
`BlockSites`/`BlockIp`, `GlobalProxy`, `RouteOrder`, DNS servers and
`DnsHosts` are honoured. Xray `.dat` URLs in the profile are not downloaded:
mihomo uses the matching MRS sets from the RoscomVPN or MetaCubeX catalogues.

## Connect at system login

Settings → **At system login** → **Connect automatically**. The trigger is the
start of the Omarchy graphical session (the panel service starts with the
shell), not a system boot: if you log in on another machine or start a second
session, the helper still applies the saved profile, capture layers and node.
On startup the panel calls `omahomo autoconnect`: a non-blocking file lock
makes concurrent bar instances idempotent, an already up connection is left
alone, and the saved node is restored even if the core came up on `AUTO`.
With the toggle off, the connection is restored only if it was on before
logout.

## Keyboard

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
| `a` | Open settings with the subscription field focused |
| `Esc` | Close the list, leave settings, or close the panel |
| `PageUp` / `PageDown` | Scroll the settings page |
| `Tab` | Move to the next bar panel |

Shortcuts are for the main page; while Settings is open, the fields handle
their own keys and `Esc` returns. Disconnecting with `d` needs no confirmation,
but the power switch is always available.

Right-click the bar icon connects or disconnects. Middle-click tests latency.

## Network access and privacy

The plugin has no telemetry and does not send data anywhere by itself. Network
access happens only for features you turn on or use:

- **Subscriptions and routing links** — the URL you paste, fetched with TLS
  verification (plain HTTP is accepted for compatibility), a 30 s total
  deadline, an 8 MiB body cap and a 512 KiB routing-profile cap. Downloaded
  bodies are parsed, never executed. A subscription is refreshed in the
  background only while the panel is open and the profile is older than its
  `profile-update-interval`.
- **Exit IP** — `https://ipinfo.io/ip`, requested through the tunnel by
  `curl` while the panel is open and connected.
- **Latency tests** — `https://www.gstatic.com/generate_204` from mihomo.
- **Routing data** — the built-in policies fetch MRS files from
  `cdn.jsdelivr.net` (MetaCubeX and RoscomVPN catalogues). Imported profiles
  can name their own HTTPS sources.
- **DNS** — the generated config defaults to 77.88.8.8 / 8.8.8.8 for bootstrap,
  `https://77.88.8.8/dns-query` for direct lookups and
  `https://8.8.8.8/dns-query#PROXY` for proxied lookups.

Everything else stays local: state, profiles, configs and the controller
socket are under `~/.config/omarchy-vpn` and `~/.cache/omarchy-vpn`, owned by
your user with `0600` files in `0700` directories.

## Security model

Plugins run unsandboxed inside the long-lived Omarchy shell, and this plugin is
honest about that: it starts and controls a network core, and TUN setup writes
one systemd unit plus one scoped polkit rule. The helper itself runs as your
user; only the systemd service carries `CAP_NET_ADMIN`/`CAP_NET_RAW`. The
polkit rule names one unit and one user, not a wildcard. State and profile
files are private, subscription URLs and VLESS links travel over stdin (not
argv), shell commands use argument arrays rather than interpolation, and the
generated config is validated with `mihomo -t` before it replaces a working
one. A failed change rolls back the previous config and cache.

This is not a security sandbox: treat a subscription URL as code from its
provider, and review the source before installing any plugin. The marketplace
listing is not a security review.

## Files and security

Service names and data paths are kept from the previous `nayvok.vpn` release so
that a live connection keeps working across the upgrade:

- `~/.config/omarchy-vpn/state.json` — profiles (URLs, manual links), routing
  profiles, settings, runtime state; `0600` in a `0700` directory. Schema
  version 3; upgrades from version 1 create `state.json.v1.bak` /
  `state.json.v2.bak`.
- `~/.cache/omarchy-vpn/profiles/<profile>.yaml` — one YAML source per profile,
  `0600`; the legacy `subscription.yaml` is only read for migration.
- `~/.config/omarchy-vpn/mihomo/config.yaml` — generated mihomo config, `0600`,
  validated with `mihomo -t` before it replaces the running one.
- `~/.config/omarchy-vpn/mihomo/ctrl.sock` — Unix controller socket; never
  exposed on TCP.
- `/etc/systemd/system/omarchy-vpn.service` — system service, runs as your user
  with network capabilities.
- `/etc/polkit-1/rules.d/50-omarchy-vpn.rules` — lets your user manage
  `omarchy-vpn.service` only (start/stop/restart, enable/disable), without a
  password prompt.

URLs and UUIDs go to the helper over stdin; they are never placed in argv,
shell history or logs. Subscription bodies are never executed. The generated
config is written atomically and the last good config stays in place if
validation fails.

### Upgrading from the `nayvok.vpn` plugin id

The service unit is written at install time and its `ExecStartPost` points at
the plugin directory that ran `bin/setup-system`. If you upgrade from the old
`nayvok.vpn` directory, rerun the setup once so the unit points at
`~/.config/omarchy/plugins/io.github.nayvok.omahomo`:

```bash
~/.config/omarchy/plugins/io.github.nayvok.omahomo/bin/setup-system
```

Until then the release leaves a small compatibility shim in
`~/.config/omarchy/plugins/nayvok.vpn/bin/wait-and-reconcile`; the shim has no
manifest and is ignored by the plugin registry. The bar entry, plugin id and
widget module name change to `io.github.nayvok.omahomo`.

## Development

The repository is the working copy; install it as a symlink:

```bash
omarchy plugin remove nayvok.vpn --yes   # when migrating from the old id
ln -s ~/Projects/omahomo ~/.config/omarchy/plugins/io.github.nayvok.omahomo
omarchy plugin enable io.github.nayvok.omahomo --after omarchy.audio
```

Quickshell's inotify watcher does not follow symlinks, so edits in
`~/Projects/omahomo` are not picked up automatically. Use:

```bash
omarchy-shell shell reloadPlugins
```

If the widget still shows the old code (Quickshell keeps compiled QML types
cached for a symlinked plugin), restart the shell instead:

```bash
omarchy restart shell
```

When even a restart appears to render the previous build, clear the shell's
QML disk cache once and restart again:

```bash
rm -rf ~/.cache/quickshell/qmlcache
omarchy restart shell
```

Validation and tests:

```bash
omarchy plugin validate ~/Projects/omahomo
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
node tests/model.test.js
omarchy agent look plugin ~/Projects/omahomo   # screenshot + QML errors
```

`qmllint` ships with Qt 6 but is not on `PATH` in a normal Omarchy install:

```bash
/usr/lib/qt6/bin/qmllint -I /usr/share/omarchy/shell BarWidget.qml Service.qml
```

The QML checks are this linter, `omarchy plugin validate`, the `look plugin`
run above and the shell journal:

```bash
journalctl --user -t omarchy-shell -f
```

The Python helper takes `status`, `connect`, `disconnect`,
`capture show|set|toggle`,
`profile list|use|remove|refresh|refresh-all|add-url|add-link|remove-node`,
`routing list|set|import|remove|refresh`, `autoconnect`, `doctor`, `logs` and
more; run `bin/omahomo --help` for the full list. `bin/omarchy-vpnctl` is a
compatibility shim for old scripts and unit files.

## Uninstall

```bash
omarchy plugin remove io.github.nayvok.omahomo --yes
sudo systemctl disable --now omarchy-vpn.service
sudo rm -f /etc/systemd/system/omarchy-vpn.service
sudo rm -f /etc/polkit-1/rules.d/50-omarchy-vpn.rules
rm -rf ~/.config/omarchy-vpn ~/.cache/omarchy-vpn ~/.local/state/omarchy-vpn
rm -rf ~/.config/omarchy/plugins/nayvok.vpn   # old-id shim, if present
```

## Credits

- [mihomo](https://github.com/MetaCubeX/mihomo) — the proxy core.
- [RoscomVPN routing / geosite / geoip](https://github.com/hydraponique/roscomvpn-routing)
  — the DEFAULT routing model and MRS data.
- [Omarchy](https://omarchy.org) — the shell, panel components and visual
  language this plugin builds on.
- [Nerd Fonts](https://www.nerdfonts.com) — glyphs used in the panel.

See `THIRD_PARTY_NOTICES.md` for license details.
