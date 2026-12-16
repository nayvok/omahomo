import json
import re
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
            "vpn.doctorIssues": ("%1",),
            "vpn.doctorWarnings": ("%1",),
        }
        for key, placeholders in keys.items():
            for name, catalog in self.catalogs.items():
                for placeholder in placeholders:
                    self.assertIn(placeholder, catalog[key], "%s %s %s" % (name, key, placeholder))

    @staticmethod
    def _forms(value):
        return list(value.values()) if isinstance(value, dict) else [value]

    @staticmethod
    def _placeholders(text):
        return set(re.findall(r"%\d+", text))

    def test_every_catalog_placeholder_matches_english(self):
        for key, english in self.catalogs["en"].items():
            wanted = set()
            for form in self._forms(english):
                wanted |= self._placeholders(form)
            for name in CATALOGS:
                for form in self._forms(self.catalogs[name][key]):
                    self.assertEqual(
                        self._placeholders(form),
                        wanted,
                        "%s %s %r" % (name, key, form),
                    )

    def test_count_summaries_read_well_for_one_item(self):
        # These summaries can count a single rule, rule set or group. Label
        # style ("rules: 1") keeps the English wording grammatical at 1.
        keys = (
            "vpn.routingCheckOk",
            "vpn.routingRuleSetsSummary",
            "vpn.routingGroupMembers",
        )
        for name, catalog in self.catalogs.items():
            for key in keys:
                for form in self._forms(catalog[key]):
                    self.assertNotRegex(
                        form,
                        r"%\d+\s+(?:rules|sets|groups|members)\b",
                        "%s %s %r" % (name, key, form),
                    )

    def test_plural_categories_are_language_appropriate(self):
        self.assertEqual(
            sorted(self.catalogs["en"]["vpn.serverCount"]),
            ["one", "other"],
        )
        self.assertEqual(
            sorted(self.catalogs["ru"]["vpn.serverCount"]),
            ["few", "many", "one", "other"],
        )


if __name__ == "__main__":
    unittest.main()
