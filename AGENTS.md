# AGENTS.md

Instructions for coding agents working in this repository. Read
[CONTRIBUTING.md](CONTRIBUTING.md) first; [SECURITY.md](SECURITY.md) explains
the trust boundaries and reporting process.

## What this is

Omahomo is an Omarchy shell plugin: a QML bar widget, a shared QML service and
a stdlib-only Python helper that drives mihomo. The UI runs inside the
long-lived `omarchy-shell` process; mihomo is a separate optional core, and TUN
adds one systemd unit.

## Layout

| Path | Responsibility |
| --- | --- |
| `BarWidget.qml` | The panel: pages, controls, keyboard handling, i18n strings |
| `Service.qml` | Shell-facing service: polling, IPC, commands, error state |
| `Model.js` | Pure display helpers shared by the QML files |
| `bin/omahomo` | CLI entry point and stdin handling |
| `lib/omahomo/` | Commands, config rendering, profiles, routing, state, network |
| `tests/` | Python and Node tests; all external commands are mocked |
| `i18n/{en,ru}.json` | UI strings; both files must stay in sync |
| `manifest.json` | Marketplace metadata and plugin id |

## Set up a working copy

```bash
git clone https://github.com/nayvok/omahomo.git
cd omahomo
ln -s "$PWD" ~/.config/omarchy/plugins/io.github.nayvok.omahomo
omarchy plugin enable io.github.nayvok.omahomo
omarchy restart shell
```

If the plugin is already installed, remove that copy first. Quickshell's file
watcher does not follow symlinks, so restart the shell after QML edits.

## Checks before finishing

Run from the repository root:

```bash
omarchy plugin validate .
/usr/lib/qt6/bin/qmllint -I /usr/share/omarchy/shell BarWidget.qml Service.qml
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
node tests/model.test.js
```

`qmllint` cannot load Omarchy's singleton modules in a plain shell, so
`qs.Commons`/`qs.Ui` import warnings are expected. Syntax errors and missing
local types are not. Use `qmllint` from `PATH` if it is not installed at the
path above.

## Rules

- Keep `lib/omahomo/` and `bin/omahomo` free of third-party Python packages.
  Ask before adding a runtime dependency.
- Treat subscription bodies, share links, provider titles, routing YAML and
  routing URLs as untrusted. Bound sizes, validate before writing, and never
  log URLs, share links or secrets.
- Mutate state only through the transactional helpers in `commands.py`. A
  failed change must restore the previous config, profile cache and routing
  selection.
- The generated mihomo config is rendered in `config.py`. Do not add provider
  keys that widen the local control surface (public listeners, LAN access, an
  external controller or UI).
- QML components come from `qs.Ui`; use `Commons.Color`, `Style.space()` and
  `root.barForeground` so themes and transparent bars keep working.
- Every user-visible string goes through `i18n/en.json` and `i18n/ru.json`.
  Keep keys and `%1` placeholders identical.
- Tests must not touch the network, the real `$HOME`, a live mihomo process,
  systemd or `gsettings`. Use temporary directories and the mocks in
  `tests/support.py`.
- Do not commit runtime state, generated configs, logs, caches or real
  provider data.
- Do not bump `manifest.json`, create a tag or publish a release; the
  maintainer does that after review.

## Change checklist

- Add a regression test for every helper or model fix. A test that passes
  before the change is not a regression test.
- Update `CHANGELOG.md` under `## Unreleased` for user-visible changes.
- Update `README.md` when behavior, requirements or files change; update
  `SECURITY.md` when the threat model changes and `THIRD_PARTY_NOTICES.md`
  when a dependency or data source is added.
- Keep pull requests to one logical change. Use an imperative commit subject
  with a `fix:`, `feat:`, `docs:`, `test:`, `ci:` or `refactor:` prefix.
- Report exploitable issues through GitHub Security Advisories, not a public
  issue.
