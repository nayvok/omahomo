## Summary

<!-- What changes for the user, and why? -->

## Related issue

<!-- Closes #... or explain why there is no issue. -->

## Testing

<!-- Commands you ran and the behavior you checked manually. For documentation-only changes, say what you checked instead. -->

For code changes:

- [ ] `omarchy plugin validate .`
- [ ] `qmllint -I /usr/share/omarchy/shell BarWidget.qml Service.qml`
- [ ] `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -t tests -v`
- [ ] `node tests/model.test.js`

## Screenshots

<!-- For UI changes: before/after, English UI, no real subscription or IP data. -->

## Checklist

- [ ] I read [CONTRIBUTING.md](https://github.com/nayvok/omahomo/blob/main/CONTRIBUTING.md) and this is one logical change.
- [ ] I added or updated a regression test for code changes.
- [ ] I updated both `i18n/en.json` and `i18n/ru.json` for user-visible text.
- [ ] I updated `CHANGELOG.md` under `## Unreleased` for user-visible changes.
- [ ] I updated the docs for behavior, requirements or file changes.
- [ ] I did not include secrets, real subscription data, logs or generated state.
- [ ] AI-assisted changes are disclosed below and were reviewed by me.

<!-- Optional: note AI assistance, new dependencies or security-relevant behavior. -->
