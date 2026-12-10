import unittest

from support import FakeEnvironment, IsolatedCase, legacy_state, modern_state

from omahomo import commands, state


class CaptureMigrationTests(IsolatedCase):
    def test_mode_mapping(self):
        cases = {
            "socks": {"socks": True, "system": False, "tun": False},
            "system": {"socks": True, "system": True, "tun": False},
            "tun": {"socks": True, "system": False, "tun": True},
            "bogus": {"socks": True, "system": False, "tun": False},
        }
        for mode, expected in cases.items():
            self.write_state(legacy_state(mode=mode))
            st = state.load()
            self.assertEqual(st["version"], 2)
            self.assertEqual(st["settings"]["capture"], expected)
            self.assertEqual(st["runtime"]["layers"], expected)
            self.assertEqual(st["settings"]["mode"], state.primary_mode(expected))

    def test_system_implies_socks_and_unknown_keys_are_ignored(self):
        data = modern_state()
        data["settings"]["capture"] = {"system": True, "bogus": True}
        self.write_state(data)
        st = state.load()
        self.assertEqual(st["settings"]["capture"], {"socks": True, "system": True, "tun": False})

    def test_empty_capture_falls_back_to_saved_mode(self):
        data = modern_state()
        data["settings"]["capture"] = {}
        data["settings"]["mode"] = "tun"
        self.write_state(data)
        st = state.load()
        self.assertEqual(st["settings"]["capture"], {"socks": True, "system": False, "tun": True})

    def test_migration_is_idempotent(self):
        self.write_state(legacy_state(mode="tun"))
        first = state.load()
        second = state.load()
        self.assertEqual(first, second)


class CaptureApplyTests(IsolatedCase):
    def test_failed_port_change_restores_the_old_port(self):
        env = FakeEnvironment(mixed_port=7890)
        self.patch_environment(env)
        self.write_state(modern_state(enabled=True))
        import unittest.mock as mock

        with mock.patch.object(commands, "_apply_capture", side_effect=RuntimeError("capture failed")):
            with self.assertRaises(RuntimeError):
                commands.settings_set("port", "7891")
        self.assertEqual(state.load()["settings"]["port"], 7890)
        self.assertIn(("mixed", 7890), env.calls)

    def test_listener_then_system_then_tun_last(self):
        env = FakeEnvironment(mixed_port=7890)
        self.patch_environment(env)
        self.write_state(modern_state(enabled=True))
        result = commands.set_capture("socks,system,tun")
        self.assertTrue(result["ok"])
        names = env.names()
        self.assertLess(names.index("mixed"), names.index("sysproxy"))
        self.assertLess(names.index("sysproxy"), names.index("tun"))
        self.assertEqual(result["connection"]["capture"], {"socks": True, "system": True, "tun": True})

    def test_turning_tun_off_happens_before_listener_changes(self):
        env = FakeEnvironment(mixed_port=7890, tun_iface=True)
        self.patch_environment(env)
        self.write_state(modern_state(capture={"socks": True, "system": False, "tun": True}, enabled=True))
        commands.set_capture("socks")
        names = env.names()
        self.assertEqual(names[0], "tun")
        self.assertIn(("tun", False), env.calls)

    def test_disabling_system_restores_a_snapshot_we_own(self):
        env = FakeEnvironment(mixed_port=7890, system_active=True)
        self.patch_environment(env)
        data = modern_state(capture={"socks": True, "system": True, "tun": False}, enabled=True)
        data["sysproxy"] = {"mode": "'none'", "env": {}}
        self.write_state(data)
        commands.set_capture("socks")
        self.assertIn(("sysproxy", "off"), env.calls)
        self.assertEqual(state.load()["settings"]["capture"], {"socks": True, "system": False, "tun": False})

    def test_user_proxy_without_snapshot_is_not_touched(self):
        env = FakeEnvironment(mixed_port=7890, system_active=True)
        self.patch_environment(env)
        self.write_state(modern_state(capture={"socks": True, "system": True, "tun": False}, enabled=True))
        commands.set_capture("socks")
        self.assertNotIn(("sysproxy", "off"), env.calls)

    def test_tun_failure_rolls_back_layers(self):
        env = FakeEnvironment(mixed_port=7890, tun_iface=False, cap=True)
        self.patch_environment(env)

        def explode(enabled):
            raise RuntimeError("tun exploded")

        env.manager.set_tun.side_effect = explode
        self.write_state(modern_state(enabled=True))
        with self.assertRaises(commands.CommandFailure):
            commands.set_capture("socks,tun")
        st = state.load()
        self.assertEqual(st["settings"]["capture"], {"socks": True, "system": False, "tun": False})
        self.assertEqual(st["runtime"]["layers"], {"socks": True, "system": False, "tun": False})

    def test_tun_without_capabilities_is_refused_before_changes(self):
        env = FakeEnvironment(mixed_port=7890, cap=False)
        self.patch_environment(env)
        self.write_state(modern_state(enabled=True))
        with self.assertRaises(commands.CommandFailure):
            commands.set_capture("socks,tun")
        self.assertNotIn(("tun", True), env.calls)
        self.assertEqual(state.load()["settings"]["capture"]["tun"], False)


class CaptureGuardTests(IsolatedCase):
    def test_socks_cannot_leave_while_system_is_on(self):
        self.write_state(modern_state(capture={"socks": True, "system": True, "tun": False}))
        with self.assertRaises(commands.CommandFailure):
            commands.toggle_capture("socks")

    def test_last_layer_cannot_be_turned_off(self):
        self.write_state(modern_state())
        with self.assertRaises(commands.CommandFailure):
            commands.toggle_capture("socks")

    def test_unknown_layer_is_rejected(self):
        self.write_state(modern_state())
        with self.assertRaises(commands.CommandFailure):
            commands.toggle_capture("quic")

    def test_system_toggle_adds_socks(self):
        env = FakeEnvironment(mixed_port=7890)
        self.patch_environment(env)
        self.write_state(modern_state())
        result = commands.toggle_capture("system")
        self.assertEqual(result["connection"]["capture"], {"socks": True, "system": True, "tun": False})


class CaptureStatusTests(IsolatedCase):
    def test_socks_enabled(self):
        env = FakeEnvironment(mixed_port=7890)
        self.patch_environment(env)
        self.write_state(modern_state(enabled=True))
        self.assertTrue(commands.status()["connection"]["enabled"])

    def test_tun_only_enabled(self):
        env = FakeEnvironment(mixed_port=0, tun_iface=True, cap=True)
        self.patch_environment(env)
        self.write_state(modern_state(capture={"socks": False, "system": False, "tun": True}, enabled=True))
        result = commands.status()
        self.assertTrue(result["connection"]["enabled"])
        self.assertTrue(result["connection"]["capture_active"]["tun"])

    def test_system_enabled(self):
        env = FakeEnvironment(mixed_port=7890, system_active=True)
        self.patch_environment(env)
        self.write_state(modern_state(capture={"socks": True, "system": True, "tun": False}, enabled=True))
        self.assertTrue(commands.status()["connection"]["enabled"])

    def test_closed_listener_is_not_connected(self):
        env = FakeEnvironment(mixed_port=0)
        self.patch_environment(env)
        self.write_state(modern_state(enabled=True))
        result = commands.status()
        self.assertFalse(result["connection"]["enabled"])
        self.assertFalse(result["connection"]["capture_active"]["socks"])

    def test_exit_ip_uses_proxy_for_socks_and_direct_for_tun(self):
        env = FakeEnvironment(mixed_port=7890, tun_iface=True)
        self.patch_environment(env)
        self.write_state(modern_state(capture={"socks": True, "system": False, "tun": True}, enabled=True))
        commands.exit_ip()
        env.manager.exit_ip.assert_called_with(7890, True)
        self.write_state(modern_state(capture={"socks": False, "system": False, "tun": True}, enabled=True))
        commands.exit_ip()
        env.manager.exit_ip.assert_called_with(7890, False)

    def test_test_all_returns_a_full_status_document(self):
        env = FakeEnvironment(mixed_port=7890)
        self.patch_environment(env)
        self.write_state(modern_state(enabled=True))
        result = commands.test_all()
        self.assertIn("connection", result)
        self.assertIn("profiles", result)
        self.assertEqual(result["delays"], {"Alpha": 12})


if __name__ == "__main__":
    unittest.main()
