import unittest

from support import FakeEnvironment, IsolatedCase, modern_state

from omahomo import commands, paths, profiles, routing, state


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

        self.assertEqual(st["version"], 8)
        self.assertIsInstance(st["settings"], dict)
        self.assertEqual(st["settings"]["port"], 7890)
        self.assertIsInstance(st["runtime"], dict)
        self.assertEqual(st["profiles"], [])
        self.assertEqual(st["routing_profiles"], [])
        self.assertIsInstance(st["meta"], dict)
        self.assertIsNone(st["sysproxy"])


    def test_lock_file_symlink_is_refused(self):
        paths.ensure_dirs()
        victim = paths.config_root() / "victim.lock"
        victim.write_text("keep")
        paths.lock_file().symlink_to(victim)

        with self.assertRaises(OSError):
            with state.locked():
                pass
        self.assertEqual(victim.read_text(), "keep")


    def test_state_file_symlink_is_ignored(self):
        paths.ensure_dirs()
        victim = paths.config_root() / "victim.json"
        victim.write_text('{"version": 8, "settings": {"port": 1234}}')
        paths.state_file().symlink_to(victim)

        st = state.load()

        self.assertEqual(st["settings"]["port"], 7890)
        self.assertEqual(victim.read_text(), '{"version": 8, "settings": {"port": 1234}}')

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

    def test_builtin_routing_overrides_are_validated(self):
        data = modern_state()
        data["routing_builtin"] = {
            "builtin:lan": {
                "name": "Home LAN",
                "yaml": "rules:\n  - MATCH,DIRECT\n",
                "updated_at": 1,
            }
        }
        self.assertFalse(routing.needs_normalize(data))
        data["routing_builtin"]["builtin:lan"]["yaml"] = "not a routing document"
        self.assertTrue(routing.needs_normalize(data))
        self.assertTrue(routing.normalize_state(data))
        self.assertEqual(data["routing_builtin"], {})

    def test_builtin_override_survives_schema_migration(self):
        data = modern_state()
        data["version"] = 5
        data["routing_builtin"] = {
            "builtin:global": {
                "name": "Work",
                "yaml": "rules:\n  - MATCH,PROXY\n",
                "updated_at": 2,
            }
        }
        self.assertTrue(routing.normalize_state(data))
        self.assertEqual(data["version"], 8)
        self.assertEqual(data["routing_builtin"]["builtin:global"]["name"], "Work")

    def test_legacy_routing_settings_are_removed(self):
        data = modern_state()
        data["settings"]["routing_switch"] = "ask"
        data["settings"]["routing_suggestion"] = {"id": "route-missing", "name": "Gone"}
        self.assertTrue(routing.needs_normalize(data))
        self.assertTrue(routing.normalize_state(data))
        self.assertNotIn("routing_switch", data["settings"])
        self.assertNotIn("routing_suggestion", data["settings"])
        data["settings"]["routing"] = "builtin:direct"
        self.assertTrue(routing.normalize_state(data))
        self.assertEqual(data["settings"]["routing"], "builtin:lan")

    def test_profile_migration_survives_non_mapping_entries(self):
        data = modern_state()
        data["version"] = 2
        data["profiles"] = [None, "x"]
        self.assertTrue(profiles.needs_migration(data))
        self.assertTrue(profiles.migrate(data))
        self.assertEqual(data["profiles"], [])
        self.assertEqual(data["version"], 4)


class SecretFileTests(IsolatedCase):
    def test_secret_does_not_follow_a_planted_symlink(self):
        paths.ensure_dirs()
        victim = paths.config_root() / "victim"
        victim.write_text("do-not-use")
        target = paths.secret_file()
        target.symlink_to(victim)

        value = state.secret()

        self.assertEqual(len(value), 48)
        self.assertNotEqual(value, "do-not-use")
        self.assertEqual(victim.read_text(), "do-not-use")
        self.assertFalse(target.is_symlink())
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)
        self.assertEqual(state.secret(), value)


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
