# Security

## Reporting a vulnerability

Please report security issues privately through
[GitHub Security Advisories](https://github.com/nayvok/omahomo/security/advisories/new)
for this repository. Do not open a public issue for an exploitable problem
until a fix is available. Include the plugin version, the Omarchy/Quickshell
version, and a minimal reproduction.

## What runs with what privileges

- The QML plugin runs inside the long-lived `omarchy-shell` process with the
  user's full privileges. Plugins are not sandboxed by Omarchy.
- The Python helper (`bin/omahomo`) runs as the user and talks to mihomo over a
  Unix socket in `~/.config/omarchy-vpn/mihomo/`.
- SOCKS5 and the desktop system proxy need no elevated privileges.
- TUN uses `omarchy-vpn.service`, which runs as the invoking user with
  `CAP_NET_ADMIN`, `CAP_NET_RAW` and `CAP_NET_BIND_SERVICE`. `bin/setup-system`
  writes that unit and a polkit rule scoped to one unit and one user; it does
  not grant passwordless root or a wildcard `sudoers` entry.

## Trust boundaries

Subscription bodies, VLESS links, provider titles, routing JSON and routing
URLs are untrusted input. They are parsed with bounded sizes and never
executed. The generated mihomo config is validated before it replaces a
working config; a failed change restores the previous state, config and
profile cache. URLs and VLESS links are passed to the helper over stdin, not
argv, and are not written to logs.

The helper accepts a subscription URL from the user. A malicious provider can
still serve a proxy configuration that routes traffic differently; only add
providers you trust. Provider-supplied routing URLs are fetched and imported;
they are data, not code, but they do change the routing policy.

## Supported versions

Security fixes target the latest release tag. The marketplace listing records
the exact commit that was reviewed; later commits are unverified until they go
through the marketplace verification workflow.
