import unittest
from unittest import mock

from support import FakeEnvironment, IsolatedCase, legacy_state, modern_state

from omahomo import commands, paths, state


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
            self.assertEqual(st["version"], 8)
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


class ConnectRollbackTests(IsolatedCase):
    def test_failed_mode_switch_keeps_a_working_session(self):
        env = FakeEnvironment(mixed_port=7890)
        self.patch_environment(env)
        self.write_state(modern_state(enabled=True))
        with mock.patch.object(commands, "_ensure_ready"), \
                mock.patch.object(commands, "_apply_capture", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                commands.connect("tun")
        st = state.load()
        self.assertTrue(st["runtime"]["enabled"])
        self.assertNotIn(("mixed", 0), env.calls)

    def test_failed_first_connect_ends_disconnected(self):
        env = FakeEnvironment(mixed_port=0)
        self.patch_environment(env)
        self.write_state(modern_state(enabled=False))
        with mock.patch.object(commands, "_ensure_ready"), \
                mock.patch.object(commands, "_apply_capture", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                commands.connect("socks")
        st = state.load()
        self.assertFalse(st["runtime"]["enabled"])
        self.assertIn(("mixed", 0), env.calls)


class SystemProxyRollbackTests(IsolatedCase):
    def test_incomplete_enable_unsets_proxy_environment(self):
        fake = mock.Mock(name="sysproxy")
        snap = {"mode": "'none'", "env": {}}
        fake.snapshot.return_value = snap
        fake.enable.return_value = snap
        fake.state.return_value = {"active": False}
        st = modern_state()
        with mock.patch.object(commands, "sysproxy", fake):
            with self.assertRaises(commands.CommandFailure):
                commands._enable_system(st, 7890)
        fake.disable.assert_called_once_with(snap)
        self.assertIsNone(st["sysproxy"])

    def test_enable_exception_unsets_proxy_environment(self):
        fake = mock.Mock(name="sysproxy")
        snap = {"mode": "'none'", "env": {}}
        fake.snapshot.return_value = snap
        fake.enable.side_effect = RuntimeError("hyprctl failed")
        fake.state.return_value = {"active": False}
        st = modern_state()
        with mock.patch.object(commands, "sysproxy", fake):
            with self.assertRaises(RuntimeError):
                commands._enable_system(st, 7890)
        fake.disable.assert_called_once_with(snap)
        self.assertIsNone(st["sysproxy"])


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

    def test_controller_drop_during_version_read_is_not_an_error(self):
        env = FakeEnvironment(mixed_port=7890)
        self.patch_environment(env)
        env.api.version.side_effect = RuntimeError("controller went away")
        self.write_state(modern_state(enabled=True))
        result = commands.status()
        self.assertTrue(result["ok"])
        self.assertEqual(result["core"]["version"], "")

    def test_failed_exit_ip_clears_the_cached_address(self):
        env = FakeEnvironment(mixed_port=7890)
        self.patch_environment(env)
        self.write_state(modern_state(enabled=True))
        data = state.load()
        data["meta"]["exit_ip"] = "203.0.113.9"
        state.save(data)
        env.manager.exit_ip.return_value = ""
        result = commands.exit_ip()
        self.assertFalse(result["ok"])
        self.assertEqual(result["ip"], "")
        self.assertEqual(state.load()["meta"]["exit_ip"], "")

    def test_disconnect_closes_sockets_left_on_the_port(self):
        env = FakeEnvironment(mixed_port=7890)
        self.patch_environment(env)
        self.write_state(modern_state(enabled=True))
        commands.disconnect()
        self.assertIn(("mixed", 0), env.calls)
        env.api.close_connections.assert_called_once_with()

    def test_test_all_returns_a_full_status_document(self):
        env = FakeEnvironment(mixed_port=7890)
        self.patch_environment(env)
        self.write_state(modern_state(enabled=True))
        result = commands.test_all()
        self.assertIn("connection", result)
        self.assertIn("profiles", result)
        self.assertEqual(result["delays"], {"Alpha": 12})


class ApiConnectionTests(unittest.TestCase):
    def test_close_connections_uses_delete(self):
        from omahomo.api import Api

        client = Api("/tmp/s", "secret")
        with mock.patch.object(client, "_request") as request:
            client.close_connections()
            request.assert_called_once_with("DELETE", "/connections")


if __name__ == "__main__":
    unittest.main()


class LatencyProbeTests(IsolatedCase):
    def _profile(self):
        return {
            "id": "sub-test",
            "kind": "subscription",
            "name": "TestVPN",
            "provider": "TestVPN",
            "url": "https://example.test/sub",
            "format": "clash",
            "interval_hours": 3,
            "node_count": 2,
            "updated_at": 1700000000,
            "sha256": "a" * 64,
            "last_node": "AUTO",
        }

    def _state(self):
        profile = self._profile()
        return modern_state(enabled=True, profiles_list=[profile], active=profile["id"])

    def test_probe_measures_the_visible_node(self):
        env = FakeEnvironment(mixed_port=7890)
        self.patch_environment(env)
        self.write_state(self._state())
        env.manager.current_node.return_value = ("AUTO", "Alpha")
        env.manager.node_delays.return_value = {"Alpha": 44}

        result = commands.probe()

        env.api.node_delay.assert_called_once_with("Alpha")
        self.assertEqual(result["probed"], "Alpha")
        rows = {row["name"]: row["delay"] for row in result["nodes"]}
        self.assertEqual(rows["Alpha"], 44)


class SessionRestoreTests(IsolatedCase):
    def _profile(self):
        return {
            "id": "sub-test",
            "kind": "subscription",
            "name": "TestVPN",
            "provider": "TestVPN",
            "url": "https://example.test/sub",
            "format": "clash",
            "interval_hours": 3,
            "node_count": 2,
            "updated_at": 1700000000,
            "sha256": "a" * 64,
            "last_node": "AUTO",
        }

    def _write_connected_state(self, login=False, boot_id="old-boot"):
        profile = self._profile()
        data = modern_state(
            enabled=True,
            profiles_list=[profile],
            active=profile["id"],
            extra_settings={"connect_on_login": login},
        )
        data["runtime"]["boot_id"] = boot_id
        self.write_state(data)
        paths.profile_file(profile["id"]).write_text(
            "proxies:\n  - name: Alpha\n    type: vless\n", encoding="utf-8"
        )

    def test_reconcile_drops_a_previous_session_after_reboot(self):
        env = FakeEnvironment(mixed_port=7890)
        self.patch_environment(env)
        self._write_connected_state(login=False)

        with mock.patch.object(commands.state, "boot_id", return_value="new-boot"):
            result = commands.reconcile()

        self.assertFalse(state.load()["runtime"]["enabled"])
        self.assertFalse(result["connection"]["desired"])
        self.assertIn(("mixed", 0), env.calls)

    def test_status_does_not_request_reconcile_after_reboot(self):
        env = FakeEnvironment(mixed_port=7890)
        self.patch_environment(env)
        self._write_connected_state(login=False)

        with mock.patch.object(commands.state, "boot_id", return_value="new-boot"):
            result = commands.status()

        self.assertFalse(result["connection"]["desired"])
        self.assertTrue(state.load()["runtime"]["enabled"])

    def test_reconcile_restores_an_opted_in_session_after_reboot(self):
        env = FakeEnvironment(mixed_port=7890)
        self.patch_environment(env)
        self._write_connected_state(login=True)

        with mock.patch.object(commands.state, "boot_id", return_value="new-boot"):
            commands.reconcile()

        saved = state.load()
        self.assertTrue(saved["runtime"]["enabled"])
        self.assertEqual(saved["runtime"]["boot_id"], "new-boot")

    def test_connect_records_the_current_boot(self):
        env = FakeEnvironment(mixed_port=7890)
        self.patch_environment(env)
        profile = self._profile()
        self.write_state(
            modern_state(profiles_list=[profile], active=profile["id"])
        )
        paths.profile_file(profile["id"]).write_text(
            "proxies:\n  - name: Alpha\n    type: vless\n", encoding="utf-8"
        )

        with mock.patch.object(commands.state, "boot_id", return_value="boot-a"):
            commands.connect()

        self.assertEqual(state.load()["runtime"]["boot_id"], "boot-a")

    def test_background_work_does_not_reapply_a_stale_session(self):
        env = FakeEnvironment(mixed_port=7890)
        self.patch_environment(env)
        self._write_connected_state(login=False)

        with mock.patch.object(commands.state, "boot_id", return_value="new-boot"):
            commands._reapply_runtime(state.load())

        self.assertNotIn(("mixed", 7890), env.calls)
