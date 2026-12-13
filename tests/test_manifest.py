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
        self.assertIn(widget.get("defaultSection"), ("left", "center", "right"))
        self.assertIsInstance(widget.get("allowMultiple"), bool)
        schema = widget.get("schema")
        if schema is not None:
            self.assertIsInstance(schema, list)
            for item in schema:
                self.assertIn("key", item)
                self.assertIn("type", item)
                self.assertIn(item["key"], widget.get("defaults") or {})

    def test_plugin_id_matches_directory_and_qml(self):
        plugin_id = self.data["id"]
        widget = (ROOT / self.data["entryPoints"]["barWidget"]).read_text()
        self.assertIn('moduleName: "%s"' % plugin_id, widget)
        self.assertIn('ipcTarget: "%s"' % plugin_id, widget)


if __name__ == "__main__":
    unittest.main()
