# Changelog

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
- Plain HTTP / BOM / oversized / duplicate-name subscriptions fail clearly;
  routing base64url profiles decode correctly.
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
