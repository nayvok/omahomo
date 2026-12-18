# Changelog

All notable changes to Omahomo are documented here. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## Unreleased

## 1.9.6 - 2026-12-19

### Fixed

- TUN can be enabled while the VPN runs as the root-installed systemd
  service. The service has ambient capabilities and runs non-dumpable, so
  the helper's `/proc/<pid>/exe` identity check failed with `EACCES` and
  every TUN toggle was refused as missing `CAP_NET_ADMIN`, even though the
  panel status reported the service ready. The helper now resolves the
  active unit's MainPID from systemd and verifies its readable command line,
  so TUN toggles, failed-capture rollback, diagnostics and config-reload
  signalling work for both the service and a user-level core.

## 1.9.5 - 2026-12-18

### Security

- TUN setup no longer stops the prompt expiry when the service unit becomes
  enabled while the active service still lacks its capabilities. The original
  enable request stays bounded by the existing prompt timeout; once it
  expires, a later capability change cannot enable TUN. TUN is still enabled
  automatically as soon as the service is actually ready (or the VPN is off).
- Proxied subscription downloads now send the proxy a destination IP that was
  resolved and validated locally in the HTTPS CONNECT tunnel, while TLS SNI,
  certificate verification and the request Host header keep the original
  hostname. The local proxy no longer resolves the subscription hostname
  independently, closing a DNS-based bypass of the local-address policy.

## 1.9.4 - 2026-12-18

### Fixed

- **Set up TUN** is now one terminal step. When no package-owned core is
  available, the card offers **Install mihomo-bin and set up TUN**;
  `omahomo setup --install-core` installs `mihomo-bin` through
  `omarchy pkg aur add` before running the service setup, and the card shows
  **Setting up TUN…** while it runs instead of asking for a second click.
  Plain `omahomo setup` keeps its previous behaviour and never installs
  packages without `--install-core`.
- After setup, TUN turns on only once the service is ready with the required
  capabilities. The requested TUN enable is kept through setup, retried when
  capabilities appear, and cleared without a stale retry when setup is
  cancelled or the capture action fails.
- Runtime TUN enable failures are no longer hidden as resolved or mapped back
  to **Set up TUN** when the service is already configured; they stay visible
  with a Diagnostics action. The service-copy fallback from 1.9.3 is
  unchanged.

## 1.9.3 - 2026-12-18

### Fixed

- An outdated TUN service unit no longer opens the setup or `mihomo-bin`
  install card on the main panel while SOCKS5 or the system proxy is working.
  The card appears only when TUN is requested or already part of the capture;
  Diagnostics still flags the outdated unit and the helper still refuses TUN
  through it.
- The root-owned core of a current TUN service at
  `/usr/local/lib/omahomo/mihomo` is recognized when `mihomo-bin` has been
  removed. Status, config validation and Diagnostics keep working with the
  service copy instead of reporting mihomo missing; creating or refreshing
  the service still requires a package-owned core (`core.tun_core` stays
  false without one). The helper never runs the service copy as a user-level
  process.

## 1.9.2 - 2026-12-16

### Security

- An outdated TUN service unit is no longer treated as TUN-ready while its
  old process is still running. Status stops reporting `tun_caps` for an
  outdated unit, the panel requires **Set up TUN** again, and the helper
  refuses to enable TUN through an outdated unit (including capture changes
  and rollback) until setup replaces it. Turning TUN off still works. The
  panel now maps the outdated-service error to **Set up TUN** and localizes it.
- Untrusted profile blocks (`proxies`, `proxy-groups`, `rules`,
  `rule-providers`, `dns`) can no longer smuggle a top-level key out of their
  block with a quoted, spaced or explicit header. Such a key could add an
  unvalidated `rule-providers` block to a managed or native config. Every raw
  block is checked for column-zero lines before rendering, and document
  markers inside sequence blocks are rejected.
- GitHub Actions in CI are pinned to commit SHAs instead of mutable major tags.

### Added

- [DEPENDENCIES.md](DEPENDENCIES.md) inventories every runtime, install, CI and
  test dependency, its trust boundary, external endpoints and advisory feeds.

### Fixed

- The TUN setup card appears proactively when the installed service unit is
  outdated, even without clicking TUN. The panel detects when no package-owned
  root-owned core is available (`core.tun_core`) and offers **Install
  mihomo-bin** before setup instead of launching a setup that would refuse the
  user-local core.
- When TUN setup finishes after the user requested TUN, the panel turns TUN on
  automatically; the setup prompt stays while setup is launching and setup is
  not launched during another action. Installing the package core clears the
  waiting state as soon as it is detected.
- Diagnostics labels the `tun_setup` check, shows warning rows and their hints,
  counts warnings in its summary, and treats an outdated active service unit as
  a failure (an inactive outdated unit stays a warning). The diagnostics report
  marks warnings and counts them.
- `bin/setup-system` stops a user-level mihomo instance only after `sudo` has
  accepted credentials and the root-owned files are written, so cancelling the
  password prompt leaves a running VPN untouched.
- README documents the package-core requirement for TUN, the outdated-unit
  behavior, how to rerun setup after a mihomo update, Python 3.10+, and a safer
  manual uninstall sequence.

## 1.9.1 - 2026-12-14

### Security

- TUN setup now prefers `/usr/bin/mihomo` and `/usr/local/bin/mihomo` over
  `PATH`, and refuses a root-owned core whose parent directories are writable
  by group or others, closing the swap window before the root-owned copy is
  installed. The polkit rule is scoped to the unit, the user and the `start`
  verb. Uninstall aborts before deleting the unit or core if systemd cannot
  stop and disable the service. Re-run **Set up TUN** once after upgrading from
  an earlier service setup to install the narrower rule.
- The root-owned systemd core is now recognized by the process checks; stale
  or unverified PIDs are checked against `/proc/<pid>/exe` rather than trusting
  `argv[0]`. The helper refuses to start or adopt an outdated TUN unit.
- Proxy-mode exit-IP probes clear an inherited `NO_PROXY` list. A failed
  system-proxy restore now aborts disconnect instead of silently clearing the
  snapshot, and a failed TUN enable rolls back a system proxy enabled in the
  same attempt.
- A FIFO planted at the controller-secret path no longer blocks the helper;
  the state read limit covers the maximum routing-profile data instead of
  silently resetting a large profile store; the rotated log is repaired to
  `0600` with the other private files.
- Helper-fetched subscription and routing-source URL handling now resolves
  every public host, rejects local, private, shared and other non-global
  addresses, pins direct downloads to the checked address, ignores inherited
  proxy environment
  variables, and removes subscription tokens from malformed-URL error text.
  URL credentials are not echoed in parse errors. The shared address range
  and IPv6 zone IDs are covered by the local-host check.
- Imported routing YAML now rejects quoted, explicit, spaced and merged keys,
  YAML escapes in URLs, block scalars, mixed flow/block entries, flow-emitter
  injection and hidden rule-provider entries. A generated `MATCH` rule is no
  longer silently dropped when a profile already contains 5000 rules. Native
  profiles reject a DNS block that uses merge keys or backslash escapes and
  YAML-escaped rule-provider URLs.

### Fixed

- The helper reopens `stdin` before every stdin-using process run, so Add
  profile, DNS apply, routing import, Check YAML and clipboard copy work more
  than once per shell session. The "Install mihomo" terminal command now runs the actual
  AUR install; terminal launch arguments are quoted, and plugin paths with
  spaces or metacharacters survive.
- Profile and routing names, and DNS test targets, that begin with `-` no
  longer parse as helper options.
- The Add profile page is reachable with the keyboard, and its kind chip
  follows the `RowLayout` contract.
- A failed listener change now closes the port again; removing an unselected
  routing profile persists; removing the last profile or manual node reports
  teardown failures; subscription refreshes report only the profiles they
  actually kept after a rollback. Diagnostics survive a hung `mihomo -v`.
- `routing refresh` without an id refreshes the selected profile and rejects
  a built-in policy; adding only duplicate links clears a stale error.
- English count summaries no longer print "1 rules". README now documents the
  real subscription/routing timeouts, DNS address checks, private file modes
  and the narrower polkit rule.

## 1.9.0 - 2026-12-14

- TUN setup now requires a root-owned mihomo from the package manager. A
  user-local or otherwise user-owned core is refused before it can be copied
  into `/usr/local/lib/omahomo` and run with `CAP_NET_ADMIN`/`CAP_NET_RAW`.
  SOCKS5 and the system proxy still work with a user-local core.
- Setup refuses `"`, `\`, `%` and `$` in paths interpolated into the systemd
  unit, in addition to control characters.
- Plugin-owned directories are opened with `O_NOFOLLOW` and checked as real
  directories; the permission repair uses a no-follow descriptor. A symlinked
  state, cache or runtime directory is refused instead of followed.
- PID and log reads use the same no-follow, non-blocking descriptor path, so a
  planted symlink or FIFO cannot hang the helper or expose another file.
- A subscription URL must not point at a loopback, private, link-local or
  local-looking host; routing sources and redirects already had this rule.
- README: subscription URLs are HTTPS-only (the old text still described the
  pre-1.8.5 HTTP compatibility path) and the IPC list matches the read-only
  surface (no `connect`/`disconnect`).

## 1.8.9 - 2026-12-14

- Child-process output is now read incrementally with a 1 MiB stdout and
  256 KiB stderr cap. On overflow or timeout the whole process group is
  killed and the command fails closed; the previous
  `subprocess.run(capture_output=True)` path is gone.

## 1.8.8 - 2026-12-14

- Quickshell no longer collects helper output with an unbounded
  `StdioCollector`. Every process uses a `SplitParser` buffer that is reset on
  each run and capped; on overflow the process is killed. This closes the last
  whole-output sink between the helper and the long-lived shell.

## 1.8.7 - 2026-12-14

- Every text field has an explicit maximum length, and the three multiline
  editors truncate past a fixed limit, so a pasted document cannot grow the
  shell state without bound. The homepage button opens only http(s) URLs.
- The state lock is opened with `O_NOFOLLOW`; a symlink planted at
  `~/.config/omarchy-vpn/.lock` is refused instead of redirecting the lock.

## 1.8.6 - 2026-12-14

- Files left by older releases are tightened to `0600` when the helper next
  takes the state lock: state, generated config, controller secret, profile
  cache and logs. A symlink is skipped, never followed. Setting the
  directory mode alone never repaired entries that already existed.

## 1.8.5 - 2026-12-14

- Shell IPC no longer exposes `connect` and `disconnect`: another process
  of the same user could start or stop the capture without a user action.
  It keeps panel opening and read-only display methods.
- Subscription redirects are validated before each hop: HTTPS only and no
  loopback/private/local host, so a redirect cannot downgrade the request
  or point the helper at a local service.

## 1.8.4 - 2026-12-14

- The status poll and Diagnostics detect a TUN unit installed by a release
  before 1.8.3 (user-writable core, post-start script, extra capability).
  It is treated as not ready and reported until setup is run again, so an
  upgrade cannot leave the old, wider unit silently active.

## 1.8.3 - 2026-12-14

- State, profile cache and generated config are read through a descriptor
  that refuses symlinks, FIFOs and files owned by another user. A planted
  entry is treated as missing instead of being read.
- TUN setup refuses a mihomo binary that is writable by group or others and
  warns when it is user-owned. The unit grants `CAP_NET_ADMIN`/`CAP_NET_RAW`
  to the installed copy, so a shared-writable download cannot inherit them
  through the service.
- Subscription URLs must use HTTPS; an `http://` URL and an HTTPS redirect
  to a non-HTTPS URL are rejected before any request is made.
- The controller secret is read with `O_NOFOLLOW` and an owner/type check.
  A symlink planted at `~/.config/omarchy-vpn/mihomo/secret` is replaced
  instead of being used as the API secret.
- Helper responses larger than 4 MiB are replaced by a short error instead
  of being streamed into the shell process. The exit-IP probe now ignores
  `~/.curlrc`, accepts only HTTPS and caps the response at 64 KiB.
- `bin/omahomo setup --uninstall` now disables and deletes the TUN unit, its
  passwordless polkit rule and the root-owned mihomo copy before the plugin
  directory is removed. The README removal steps use it and list what is
  deleted and what the user keeps.
- Provider titles and server names are stripped of `<`, `>`, `&` and control
  characters before they reach the bar tooltip or the panel hero card. Those
  host components may render rich text, so an untrusted name could otherwise
  load a resource or inject markup.
- The repository no longer ships `AGENTS.md`. `omarchy plugin add` copies the
  whole repository into the user's plugin directory, where coding agents
  auto-load such instruction files, so the marketplace treats them as a
  prompt-injection surface. The same contributor and agent rules remain in
  `CONTRIBUTING.md`.
- Untrusted provider YAML can no longer supply a `hosts:` map or its own
  `sniffer:` block. A subscription could otherwise redirect a domain for every
  app that resolves through mihomo, or disable sniffing and override
  destinations without a user setting. Both now come from Omahomo only, and
  the rendered config rejects any `hosts:` block outright.
- Provider and routing URLs that name `*.localhost`, `home.arpa` or `.internal`
  hosts are rejected as local addresses, like loopback, private and link-local
  forms.

## 1.8.2 - 2026-12-13

- Native rule-provider entries are rebuilt into a canonical block: the cache
  path is always `./ruleset/<name>.<format>`, so values such as `./secret`,
  tagged paths or `..` cannot escape the runtime directory. Provider URLs must
  be public HTTPS URLs; `http://` and loopback hosts are rejected.
- Rendered configs are checked for top-level keys after composition. Quoted,
  explicit and tagged keys smuggled through a `proxies` block, and duplicate
  keys such as a second `allow-lan`, are rejected before mihomo starts.
- Native DNS blocks can no longer smuggle a public `listen` through a quoted,
  tagged or explicit YAML key; the listener is stripped before the profile DNS
  block is used.
- TUN setup copies mihomo to a root-owned
  `/usr/local/lib/omahomo/mihomo` and runs only that copy, with
  `NoNewPrivileges=true` and without the unused `CAP_NET_BIND_SERVICE` or the
  user-writable `ExecStartPost`. The setup also verifies that `HOME` belongs to
  the selected account.
- Legacy IPv4 spellings (`2130706433`, `127.1`, `0x7f000001`) are treated as
  local addresses when validating provider URLs.
- The marketplace preview uses the current main-panel screenshot.

## 1.8.1 - 2026-12-13

- Native mihomo profiles can no longer use a rule-provider name with `..` or
  slashes to escape the ruleset cache directory, or a quoted proxy-group name
  with an escaped newline to inject a top-level mihomo key (for example
  `allow-lan` or `external-controller`) into the generated config. Both are
  rejected with a clear validation error.
- Routing rules that decode to control characters or a YAML indicator after
  unquoting are rejected instead of being silently dropped.

## 1.8.0 - 2026-12-13

- Routing profiles now accept flow-style YAML for `rules`, `proxy-groups`,
  `rule-providers`, one-line group/provider entries and a whole flow document.
  A valid provider file is no longer rejected only because it uses `[...]` or
  `{...}` instead of block lists.
- A server whose name collides with a built-in mihomo outbound (`DIRECT`,
  `PROXY`, `AUTO`, `REJECT`, ...) or with another server is renamed instead of
  rejecting the entire profile. mihomo used to fail the whole configuration
  with "duplicate name"; the renamed node stays selectable and the rest of the
  subscription keeps working.
- Every banner action on the main, Settings, profile details and Routing pages
  is reachable with the arrow keys, and the focused action gets a visible
  accent ring.
- The marketplace preview is now an English main-panel image with the bar
  widget and server list in context, instead of a routing-page card.
- DNS is now a first-class setting instead of a single **Provider DNS**
  toggle. **Settings → DNS** chooses **Auto**, **Omahomo** or **System**, shows
  the effective source, and explains when a profile's `dns:` block cannot be
  used. The separate **Profile** DNS mode was removed because **Auto** already
  covers it; an old `mode: profile` migrates to **Auto**.
- Profile DNS is available only together with **Profile rules**. Choosing a
  routing policy switches to Omahomo routing and disables the profile's own
  rules and DNS; the new **Profile rules** entry in the routing list makes the
  switch reversible.
- A profile's `dns:` block now counts only when it is enabled and has a
  `nameserver`. A disabled or empty block no longer produces an empty
  `dns: enable: true` section; Auto falls back to Omahomo with a warning.
- Omahomo DNS separates the resolver used through the VPN (`nameserver`), the
  resolver for direct traffic (`direct-nameserver`), node DNS
  (`proxy-server-nameserver`) and bootstrap DNS (`default-nameserver`).
  Defaults are Cloudflare `https://1.1.1.1/dns-query` through the tunnel,
  `system` for direct traffic, and Cloudflare `1.1.1.1`/`1.0.0.1` for node and
  bootstrap DNS. Yandex presets are gone, and the previous Yandex/Google
  default lists migrate to these values.
- The DNS answer mode and **Respect routing rules** options are gone. Omahomo
  DNS answers with real addresses and relies on mihomo's sniffer for domain
  rules; generated configs no longer set a fake-IP range, filter or
  `store-fake-ip`. The page keeps only **DNS via VPN**, **Direct DNS** and the
  AAAA toggle, with presets for common resolvers.
- **System DNS** disables mihomo DNS and removes TUN's `dns-hijack`, so TUN
  keeps capturing traffic while resolution goes through the OS resolver.
- DNS settings persist in schema 8. A legacy `use_provider_dns: true` migrates
  to **Auto**, `false` to **Omahomo**; `.v7.bak` is kept.
- DNS **Test** and **Flush** are disabled while the form has unsaved changes;
  changing the source or applying clears the previous test result. The check
  section is hidden in System mode.
- Routing details now classify `dns` and `hosts` as **Not applied** instead of
  managed, show three status groups and use one summary line. Large rule lists
  render 200 rows at a time with **Show more** instead of creating every row at
  once. Config is consistent with the routing page: a routing YAML's `dns:`
  block is never applied.
- Error banners now offer the step that can change the outcome: **Set up
  TUN**, **Install mihomo**, **Connect**, **Refresh profile**, **Add profile**
  or **Diagnostics**, with a short explanation. The old banner only opened
  Settings, which repeated the same message. Errors whose cause is already
  gone (mihomo installed, TUN ready, a profile added) are no longer re-shown by
  the next status poll.
- Diagnostics only reports a failure for a feature that is enabled. TUN being
  off, a stopped service, a closed listener or an unconfigured system proxy
  while the VPN is off are reported as **off**, not **FAIL**. The report now
  has a problem count, per-row hints and a **Copy report** that keeps the
  disabled/diagnostic distinction.
- A failed mode switch no longer disconnects a working session; a slow systemd
  start no longer races a second mihomo process; a failed system-proxy enable
  removes the proxy environment variables it may have written; a rolled-back
  DNS/setting change now reloads the restored config in the running core.
- A stored routing profile with invalid YAML no longer makes every config
  render fail: the app falls back to the built-in Global policy and shows the
  parse error on the routing page.
- Native rule-provider paths are checked by relative indentation, not a fixed
  two-space layout, so an oddly indented profile can no longer point `path:`
  outside the runtime directory or use `type: file`.
- Profile DNS blocks and proxy lists now accept four-space and indentless
  block formatting instead of being misread as empty.
- The user-level mihomo log rotates at 1 MiB and `logs` reads only its tail; a
  direct exit-IP probe ignores inherited proxy environment variables.
- The first panel status poll no longer runs twice per monitor, a status
  snapshot started before an action cannot overwrite that action's result, and
  latency/exit-IP/routing-detail requests have timeouts instead of leaving a
  spinner forever.
- CI now validates `manifest.json` and its entry points as part of the test
  suite; `omarchy plugin validate` and `qmllint` remain the local pre-release
  checks because they need an Omarchy/Qt installation.
- Documentation: the README first-run flow, CLI examples, TUN setup text,
  SECURITY DNS scope, editor indentation and troubleshooting were corrected;
  the stale `private-domains`/fake-IP changelog bullet was removed. The
  README/marketplace preview is now an English main-panel image.
- Disconnect now closes established SOCKS/HTTP connections, not just the
  listener. mihomo kept accepted sockets alive after the mixed port was set to
  zero, so Telegram or a browser with its own `127.0.0.1:<port>` proxy setting
  could keep working after the panel said **Disconnected**. The helper now
  closes them on disconnect and whenever the listener is turned off.
- Fixed auto-connect after a reboot: a connection saved from the previous
  session is no longer restored when **Connect automatically** is off. The
  system service may still start mihomo for TUN capabilities, but it stays
  idle; a service restart inside the same boot still restores a connection
  that was already on.
- Server latency is measured for the visible server whenever the panel opens,
  and old values are not reused as if they were current. A reboot no longer
  leaves the selected server with an empty ping until a manual test.
- Refreshing the active subscription replaces every server, so the panel now
  tests the whole list once and re-reads the exit IP instead of leaving every
  row with an em dash. A failed exit-IP read clears the previous address and
  explains the failure under **Exit IP**.
- Auto-updating subscriptions are fetched once after a reboot, even when their
  normal interval has not elapsed, and then continue on their configured
  interval.
- Contributor documentation: `AGENTS.md`, a Contributor Covenant code of
  conduct, a support guide, a pull request template, a documentation issue
  form, issue-template links and repository ownership.
- Repository defaults: EditorConfig, Git line-ending rules, and CI checks for
  shell syntax, JSON validity, duplicate workflow runs and job timeouts.
- CI actions updated to their current Node 24 releases.
- Routing has two built-in policies: **Global** (everything through the VPN)
  and **Bypass LAN** (private and local destinations stay direct). The old
  **Direct** policy is gone. Existing `builtin:direct` selections migrate to
  **Bypass LAN**. The DNS page now states that Bypass LAN resolves every name
  through the system resolver, so single-label LAN hosts work and DNS via VPN
  is not used in that policy.
- Routing imports only native mihomo YAML: `rules`, `proxy-groups` and
  `rule-providers`. App-specific JSON, base64, deeplinks, Xray routing and
  subscription routing headers are no longer converted or imported. Legacy
  routing profiles are dropped on migration and must be re-added as mihomo
  YAML.
- Rule sets are mihomo `rule-providers`: each URL and interval is declared by
  the profile, refreshed by the core and can be updated manually from the
  details page. The built-in MRS catalogue code and its hard-coded sources are
  removed.
- URL routing profiles can update automatically. The default is once every
  24 hours; the interval is configurable from 1 to 168 hours, ETag and
  Last-Modified are reused, and a `304` only moves the next-check time.
  Updates of the selected profile are applied with the same rollback path as a
  manual refresh; unselected profiles only update their cached YAML.
- Routing details now use one bordered card per section instead of a header
  above raw lines. Rules have type/payload/target rows and Direct/VPN/Block/
  Groups filters; rule sets show behavior, format, interval, cache date and a
  readable source label instead of the full URL; groups show type, members,
  hidden/default state; a Config section explains which YAML keys are used,
  managed by Omahomo or ignored. Rule-set cache age and the approximate next
  refresh are visible, and an overdue set is marked only while its profile is
  selected.
- The routing editor starts from Global, Rule sets or Empty templates and has
  a rule-set form for name, URL, behavior, format, interval and target. It
  inserts the provider and its `RULE-SET` rule, and **Check YAML** validates a
  draft without saving or changing the global error banner.
- Routing profiles no longer pretend to own the inbound. The details page
  explicitly reports ports, TUN, DNS, sniffer, controller, `allow-lan` and
  related keys as managed by Omahomo; `proxies` and `proxy-providers` are
  reported as coming from the active profile. The renderer's precedence is
  unchanged.
- Both built-in policies can now be renamed, edited as native mihomo YAML and
  reset to defaults. Their details page uses the same rules/providers/groups
  view and action row as imported profiles; the empty bottom area is gone.
- **Bypass LAN** defaults now cover local names (`.local`, `.lan`, `.home.arpa`,
  `.internal`, `.home`, `.localdomain`, `localhost` and single-label hosts),
  RFC1918, CGNAT/Tailscale (including MagicDNS `.ts.net`), loopback,
  link-local, multicast/broadcast and IPv6 local ranges. Managed Bypass LAN
  asks the system resolver for local names instead of returning fake IPs.
- The routing editor keeps the name in an editable field and puts **Cancel**
  and **Save** in the header instead of a title and a full-width Save button.
  It also gains **Add a rule** for a domain, IP or subnet with Direct, Via VPN
  and Block actions, a **Format rules** action, Enter/Tab auto-indentation and
  automatic rules alignment on save.
- Cancelling the routing editor now returns to the same details scroll position
  and cursor without reloading the profile.
- Delete confirmation replaces the details action row instead of adding a
  second row, so **Delete** is not repeated next to **Delete profile**.
- TUN now excludes RFC1918 ranges only in **Bypass LAN**. **Global** routes
  them through the tunnel like any other destination.
- Routing sources accept GitHub file pages and rewrite them to the raw URL, so
  copying the browser address bar works. The blob page and the `refs/heads`
  raw URL count as one source, so they cannot create duplicate profiles.
  Imported profiles can be renamed from their details page; re-importing the
  same source keeps the chosen name. The link field clears after a successful
  add, and a stale routing row no longer raises a VPN error banner.
- Refreshing a routing profile keeps the current details drawn until the new
  document arrives, instead of collapsing the page into its loading state.
- Scrolling a page no longer makes the scrollbar fade timer throw a QML
  `TypeError`; the fade works again.
- The profile row in Settings uses a gear for its details page. Routing rows
  keep only that settings action; rename stays in the profile details.
- Routing details for an unselected built-in policy now point to the routing
  list, matching the hint on imported profiles.
- Every panel page now shares the main page's keyboard cursor: `j`/`k` and
  arrows move, `h`/`l` move inside the TUN stack, `Enter` opens a field or
  action, and `Esc` leaves a field or goes back. Settings opens on the current
  profile, not the refresh icon.
- Scrollbars exist only when a page can actually scroll, and only appear while
  the panel is hovered or the page is being scrolled. A page that fits never
  draws one.
- README preview refreshed from the current panel at 2x, with example data.
- README's contributor section now points to `CONTRIBUTING.md` instead of
  duplicating machine-specific paths.

## 1.7.0

- Status polling makes one `gsettings` call instead of three and one
  `systemctl show` instead of four, reducing per-poll process churn on
  multi-monitor setups.
- Marketplace metadata: `System` category and a description that names the
  supported protocols, so VPN, VLESS, mihomo and Xray searches can find it.
  README simplified; `clash-geoip` is no longer recommended because the
  generated config does not use monolithic `.dat` files.

## 1.6.1

- XHTTP servers from subscriptions are kept. Omahomo now asks providers for
  their Xray link list first, parses it (including `xhttp` options and XMUX
  reuse settings) and falls back to Clash/Mihomo YAML when the list is not
  usable. Link-list subscriptions are accepted as plain or base64 text.
- The routing profile editor has one **Save** action at the top; the duplicate
  button at the bottom is gone.
- Routing details open after the profile is loaded, so the panel no longer
  shrinks to a loading row and then jumps back to full height when the
  response arrives.

## 1.6.0

- Routing profiles are selected directly in the Routing list with a radio
  button. The details page no longer has a separate **Use** button.
- Profile details now show human-readable rules grouped by action — Direct,
  Through VPN and Block — with domains and IP addresses kept apart. The raw
  mihomo rule list and rule-set counters are gone.
- **Create a profile** opens a full editor instead of an inline form: name,
  an unmatched-traffic switch, and three expandable rule groups with Domains
  and IP addresses fields. Locally created profiles can be edited in place;
  DNS fields and route order survive an edit.
- The Routing page puts **Add by link** above **Subscription routing**.
- Server rows show the protocol, transport and security under the name
  (`VLESS · TCP · REALITY`), and the main page shows a traffic progress bar
  for subscription profiles.
- Built-in routing details explain the rules in plain language instead of
  showing an empty list.
- Added an IPv6 switch to Advanced. It is on by default, matching the previous
  behaviour, and controls both managed and native configs.

## 1.5.0

- Routing refreshes no longer delete a profile just because a response did
  not carry routing metadata. The last known profiles stay; a changed profile
  is updated, a new or renamed one is added. Removing a subscription still
  removes the routes it owned.
- New **Subscription routing** setting with **Ask**, **Automatically** and
  **Keep current**. In Ask mode a new profile is offered at the top of the
  Routing page and in the settings row; nothing switches until confirmed.
  Automatically still leaves an explicitly chosen profile of another source
  alone.
- Imported routing profiles now open a details page with source, rule and
  rule-set counts, the rendered mihomo rules, and use, refresh and delete
  actions. The list action is a settings icon instead of a row of chevrons.
- A **Create a profile** form builds a simple routing preset from a name and
  through-VPN, direct and blocked lists. Entries accept `domain:`,
  `geosite:`, `geoip:`, IP addresses and CIDR ranges.
- Provider details show the server count and last update time next to traffic
  and expiry.
- Advanced settings expose provider DNS and the strict TUN route; the local
  port is filled in when the page opens.
- The add-profile page states that the same field accepts a subscription,
  server links or a YAML profile.

## 1.4.1

- Profile details no longer try to show subscription YAML. A managed
  subscription has no editable source, and reading it could surface a bogus
  "Could not read the profile YAML" error. Subscription details now show
  traffic and expiry; the YAML editor is only on local profiles.
- Reopening profile details while a source read is still running no longer
  shows that error: the running read finishes, stale results are ignored, and
  the current profile is read next.
- The profile error banner now shows profile errors only, not an unrelated
  VPN-wide failure.

## 1.4.0

- Settings reduced to the everyday controls: profile list, **Add profile**,
  and a **Connection** group with **Routing** and **Connect automatically**.
  Port, TUN and diagnostics moved behind a single collapsed **Advanced**
  button.
- One add-profile page with one paste field. It recognises a subscription URL,
  share links or YAML while you type and shows the detected type before you
  submit. The separate Subscription/VLESS/YAML tabs are gone.
- Routing moved out of the profile details into its own **Routing** page:
  standalone profiles (base Through VPN/Direct and imported ones, including
  profiles delivered by a subscription) are one mutually exclusive list, and
  the current one is shown on the settings row.
- Happ/INCY routing profiles are imported from 3x-ui/Remnawave subscription
  headers (`Routing`, `autorouting`, `Routing-Enable`) or body deeplinks and
  converted to mihomo rules. `Routing-Enable: false` disables the header
  profile; profiles removed by a subscription are removed locally, and
  identical profiles are not duplicated.
- Subscription update interval still comes from `profile-update-interval`; a
  missing or invalid value now falls back to 6 hours instead of 1 hour.
- Share-link support widened beyond VLESS: VMess, Trojan, Shadowsocks
  (SIP002 and legacy, without plugins), Hysteria2 and TUIC v5.
- Profile rows are quieter: one details action, with delete, refresh, manual
  server list and the YAML viewer inside the profile.
- Adding the same server twice is no longer reported as an error.
- Native YAML without a `private-domains` rule-provider no longer renders a
  DNS filter that referenced the missing rule-set and failed `mihomo -t`.
- New tests for every protocol, auto-detection, mixed and duplicate links, and
  mihomo validation of the generated YAML.

## 1.3.0

- Full YAML profiles: add a local Clash/Mihomo profile, view subscription YAML,
  edit local profiles, and keep provider `proxy-groups`, `rules`,
  `rule-providers` and DNS with a single **Use the subscription's own rules**
  switch in the profile details.
- Subscription defaults stay managed: existing routing profiles and generated
  `PROXY`/`AUTO` groups keep working exactly as before.
- Provider mode adds the usual `AUTO` group only when the provider has no
  latency group, and restores the selected node after restart.
- Per-profile auto-update with a 1–168 hour interval, background `refresh-due`
  from the bar, ETag/Last-Modified and 304 handling.
- Local YAML paste, profile details (name, routing, auto-update, YAML
  view/editor) and an Advanced settings section for TUN stack/MTU.
- Schema version 4 with a `state.json.v3.bak` backup.

## 1.2.2

- README rewritten around what the plugin does, with install, first-run,
  routing, login, keyboard, IPC, privacy, security and troubleshooting sections.
- English screenshots throughout, matching the marketplace preview.
- Removed the internal marketplace draft, redundant screenshots and dead QML,
  model and helper code.

## 1.2.1

- New English marketplace preview with the headline, feature list and the
  connected panel plus settings. No runtime changes.

## 1.2.0

Marketplace-readiness and hardening release.

### Fixed

- Corrupt or hand-edited `state.json` no longer crashes every command; sections
  are normalized and invalid IDs are repaired.
- A failed subscription refresh or add restores the last good profile cache
  instead of leaving the active profile broken.
- A failed port change restores the old mixed-port; disconnect no longer
  reports success while TUN or the system proxy is still active.
- A stale PID file can no longer signal an unrelated process.
- `reconcile` no longer deadlocks on its own error path; mutating commands are
  serialized across bar instances.
- Exact server names (including trailing spaces) are preserved and restored at
  startup.
- Malformed, BOM, oversized and duplicate-name subscriptions fail clearly;
  plain HTTP is accepted for compatibility. Routing base64url profiles decode
  correctly.
- TUN setup is reachable from the main panel when TUN is not configured.
- Settings page no longer triggers main-page shortcuts; PageUp/PageDown scroll.
- The status poll honours the configured interval and refreshes a stale
  subscription when the panel opens.
- Localized errors, expiry dates and diagnostics labels for English and
  Russian; dead translation keys removed.

### Added

- Screenshots, marketplace preview, changelog and security policy.
- Tests for state corruption, PID identity, cache rollback, reserved names,
  BOM handling, input bounds and the reconcile lock.

## 1.1.12

- Preserve exact provider server names and restore the saved server after a
  core or session restart.

## 1.1.11

- Clarify login startup, routing copy and capture labels.

## 1.1.10

- Separate the local port from login startup.
