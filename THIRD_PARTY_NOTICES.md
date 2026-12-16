# Third-party notices

## mihomo

The plugin runs the user's installation of
[mihomo](https://github.com/MetaCubeX/mihomo), which is licensed under the
GNU General Public License v3.0. The plugin does not bundle, pin or update
the binary.

## Routing and rule data

Routing profiles may download rule sets and geo data from URLs chosen by the
user or declared by the profile. Those files are fetched by mihomo, are not
bundled in this repository, and remain under the terms of their publishers.
Omahomo has no built-in catalogue URL and does not redistribute rule data.

## Quickshell

The plugin runs inside the user's [Quickshell](https://quickshell.org/)
installation and is not bundled with it. Quickshell is licensed under the
GNU Lesser General Public License v3.0; see
https://github.com/quickshell-mirror/quickshell.

## Omarchy

Panel components, theme tokens and interaction patterns follow the Omarchy
shell, licensed under the MIT license. See https://github.com/omacom/omarchy.

## Nerd Fonts

Glyphs used for actions and status come from Nerd Fonts, licensed under the
SIL Open Font License 1.1. No font files are bundled; the glyphs use the
user's installed Nerd Font. See https://www.nerdfonts.com.

## Python

The helper (`bin/omahomo`, `lib/omahomo/`) uses only the Python 3 standard
library. Python is not bundled; the Python Software Foundation License
Version 2 applies. See https://docs.python.org/3/license.html.

## mihomo API

The controller is spoken to over its local HTTP API using Python's standard
library. No third-party Python packages are required.

## System tools

The plugin invokes tools installed by the OS or Omarchy but does not bundle
or redistribute them: curl, gsettings (GLib), systemctl and journalctl
(systemd), hyprctl (Hyprland), dbus-update-activation-environment (D-Bus),
wl-copy (wl-clipboard), the `omarchy` CLI and terminal launcher (including
its `yay`/`pacman` AUR install path), sudo, bash/sh, and GNU
coreutils/util-linux. Their own licenses apply.
