import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOGS = ("en", "ru")


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.catalogs = {
            name: json.loads((ROOT / "i18n" / (name + ".json")).read_text())
            for name in CATALOGS
        }

    def test_catalogs_have_the_same_keys(self):
        keys = set(self.catalogs["en"])
        self.assertEqual(keys, set(self.catalogs["ru"]))
        for name, catalog in self.catalogs.items():
            for key, value in catalog.items():
                if isinstance(value, dict):
                    self.assertTrue(value and all(isinstance(item, str) and item for item in value.values()), key)
                else:
                    self.assertTrue(isinstance(value, str) and value, key)

    def test_placeholders_survive_translation(self):
        for key in (
            "vpn.expires",
            "vpn.trafficOf",
            "vpn.routingIgnored",
            "vpn.routingRuleSetsCount",
            "vpn.routingRuleSetsCached",
            "vpn.routingProviderEvery",
            "vpn.routingMoreItems",
        ):
            for name, catalog in self.catalogs.items():
                self.assertIn("%1", catalog[key], "%s %s" % (name, key))


if __name__ == "__main__":
    unittest.main()
