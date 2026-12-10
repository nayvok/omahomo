# Omarchy VPN

A native VPN control panel for the Omarchy bar, powered by
[mihomo](https://github.com/MetaCubeX/mihomo). It manages a VLESS/Reality
subscription, switches servers without restarting the core, and offers three
capture modes:

| Mode | What it does |
| --- | --- |
| **SOCKS5** | Opens a local mixed SOCKS5 + HTTP port. Apps that point at it (ZeroOmega, curl) use the tunnel; nothing else is redirected. |
| **System proxy** | The same local port plus the desktop proxy (`gsettings`) and proxy environment for newly started apps. Apps that ignore desktop proxy settings keep going direct. |
| **TUN** | A transparent `Meta` tunnel for every app on the machine. Needs a one-time system service setup with `CAP_NET_ADMIN`. |

The bar icon is a custom shield/bolt mark: dim outline when off, accent bolt and
dot when connected, a pulsing bolt while connecting, and an urgent dot on
errors.

## Requirements

- Omarchy with the Quickshell shell.
- `mihomo` and a subscription that returns a Clash/Mihomo YAML profile
  (base64/link subscriptions are detected and rejected with a clear message).
  Install the core with:

  ```bash
  omarchy pkg aur add mihomo-bin clash-geoip
  ```

- `python3`, `curl`, `gsettings` and `systemctl` are part of a normal Omarchy
  install.

## Install

The plugin lives in `~/.config/omarchy/plugins/nayvok.vpn`. Validate and put it
on the bar:

```bash
omarchy plugin validate ~/.config/omarchy/plugins/nayvok.vpn
omarchy bar put nayvok.vpn --before omarchy.network
```

Then open the shield icon. The first-run flow is:

1. **Install core** if mihomo is missing.
2. **Add subscription** — paste the HTTPS URL. It is sent to the helper over
   stdin, stored with mode `0600`, and never placed in shell history or argv.
3. **Set up TUN** if you want TUN. One `sudo` prompt installs
   `omarchy-vpn.service`, a system service that runs mihomo as your user with
   `CAP_NET_ADMIN`/`CAP_NET_RAW`. SOCKS5 and system proxy work without this.
4. Point ZeroOmega at `127.0.0.1:7890` (or change the port in Settings).

The setup helper records the absolute `mihomo` path in
`/etc/systemd/system/omarchy-vpn.service`. If you later move from a local
binary to the packaged core (`/usr/bin/mihomo`), rerun **Set up TUN** so the
unit points at the new path.

Disabling the widget hides the panel but leaves the connection and the service
running. Use the power switch to disconnect, or `sudo systemctl stop
omarchy-vpn.service` to stop the core.

The subscription list is collapsed by default. Click the current server row to
expand a searchable, scrollable list grouped into **Auto**, **Countries**,
**Whitelists** and **Service**.

## Routing

The subscription's proxies are preserved, but its `rules` are replaced with the
RoscomVPN DEFAULT policy: RU/BY and private destinations direct, ads and
Windows telemetry blocked, YouTube/Telegram/GitHub through the VPN, games
direct, everything else through the selected proxy. The rule data is maintained
by the RoscomVPN routing project and fetched as mihomo MRS sets.

The subscription's own routing is not used in this version. For the GruVPN
profile this is not a loss: its only rule is `MATCH`, so it has no split
routing of its own.

## Keyboard

| Key | Action |
| --- | --- |
| `j` / `k` | Move through header → modes → current server → list |
| `h` / `l` | Move within the header or mode pills |
| `Enter` | Toggle connection, pick a mode, expand the list, select a server |
| `/` | Focus server search |
| `r` | Refresh status |
| `t` | Test all server latencies |
| `c` | Copy the exit IP |
| `d` | Disconnect |
| `s` / `a` | Open settings / add subscription |
| `Esc` | Close the list, leave settings, or close the panel |
| `Tab` | Move to the next bar panel |

Right-click the bar icon connects or disconnects. Middle-click tests latency.

## Files and security

- `~/.config/omarchy-vpn/state.json` — subscription URL, settings, runtime
  state; `0600`, directory `0700`.
- `~/.config/omarchy-vpn/mihomo/config.yaml` — generated mihomo config; `0600`.
- `~/.config/omarchy-vpn/mihomo/ctrl.sock` — controller socket; the directory is
  `0700` and the socket is not exposed on TCP.
- `/etc/systemd/system/omarchy-vpn.service` — system service, runs as your user
  with network capabilities; config and cache stay in your home.
- `/etc/polkit-1/rules.d/50-omarchy-vpn.rules` — allows your user to manage only
  that unit without a password prompt.

The helper never executes subscription content. It validates the generated
config with `mihomo -t` before replacing the running one, writes atomically, and
keeps the last good config if validation fails.

## Uninstall

```bash
omarchy plugin remove nayvok.vpn --yes
sudo systemctl disable --now omarchy-vpn.service
sudo rm -f /etc/systemd/system/omarchy-vpn.service
sudo rm -f /etc/polkit-1/rules.d/50-omarchy-vpn.rules
rm -rf ~/.config/omarchy-vpn ~/.cache/omarchy-vpn
```

## Credits

- [mihomo](https://github.com/MetaCubeX/mihomo) — the proxy core.
- [RoscomVPN routing / geosite / geoip](https://github.com/hydraponique/roscomvpn-routing)
  — the DEFAULT routing model and MRS data.
- [Omarchy](https://omarchy.org) — the shell, panel components and visual
  language this plugin builds on.
- [Nerd Fonts](https://www.nerdfonts.com) — glyphs used in the panel.

See `THIRD_PARTY_NOTICES.md` for license details.
