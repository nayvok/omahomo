# Marketplace submission

Status: **prepared, not submitted.** Submit only after the owner confirms the
repository ownership and the checklist below. The marketplace validates the
exact pushed commit, not the working tree.

## Pre-flight

```bash
omarchy plugin validate .
/usr/lib/qt6/bin/qmllint -I /usr/share/omarchy/shell BarWidget.qml Service.qml
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
node tests/model.test.js
```

The repository root contains `manifest.json` (schema 1), `README.md`,
`LICENSE`, `preview.png` and no symlinks. Version / tag / commit must match.

## Issue

**Title:** `[Plugin]: Omahomo`

**Body:**

```markdown
### Repository URL
https://github.com/nayvok/omahomo
### Category
System
### Tags
bar, vpn, security
### Suggest a missing tag
_No response_
### Maintainer notes
Plugin ID io.github.nayvok.omahomo, version 1.2.0, tag v1.2.0 at the pushed commit (`git rev-parse HEAD`).

mihomo is an external dependency, not bundled: install with
`omarchy pkg aur add mihomo-bin clash-geoip`. SOCKS5 and the desktop proxy work
without privileges; TUN uses a one-time setup started from the panel. That
script writes /etc/systemd/system/omarchy-vpn.service (Type=simple,
User=<invoking user>, CapabilityBoundingSet/AmbientCapabilities =
CAP_NET_ADMIN CAP_NET_RAW CAP_NET_BIND_SERVICE, UMask=0077,
Restart=on-failure) and /etc/polkit-1/rules.d/50-omarchy-vpn.rules, which grants
org.freedesktop.systemd1.manage-units for that one unit to that one user.
Both files and their removal are documented in README "Files and security"
and "Uninstall". Please add the manual-setup label: mihomo is a separate
package and TUN needs that terminal step.

Expected security-baseline capabilities, no findings: installer
(bin/setup-system), privilege (sudo in setup-system and README), and
service-management (systemctl + the unit). There is no curl-pipe-shell, no
remote git execution, no sudoers modification, and no PID read from a shared
/tmp path (the helper PID lives under $XDG_STATE_HOME/omarchy-vpn, owner-only).

Network access: user subscription and routing URLs over http(s) with an 8 MiB
body cap, 30 s total deadline, TLS verification, bounded node/rule counts and
no execution of downloaded content; routing data comes from cdn.jsdelivr.net /
raw.githubusercontent.com; exit IP is read from https://ipinfo.io/ip through
the tunnel; latency tests hit https://www.gstatic.com/generate_204.
Subscriptions refresh in the background only while the panel is open. URLs and
VLESS links are passed to the helper over stdin, never argv or logs; state and
generated configs are 0600 in 0700 directories. A preview.png is included.
### Submission checklist
- [x] The repository is public and contains installation and removal instructions.
- [x] I have documented the plugin license and any external dependencies.
- [x] I confirm that I own or have permission to submit this plugin and its preview assets.
- [x] The plugin does not overwrite user configuration without explicit consent.
- [x] I understand that approval is for listing and is not a security review.
```

## Expected outcome

Structural validation should pass. The security baseline should report
`review-required` (installer, privilege, service-management), not `passed`;
publication then needs a maintainer attestation for the exact SHA. The plugin
does not qualify for `passed` while it writes a systemd unit and a polkit rule.

The listing should carry `manual-setup` because mihomo is a separate package
and TUN needs a terminal `sudo` step.
