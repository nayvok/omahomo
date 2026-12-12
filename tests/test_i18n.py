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
        keys = {
            "vpn.expires": ("%1",),
            "vpn.trafficOf": ("%1",),
            "vpn.routingIgnored": ("%1",),
            "vpn.routingRuleSetsCount": ("%1",),
            "vpn.routingRuleSetsCached": ("%1",),
            "vpn.routingProviderEvery": ("%1",),
            "vpn.routingMoreItems": ("%1",),
            "vpn.routingAutoChecked": ("%1",),
            "vpn.routingAutoEvery": ("%1",),
            "vpn.routingAutoNext": ("%1",),
            "vpn.routingGroupMembers": ("%1",),
            "vpn.routingGroupDefault": ("%1",),
            "vpn.routingRuleSetsSummary": ("%1", "%2"),
            "vpn.routingNextShort": ("%1",),
            "vpn.routingProviderShortDays": ("%1",),
            "vpn.routingProviderShortHours": ("%1",),
            "vpn.routingConfigSummary": ("%1", "%2"),
            "vpn.routingCheckOk": ("%1", "%2", "%3"),
        }
        for key, placeholders in keys.items():
            for name, catalog in self.catalogs.items():
                for placeholder in placeholders:
                    self.assertIn(placeholder, catalog[key], "%s %s %s" % (name, key, placeholder))


if __name__ == "__main__":
    unittest.main()
