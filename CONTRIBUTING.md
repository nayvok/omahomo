# Contributing

Thanks for helping. Omahomo is a small plugin: a QML panel (`BarWidget.qml`),
a shared QML service (`Service.qml`) and a stdlib-only Python helper
(`bin/omahomo`, `lib/omahomo/`). The tests never touch the network or live VPN
state.

By participating you agree to the [Code of Conduct](CODE_OF_CONDUCT.md). For
usage help and the right issue tracker, see [SUPPORT.md](SUPPORT.md).

This file is also the guide for coding agents. The repository intentionally
does not ship an `AGENTS.md`: `omarchy plugin add` copies the repository into
the user's plugin directory, where coding agents auto-load such instruction
files, so the marketplace treats them as a prompt-injection surface. Point
agents at this file and at [SECURITY.md](SECURITY.md) instead.

## Ways to help

- **Bug reports** — use the bug template and include the version, Omarchy and
  mihomo versions, capture mode and sanitized diagnostics.
- **Feature requests** — describe the workflow, not only the missing control.
- **Code** — bug fixes, protocol support, routing and performance work.
- **Translations** — English and Russian live in `i18n/`; both must stay in
  sync.
- **Docs** — setup notes, troubleshooting and clearer screenshots are useful.

Open an issue before a large change so the approach can be agreed on first.
Small fixes, typos and documentation patches can go straight to a pull request.

## Set up a working copy

```bash
git clone https://github.com/nayvok/omahomo.git
cd omahomo
ln -s "$PWD" ~/.config/omarchy/plugins/io.github.nayvok.omahomo
omarchy plugin enable io.github.nayvok.omahomo
omarchy restart shell
```

If the plugin is already installed, remove that copy first. Do not develop
inside the installed plugin directory. Quickshell's file watcher does not
follow symlinks, so restart the shell after QML edits:

```bash
omarchy restart shell
```

If old QML is still rendered after a restart, clear the shell cache once:

```bash
rm -rf ~/.cache/quickshell/qmlcache
omarchy restart shell
```

## Checks

Run these before opening a pull request:

```bash
omarchy plugin validate .
/usr/lib/qt6/bin/qmllint -I /usr/share/omarchy/shell BarWidget.qml Service.qml
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -t tests -v
node tests/model.test.js
```

`omarchy plugin validate` rejects any symlink in the folder, including ignored
development directories. If a local tool created one, validate a clean copy of
the working tree with ignored directories excluded, or commit the changes and
validate an archive of that commit.

Use `qmllint` from `PATH` if it is not installed at the path above. `qmllint`
cannot load Omarchy's singleton modules in a plain shell, so `qs.Commons`/
`qs.Ui` import warnings are expected. Syntax errors and missing local types are
not.

CI also checks shell syntax and that `manifest.json` and the locale files are
valid JSON. There is no QML runtime in CI, so a UI change still needs a manual
check in a real shell.

## Tests

- Add a test under `tests/` for every helper or model fix. The test must fail
  without the change.
- Python tests use the standard library's `unittest`; do not add `pytest` or
  another test dependency.
- Tests must not touch the network, the real `$HOME`, a live mihomo process,
  systemd or `gsettings`. Use temporary directories and the mocks in
  `tests/support.py`.
- Keep fixtures small and synthetic. Never commit a real subscription body,
  share link, token or provider config.
- `node tests/model.test.js` covers `Model.js`; keep it dependency-free.

## Code notes

- Keep `lib/omahomo/` free of third-party Python packages.
- Provider YAML and subscription bodies are untrusted: bound sizes, validate
  before writing, and never log URLs or share links.
- Mutate state only through `commands.py`'s transactional helpers; a failed
  change must restore the previous config, profile cache and routing selection.
- The generated mihomo config is rendered in `config.py`; do not add provider
  keys that widen the local control surface.
- QML components come from `qs.Ui`; use `Commons.Color`, `Style.space()` and
  `root.barForeground` so themes and transparent bars keep working.
- Use four-space indentation in Python and two-space indentation in
  JavaScript and QML. Shell scripts use
  `set -euo pipefail` when they are bash; `bin/omarchy-vpnctl` stays POSIX
  `sh`.
- Keep comments for invariants and security decisions, not for restating the
  next line.

## Translations and docs

If you change a user-visible string, update both `i18n/en.json` and
`i18n/ru.json`. The test suite checks that their keys and `%1` placeholders
match. Keep the Russian wording concise and consistent with the existing UI.

Update the docs in the same pull request:

- `README.md` for behavior, requirements, install/remove steps and user-facing
  files.
- `CHANGELOG.md` under `## Unreleased` for user-visible changes.
- `SECURITY.md` when the threat model or privileges change.
- `THIRD_PARTY_NOTICES.md` when a dependency or data source is added.
- `SUPPORT.md` when the place to ask for help changes.

Screenshots must be taken with the English UI, a test profile and no real IP,
subscription or traffic data.

## Commits and pull requests

- One logical change per pull request. Do not mix refactoring, behavior and
  formatting in one diff.
- Use an imperative subject with a prefix: `fix:`, `feat:`, `docs:`, `test:`,
  `ci:`, `refactor:` or `chore:`. Keep it under about 72 characters; explain
  the why in the body.
- Describe the user-visible change, the tests you ran and any manual checks.
  The pull request template has the checklist.
- Do not force-push `main`, rewrite published history or bump the version in
  `manifest.json`. Releases are cut by the maintainer after review.
- AI-assisted changes are welcome. Disclose the assistance in the pull
  request, review the generated code yourself and make sure it passes the same
  tests and security rules as any other change.

## Release process

Maintainer only:

1. Move the relevant `## Unreleased` entries into a new version section in
   `CHANGELOG.md` and update the version in `manifest.json`.
2. Run the full check list above and `mihomo -t` against a generated config.
3. Commit, tag `vX.Y.Z`, push the tag and publish the GitHub release.
4. Submit or update the marketplace entry with the exact commit that was
   reviewed.

Versioning follows semantic versioning: patch for fixes, minor for compatible
features, major for a breaking config or state migration.

## Security

Do not open a public issue for an exploitable problem. Use
[GitHub Security Advisories](https://github.com/nayvok/omahomo/security/advisories/new)
and include the plugin version, Omarchy/Quickshell version and a minimal
reproduction. See [SECURITY.md](SECURITY.md) for the threat model and supported
versions.

## License

By contributing you agree that your changes are released under the MIT license
in [LICENSE](LICENSE).
