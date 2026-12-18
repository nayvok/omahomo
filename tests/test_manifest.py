import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "manifest.json"


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(MANIFEST.read_text())

    def test_schema_and_identity(self):
        data = self.data
        self.assertEqual(data.get("schemaVersion"), 1)
        self.assertRegex(str(data.get("id") or ""), r"^[a-z0-9]+(\.[a-z0-9-]+)+$")
        self.assertTrue(str(data.get("name") or "").strip())
        self.assertRegex(str(data.get("version") or ""), r"^\d+\.\d+\.\d+$")
        self.assertTrue(str(data.get("author") or "").strip())
        self.assertEqual(data.get("license"), "MIT")
        description = str(data.get("description") or "").strip()
        self.assertTrue(description)
        self.assertLessEqual(len(description), 500)

    def test_bar_widget_entry_point_exists(self):
        data = self.data
        self.assertIn("bar-widget", data.get("kinds") or [])
        entry = (data.get("entryPoints") or {}).get("barWidget")
        self.assertTrue(entry)
        self.assertTrue((ROOT / entry).is_file(), entry)

    def test_bar_widget_metadata(self):
        widget = self.data.get("barWidget") or {}
        self.assertTrue(str(widget.get("displayName") or "").strip())
        self.assertIn(
            widget.get("defaultSection"),
            ("left", "centerBegin", "center", "centerEnd", "tray", "right"),
        )
        self.assertIsInstance(widget.get("allowMultiple"), bool)
        schema = widget.get("schema")
        if schema is not None:
            self.assertIsInstance(schema, list)
            for item in schema:
                self.assertIn("key", item)
                self.assertIn("type", item)
                self.assertIn(item["key"], widget.get("defaults") or {})

    def test_marketplace_listing_metadata(self):
        widget = self.data.get("barWidget") or {}
        self.assertIn(
            widget.get("category"),
            (
                "Appearance",
                "Desktop",
                "Developer Tools",
                "Hardware",
                "Kids",
                "Productivity",
                "System",
                "Widgets",
                "Other",
            ),
        )
        # Listing tags belong to the marketplace submission, not the manifest.
        self.assertNotIn("tags", self.data)
        self.assertNotIn("tags", widget)

    def test_plugin_id_matches_directory_and_qml(self):
        plugin_id = self.data["id"]
        widget = (ROOT / self.data["entryPoints"]["barWidget"]).read_text()
        self.assertIn('moduleName: "%s"' % plugin_id, widget)
        self.assertIn('ipcTarget: "%s"' % plugin_id, widget)


class QmlSourceTests(unittest.TestCase):
    """Static regressions for UI behavior that CI has no QML runtime to run."""

    def setUp(self):
        self.service = (ROOT / "Service.qml").read_text()
        self.widget = (ROOT / "BarWidget.qml").read_text()

    @staticmethod
    def _top_level_items(text):
        items = []
        start = 0
        depth = 0
        quote = None
        escaped = False
        for index, char in enumerate(text):
            if quote:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == quote:
                    quote = None
                continue
            if char in ('"', "'", "`"):
                quote = char
            elif char in "([{":
                depth += 1
            elif char in ")]}":
                depth -= 1
            elif char == "," and depth == 0:
                items.append(text[start:index].strip())
                start = index + 1
        tail = text[start:].strip()
        if tail:
            items.append(tail)
        return items

    def _call_arguments(self, source, name):
        calls = []
        marker = name + "("
        position = 0
        while True:
            start = source.find(marker, position)
            if start < 0:
                break
            index = start + len(marker)
            depth = 1
            quote = None
            escaped = False
            while index < len(source) and depth:
                char = source[index]
                if quote:
                    if escaped:
                        escaped = False
                    elif char == "\\":
                        escaped = True
                    elif char == quote:
                        quote = None
                elif char in ('"', "'", "`"):
                    quote = char
                elif char == "(":
                    depth += 1
                elif char == ")":
                    depth -= 1
                index += 1
            calls.append(self._top_level_items(source[start + len(marker):index - 1]))
            position = index
        return calls

    @staticmethod
    def _brace_block(source, open_index):
        depth = 0
        quote = None
        escaped = False
        for index in range(open_index, len(source)):
            char = source[index]
            if quote:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == quote:
                    quote = None
                continue
            if char in ('"', "'", "`"):
                quote = char
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    return source[open_index:index + 1]
        return ""

    def _function_body(self, source, name):
        start = source.find("function " + name + "(")
        self.assertNotEqual(start, -1, name)
        opening = source.find("{", start)
        self.assertNotEqual(opening, -1, name)
        return self._brace_block(source, opening)

    def test_terminal_launcher_receives_one_quoted_command(self):
        # The Omarchy launcher joins argv with $*, so a command split over
        # several array entries is re-tokenised by the shell. The plugin must
        # hand it one string and quote dynamic paths inside it.
        arrays = re.findall(r"Quickshell\.execDetached\(\[(.*?)\]\)", self.service, re.S)
        self.assertEqual(len(arrays), 1)
        items = self._top_level_items(arrays[0])
        self.assertEqual(len(items), 2)
        self.assertEqual(
            items[0],
            '"omarchy-launch-floating-terminal-with-presentation"',
        )
        calls = self._call_arguments(self.service, "root.launchInTerminal")
        self.assertEqual(len(calls), 2)
        for arguments in calls:
            self.assertEqual(len(arguments), 1, arguments)
        self.assertIn('Commons.Util.shellQuote(helper) + " setup --install-core"', self.service)
        self.assertIn(
            '"bash -lc " + Commons.Util.shellQuote("omarchy pkg aur add mihomo-bin")',
            self.service,
        )

    def test_user_text_arguments_cannot_parse_as_helper_options(self):
        self.assertIn('["profile", "rename", "--", value, String(name).trim()]', self.service)
        self.assertIn('["routing", "rename", "--", value, label]', self.service)
        self.assertIn('["dns", "test", "--", String(name || "example.com")]', self.service)
        self.assertEqual(self.service.count('args.push("--name=" + label)'), 2)
        self.assertNotIn('args.push("--name", label)', self.service)

    def test_stdin_is_reopened_before_every_stdin_process_run(self):
        # Quickshell's Process keeps stdinEnabled across runs and closes the
        # write channel when it is false, so a second run of a stdin command
        # would otherwise start with its input already closed.
        sites = (
            ("Service.qml", self.service, "startAction", "actionProcess"),
            ("Service.qml", self.service, "copyText", "copyProcess"),
            ("BarWidget.qml", self.widget, "checkRoutingDraft", "routingValidateProcess"),
        )
        for filename, source, function, process in sites:
            body = self._function_body(source, function)
            enable = body.find(process + ".stdinEnabled = true")
            start = body.find(process + ".running = true")
            self.assertNotEqual(enable, -1, "%s %s does not reopen stdin" % (filename, function))
            self.assertNotEqual(start, -1, "%s %s does not start the process" % (filename, function))
            self.assertLess(enable, start, "%s %s opens stdin after starting" % (filename, function))
        for filename, source in (("Service.qml", self.service), ("BarWidget.qml", self.widget)):
            for match in re.finditer(r"(?<![\w.])Process\s*\{", source):
                block = self._brace_block(source, match.end() - 1)
                if "stdinEnabled: true" not in block and ".write(" not in block:
                    continue
                id_match = re.search(r"\bid:\s*([A-Za-z_]\w*)", block)
                self.assertIsNotNone(id_match, filename)
                process = id_match.group(1)
                self.assertIn(
                    process + ".stdinEnabled = true",
                    source,
                    "%s %s never reopens stdin between runs" % (filename, process),
                )

    def test_add_profile_page_is_reachable_from_the_keyboard(self):
        self.assertNotIn("if (page === 0 || page === 3", self.widget)
        self.assertIn('keys.push("add-back")', self.widget)
        self.assertIn('keys.push("add-input")', self.widget)
        self.assertIn('keys.push("add-submit")', self.widget)
        self.assertIn(
            "root.focusPageField(\"add-input\", content ? content.addInput : null)",
            self.widget,
        )
        self.assertIn('root.leavePageField("add-input", addInput)', self.widget)
        self.assertIn(
            'hasCursor: root.cursorActive && root.pageCursorKey === "add-submit"',
            self.widget,
        )

    def test_add_profile_kind_chip_is_sized_by_the_row_layout(self):
        self.assertIn(
            "Layout.preferredWidth: kindLabel.implicitWidth + Style.space(18)",
            self.widget,
        )
        self.assertIn("Layout.preferredHeight: Style.space(24)", self.widget)
        self.assertNotIn("width: kindLabel.implicitWidth + Style.space(18)", self.widget)

    def test_every_qml_text_sink_is_plain_text(self):
        for match in re.finditer(r"(?<![\w.])Text\s*\{", self.widget):
            open_brace = match.end() - 1
            depth = 0
            quote = None
            escaped = False
            end = None
            for index in range(open_brace, len(self.widget)):
                char = self.widget[index]
                if quote:
                    if escaped:
                        escaped = False
                    elif char == "\\":
                        escaped = True
                    elif char == quote:
                        quote = None
                    continue
                if char in ('"', "'", "`"):
                    quote = char
                elif char == "{":
                    depth += 1
                elif char == "}":
                    depth -= 1
                    if depth == 0:
                        end = index
                        break
            self.assertIsNotNone(end, self.widget[match.start():match.start() + 80])
            block = self.widget[open_brace:end + 1]
            self.assertIn(
                "textFormat: Text.PlainText",
                block,
                self.widget[match.start():match.start() + 120],
            )


if __name__ == "__main__":
    unittest.main()
