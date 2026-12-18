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
  `CAP_NET_ADMIN` and `CAP_NET_RAW`. `bin/setup-system` requires a root-owned
  mihomo, preferring `/usr/bin/mihomo` and `/usr/local/bin/mihomo` over `PATH`,
  and copies it to `/usr/local/lib/omahomo/mihomo`, so replacing a user-writable
  file cannot change what the service executes. It refuses a core not owned by
  root, writable by group or others, or located below a directory that is not
  owned and locked down by root, and writes a polkit rule scoped to one unit,
  one user and the `start` verb. A unit that runs the user-writable core, keeps
  the post-start script, lacks `NoNewPrivileges=true` or `UMask=0077`, or
  carries `CAP_NET_BIND_SERVICE` is detected as outdated, reported by
  Diagnostics and treated as not ready even while its old process still runs;
  the helper refuses to start it or enable TUN through it, and re-running setup
  replaces it. It does not grant passwordless root or a wildcard `sudoers`
  entry. The service executes the root-owned copy at
  `/usr/local/lib/omahomo/mihomo`; after a mihomo package update that copy is
  only refreshed by running setup again. Plugin updates run as the user and
  never rewrite the root-owned unit, polkit rule or core copy; setup is the
  only path that does, and it requires explicit sudo authentication.
  `omahomo setup --install-core`, launched only by an explicit panel action or
  terminal command, runs the standard `omarchy pkg aur add mihomo-bin` in the
  user's terminal before setup; it adds no passwordless privilege. An enable
  request waiting for the service's capabilities stays bounded by the prompt
  timeout, so a later capability change does not arm capture after the
  request expired.
- The dependency inventory, trust boundaries and advisory feeds for mihomo,
  Quickshell, Omarchy and OS-provided tools are in
  [DEPENDENCIES.md](DEPENDENCIES.md). Omahomo bundles none of them and has no
  update server; they are updated by the user or the OS package manager.

## Trust boundaries

Subscription bodies, share links, provider titles, routing YAML and routing
URLs are untrusted input. They are parsed with bounded sizes and never
executed. The generated mihomo config is validated before it replaces a
working config; a failed config or profile change restores the previous state,
generated config and profile cache. Live capture layers are rolled back
best-effort, and a failed teardown is reported. URLs and share links are passed
to the helper over stdin, not argv, and are not written to logs.

Untrusted profile blocks (`proxies`, `proxy-groups`, `rules`, `rule-providers`
and `dns`) may only contain indented content, comments and, for sequence
blocks, column-zero `-` list items. A quoted, spaced or explicit top-level key
written inside another block is rejected before rendering, and the rendered
document is checked again for top-level keys, duplicates and document markers.

The helper accepts a subscription URL from the user over HTTPS only. It resolves
the host, refuses local, private, shared, link-local and other non-global
addresses, and connects direct downloads to the validated address rather than
resolving the name a second time. Redirect targets are checked and resolved
before each hop. Inherited `http_proxy`/`https_proxy` settings are ignored;
when a profile opts into the local mihomo proxy, the validated target IP is
sent in the CONNECT request while TLS SNI, certificate verification and the
HTTP request Host header keep the original hostname, so the proxy does not
resolve the subscription name independently. A malicious provider can still
serve a proxy configuration that routes traffic differently; only add
providers you trust.

Rule-provider downloads and their redirects, and native provider proxy-group
health-check URLs, are fetched by mihomo itself and are not checked by the
helper. Native mode keeps the provider's own health-check URLs, so treat that
mode as provider-trusted routing configuration. The helper checks the declared
rule-provider URL's scheme and host text before rendering it.

Every helper response is capped at 4 MiB. A larger document is replaced by a
short error instead of being streamed into the long-lived shell process.

The shell never uses `StdioCollector`. Each helper process is read through a
bounded `SplitParser` buffer that is reset per run and kills the process on
overflow.

Every child process the helper starts is read incrementally with a byte cap on
stdout and stderr; overflow or timeout kills the whole process group and fails
the command instead of returning partial output.

Plugin-owned state, cached profiles and the generated config are read through a
descriptor opened with `O_NOFOLLOW` and checked for a regular file owned by the
current user; a symlink or FIFO planted by another process of the same user is
treated as missing rather than followed.

Existing state, config, secret, profile and log files are re-tightened to
`0600` on the next state lock; a symlink is skipped rather than followed. The
state read limit covers the documented routing-profile limits (256 MiB), so a
normal state is not mistaken for a missing file; a damaged or unreadable state
still falls back to defaults.

A routing profile is native mihomo YAML. Only `rules`, `proxy-groups` and
`rule-providers` are used; other keys are ignored. The parser rejects YAML
anchors, aliases, tags, merge keys, block scalars, control characters and
documents over 512 KiB. Group and rule targets must name a group declared in
the profile or one of the app-owned targets (`PROXY`, `AUTO`, `DIRECT`,
`REJECT`, `REJECT-DROP`, `REJECT-TINYGIF`, `PASS`, `GLOBAL`). Rules are limited
to 5000, groups and providers to 64 each. A proxy group may not use `use:`, and
a rule provider may not use `type: file` or `type: inline`. Remote routing
sources and rule-provider URLs must be public HTTPS URLs without credentials,
and may not name a local host: `localhost`, `*.localhost`, `*.local`,
`*.internal` and `home.arpa` are rejected along with loopback, private and
link-local addresses. Provider cache paths are confined to `./ruleset/`.

**Provider YAML mode** keeps the provider's proxy groups, rules and DNS but
still forces Omahomo's control surface: localhost binding, `allow-lan: false`,
zero public ports, a Unix-socket controller, no external UI, no listeners or
tunnels, and TUN disabled in the base config. A provider-supplied `hosts:` map
is dropped and its `sniffer:` block is replaced by Omahomo's, so an untrusted
profile cannot silently redirect names or override destinations.
`proxy-providers` are rejected in native mode in this release because they can
write remote files; use managed mode or a profile with inline `proxies`. Native
`rule-providers` may not use `type: file`, `type: inline` or a path outside the
runtime directory; unsafe cache paths are rewritten under `./ruleset/`.

Every text field and multiline editor has an explicit input bound, and the
state lock is opened with `O_NOFOLLOW`. Shell IPC exposes only panel opening and read-only display state; connecting
and disconnecting require the panel. Subscription redirects are checked
before each hop and must stay on HTTPS and a non-local host.

**DNS** is user-owned configuration. A resolver chosen there can observe and
answer every query, so only use resolvers you trust. The app never exposes
mihomo's DNS `listen` address and strips a profile's `listen` key before
rendering. A profile DNS block that uses YAML merge keys or backslash escapes
is rejected and replaced by the managed block, because line scanning cannot
prove which keys it contributes. A native profile's DNS is used only when the
source is **Auto** and a profile routing policy (which keeps **Profile rules**)
is active.
Omahomo's own fields are validated and rendered as data, not YAML. **System** mode deliberately delegates resolution to the OS resolver and
removes TUN's `dns-hijack`. A routing profile's `dns:` block is still ignored:
routing profiles may be swapped independently of the server profile and are
not allowed to become a second hidden DNS owner.

## Supported versions

Security fixes target the latest release tag, or `main` before the next tag.
Once the plugin is listed, the marketplace snapshot records the exact commit
that was reviewed; later commits are unverified until they go through the
verification workflow.
