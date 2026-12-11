# Third-party notices

## mihomo

The plugin runs the user's installation of
[mihomo](https://github.com/MetaCubeX/mihomo), which is licensed under the
GNU General Public License v3.0. The plugin does not bundle the binary.

## MetaCubeX rule data

Routing profiles that use `geosite:` or `geoip:` download per-category MRS
files at runtime from
[MetaCubeX/meta-rules-dat](https://github.com/MetaCubeX/meta-rules-dat). That
project publishes its own terms and licensing. No rule data is bundled in this
repository.

## RoscomVPN routing and rule data

Profiles that explicitly point at RoscomVPN geo data may use
[roscomvpn-geosite](https://github.com/hydraponique/roscomvpn-geosite) and
[roscomvpn-geoip](https://github.com/hydraponique/roscomvpn-geoip). The
[roscomvpn-routing](https://github.com/hydraponique/roscomvpn-routing) project
is the routing model/reference, not a runtime download. Those projects publish
their own terms and licensing. No rule data is bundled in this repository.
Categories not published by RoscomVPN fall back to MetaCubeX.

## Omarchy

Panel components, theme tokens and interaction patterns follow the Omarchy
shell, licensed under the MIT license. See https://github.com/omacom/omarchy.

## Nerd Fonts

Glyphs used for actions and status come from Nerd Fonts, licensed under the
SIL Open Font License 1.1. See https://www.nerdfonts.com.

## mihomo API

The controller is spoken to over its local HTTP API using Python's standard
library. No third-party Python packages are required.
