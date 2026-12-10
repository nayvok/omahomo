# Third-party notices

## mihomo

The plugin runs the user's installation of
[mihomo](https://github.com/MetaCubeX/mihomo), which is licensed under the
GNU General Public License v3.0. The plugin does not bundle the binary.

## RoscomVPN routing and rule data

The generated DEFAULT routing policy follows the published RoscomVPN routing
model. Rule data is fetched at runtime from:

- https://github.com/hydraponique/roscomvpn-routing
- https://github.com/hydraponique/roscomvpn-geosite
- https://github.com/hydraponique/roscomvpn-geoip

Those projects publish their own terms and licensing. No rule data is bundled
in this repository.

## Omarchy

Panel components, theme tokens and interaction patterns follow the Omarchy
shell, licensed under its project license. See https://github.com/omacom/omarchy.

## Nerd Fonts

Glyphs used for actions and status come from Nerd Fonts, licensed under the
SIL Open Font License 1.1. See https://www.nerdfonts.com.

## Protobuf / mihomo API

The controller is spoken to over its local HTTP API using Python's standard
library. No third-party Python packages are required.
