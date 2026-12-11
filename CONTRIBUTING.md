# Contributing

Thanks for helping. Omahomo is a small plugin: a QML panel (`BarWidget.qml`),
a shared QML service (`Service.qml`) and a stdlib-only Python helper
(`bin/omahomo`, `lib/omahomo/`). The tests never touch the network or live VPN
state.

## Set up a working copy

```bash
git clone https://github.com/nayvok/omahomo.git
cd omahomo
ln -s "$PWD" ~/.config/omarchy/plugins/io.github.nayvok.omahomo
omarchy plugin enable io.github.nayvok.omahomo
```

Quickshell's file watcher does not follow symlinks, so restart the shell after
QML edits:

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
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
node tests/model.test.js
```

`qmllint` cannot load Omarchy's singleton modules in a plain shell, so
`qs.Commons`/`qs.Ui` import warnings are expected. Syntax errors and missing
local types are not.

If you change the helper, add a test under `tests/` that would fail without the
change. If you change a user-visible string, update both `i18n/en.json` and
`i18n/ru.json`; the test suite checks that their keys and `%1` placeholders
match.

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

## Security

Do not open a public issue for an exploitable problem. Use
[GitHub Security Advisories](https://github.com/nayvok/omahomo/security/advisories/new)
and include the plugin version, Omarchy/Quickshell version and a minimal
reproduction. See [SECURITY.md](SECURITY.md).

## License

By contributing you agree that your changes are released under the MIT license
in [LICENSE](LICENSE).
