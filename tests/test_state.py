import unittest

from support import FakeEnvironment, IsolatedCase, modern_state

from omahomo import commands, profiles, routing, state


class StateRobustnessTests(IsolatedCase):
    def test_broken_sections_are_normalized_instead_of_crashing(self):
        data = modern_state()
        data["version"] = "not-a-number"
        data["settings"] = "broken"
        data["runtime"] = [1, 2, 3]
        data["profiles"] = [None, "not-a-profile", 7]
        data["routing_profiles"] = [None, "route", 42]
        data["meta"] = ["bad"]
        data["sysproxy"] = "bad"
        data["subscription"] = "bad"
        self.write_state(data)

        st = state.load()

        self.assertEqual(st["version"], 2)
        self.assertIsInstance(st["settings"], dict)
        self.assertEqual(st["settings"]["port"], 7890)
        self.assertIsInstance(st["runtime"], dict)
        self.assertEqual(st["profiles"], [])
        self.assertEqual(st["routing_profiles"], [])
        self.assertIsInstance(st["meta"], dict)
        self.assertIsNone(st["sysproxy"])
        self.assertIsNone(st["subscription"])

    def test_broken_state_does_not_break_status(self):
        data = modern_state()
        data["settings"] = {"port": "not-a-port", "capture": "bogus"}
        data["runtime"] = {"enabled": "yes", "layers": []}
        data["profiles"] = [None]
        data["meta"] = None
        data["sysproxy"] = []
        self.write_state(data)
        env = self.patch_environment(FakeEnvironment(controller=False))

        result = commands.status()

        self.assertTrue(result["ok"])
        self.assertEqual(result["connection"]["capture"], {"socks": True, "system": False, "tun": False})
        self.assertEqual(result["settings"]["port"], 7890)
        self.assertIsInstance(env, FakeEnvironment)

    def test_malformed_profiles_do_not_break_profile_list(self):
        data = modern_state()
        data["profiles"] = [None, {"id": "sub-x", "kind": "subscription"}, "nope"]
        self.write_state(data)

        result = commands.profile_list()

        self.assertTrue(result["ok"])
        self.assertEqual(len(result["profiles"]), 1)
        self.assertEqual(result["profiles"][0]["id"], "sub-x")

    def test_needs_normalize_survives_non_mapping_routes(self):
        data = modern_state()
        data["routing_profiles"] = [None, 3, "x"]
        self.assertTrue(routing.needs_normalize(data))
        self.assertTrue(routing.normalize_state(data))
        self.assertEqual(data["routing_profiles"], [])
        self.assertFalse(routing.needs_normalize(data))

    def test_routing_switch_and_suggestion_are_normalized(self):
        data = modern_state()
        data["settings"]["routing_switch"] = "sometimes"
        data["settings"]["routing_suggestion"] = "bad"
        self.assertTrue(routing.needs_normalize(data))
        self.assertTrue(routing.normalize_state(data))
        self.assertEqual(data["settings"]["routing_switch"], "auto")
        self.assertEqual(data["settings"]["routing_suggestion"], {})
        data["settings"]["routing_switch"] = "ask"
        data["settings"]["routing_suggestion"] = {"id": "route-missing", "name": "Gone"}
        self.assertTrue(routing.normalize_state(data))
        self.assertEqual(data["settings"]["routing_suggestion"], {})

    def test_profile_migration_survives_non_mapping_entries(self):
        data = modern_state()
        data["version"] = 2
        data["profiles"] = [None, "x"]
        self.assertTrue(profiles.needs_migration(data))
        self.assertTrue(profiles.migrate(data))
        self.assertEqual(data["profiles"], [])
        self.assertEqual(data["version"], 4)


class NodeNamePersistenceTests(IsolatedCase):
    def test_saved_node_keeps_significant_spaces(self):
        data = modern_state()
        data["settings"]["last_node"] = "🇬🇧 Великобритания "
        data["runtime"]["selected"] = "🇬🇧 Великобритания "
        self.write_state(data)

        st = state.load()

        self.assertEqual(st["settings"]["last_node"], "🇬🇧 Великобритания ")
        self.assertEqual(st["runtime"]["selected"], "🇬🇧 Великобритания ")

    def test_saved_node_is_not_truncated_to_empty(self):
        data = modern_state()
        data["settings"]["last_node"] = " "
        self.write_state(data)
        st = state.load()
        self.assertEqual(st["settings"]["last_node"], "AUTO")
