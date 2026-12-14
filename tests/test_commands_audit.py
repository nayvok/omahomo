"""Regressions for command-level state transitions and rollbacks."""

import unittest
from unittest import mock

from support import (
    FakeEnvironment,
    IsolatedCase,
    SAMPLE_SUB,
    SECOND_SUB,
    headers_for,
    modern_state,
)

from omahomo import commands, paths, routing, state, util

PROFILE = {
    "id": "sub-audit",
    "kind": "subscription",
    "name": "Audit VPN",
    "provider": "Audit VPN",
    "url": "https://example.test/audit",
    "format": "clash",
    "interval_hours": 3,
    "node_count": 2,
    "updated_at": 1700000000,
    "sha256": "0" * 64,
    "last_node": "AUTO",
}


LINK = (
    "vless://11111111-1111-1111-1111-111111111111@ws.example:443"
    "?type=ws&security=tls&sni=ws.example&path=%2Fws#Test%20WS"
)


class DuplicateLinksTests(IsolatedCase):
    def test_adding_only_duplicates_clears_a_stale_error(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        self.write_state(modern_state())
        commands.profile_add_links(LINK)
        data = state.load()
        data["meta"]["last_error"] = "previous failure"
        data["meta"]["last_error_at"] = 1700000000
        state.save(data)

        result = commands.profile_add_links(LINK)

        self.assertTrue(result["ok"])
        self.assertEqual(result["summary"]["added"], 0)
        self.assertEqual(result["summary"]["duplicates"], 1)
        self.assertEqual(state.load()["meta"]["last_error"], "")


class RoutingRemovePersistenceTests(IsolatedCase):
    def test_removing_an_unselected_routing_profile_is_persisted(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        self.write_state(modern_state())
        first = commands.routing_import(
            "rules:\n  - DOMAIN-SUFFIX,first.example,DIRECT\n  - MATCH,PROXY\n", "First"
        )["routing_added"]
        second = commands.routing_import(
            "rules:\n  - DOMAIN-SUFFIX,second.example,DIRECT\n  - MATCH,PROXY\n", "Second"
        )["routing_added"]
        commands.routing_set(first)

        removed = commands.routing_remove(second)

        self.assertEqual([item["id"] for item in removed["routing"]["profiles"]], [first])
        saved = state.load()
        self.assertEqual([item["id"] for item in saved["routing_profiles"]], [first])
        self.assertEqual(routing.selected(saved), first)


class ConnectFailureTests(IsolatedCase):
    def test_failure_after_the_listener_opens_closes_it_again(self):
        env = FakeEnvironment(mixed_port=0)
        self.patch_environment(env)
        self.write_state(modern_state(enabled=False))
        env.manager.groups.side_effect = RuntimeError("controller failed")

        with mock.patch.object(commands, "_ensure_ready"):
            with self.assertRaises(RuntimeError):
                commands.connect("socks")

        self.assertIn(("mixed", 0), env.calls)
        self.assertFalse(state.load()["runtime"]["enabled"])


class TeardownFailureTests(IsolatedCase):
    def _connected_state(self, capture):
        data = modern_state(
            enabled=True,
            capture=capture,
            profiles_list=[PROFILE],
            active=PROFILE["id"],
        )
        data["sysproxy"] = {"mode": "'none'", "env": {}}
        return data

    def test_removing_the_last_profile_reports_a_proxy_teardown_failure(self):
        env = FakeEnvironment(mixed_port=7890, system_active=True)
        self.patch_environment(env)
        self.write_state(
            self._connected_state({"socks": True, "system": True, "tun": False})
        )
        env.sysproxy.disable.side_effect = RuntimeError("gsettings failed")

        with self.assertRaises(commands.CommandFailure) as caught:
            commands.profile_remove(PROFILE["id"])

        self.assertIn("could not turn off", str(caught.exception))
        saved = state.load()
        self.assertEqual([item["id"] for item in saved["profiles"]], [PROFILE["id"]])
        self.assertTrue(saved["runtime"]["enabled"])
        self.assertIn("gsettings failed", saved["meta"]["last_error"])
        self.assertTrue(env.sys_state["active"])

    def test_removing_the_last_manual_node_reports_a_proxy_teardown_failure(self):
        manual = {
            "id": "manual",
            "kind": "manual",
            "name": "Mine",
            "format": "manual",
            "nodes": [{"id": "n-1", "name": "One"}],
            "node_count": 1,
            "last_node": "One",
        }
        env = FakeEnvironment(mixed_port=7890, system_active=True)
        self.patch_environment(env)
        data = modern_state(
            enabled=True,
            capture={"socks": True, "system": True, "tun": False},
            profiles_list=[manual],
            active="manual",
        )
        data["sysproxy"] = {"mode": "'none'", "env": {}}
        self.write_state(data)
        env.sysproxy.disable.side_effect = RuntimeError("gsettings failed")

        with self.assertRaises(commands.CommandFailure):
            commands.profile_remove_node("manual", "One")

        saved = state.load()
        self.assertEqual([item["id"] for item in saved["profiles"]], ["manual"])
        self.assertEqual(saved["profiles"][0]["node_count"], 1)
        self.assertTrue(saved["runtime"]["enabled"])
        self.assertIn("gsettings failed", saved["meta"]["last_error"])
        self.assertTrue(env.sys_state["active"])


class SystemProxyCleanupTests(IsolatedCase):
    def _fake(self, snap, enable=None):
        fake = mock.Mock(name="sysproxy")
        fake.snapshot.return_value = snap
        fake.enable.return_value = snap
        if enable is not None:
            fake.enable.side_effect = enable
        fake.state.return_value = {"active": False}
        fake.disable.side_effect = RuntimeError("gsettings failed")
        return fake

    def test_failed_cleanup_keeps_the_snapshot_when_enable_raises(self):
        snap = {"mode": "'none'", "env": {"http_proxy": "http://old:1"}}
        st = modern_state()
        with mock.patch.object(
            commands, "sysproxy", self._fake(snap, RuntimeError("hyprctl failed"))
        ):
            with self.assertRaisesRegex(RuntimeError, "hyprctl failed"):
                commands._enable_system(st, 7890)
        self.assertEqual(st["sysproxy"], snap)

    def test_failed_cleanup_keeps_the_snapshot_when_enable_is_inactive(self):
        snap = {"mode": "'none'", "env": {"http_proxy": "http://old:1"}}
        st = modern_state()
        st["sysproxy"] = snap
        with mock.patch.object(commands, "sysproxy", self._fake(snap)):
            with self.assertRaises(commands.CommandFailure):
                commands._enable_system(st, 7890)
        self.assertEqual(st["sysproxy"], snap)


class CaptureRollbackTests(IsolatedCase):
    def test_failed_tun_removes_system_proxy_enabled_in_the_same_attempt(self):
        env = FakeEnvironment(mixed_port=7890)
        self.patch_environment(env)
        self.write_state(modern_state(enabled=True))
        env.manager.set_tun.side_effect = RuntimeError("tun failed")

        with self.assertRaises(commands.CommandFailure):
            commands.set_capture("socks,system,tun")

        self.assertFalse(env.sys_state["active"])
        self.assertIsNone(state.load()["sysproxy"])


class RefreshRollbackTests(IsolatedCase):
    def _subscription(self):
        return dict(
            PROFILE,
            **{
                "id": "sub-1",
                "url": "https://example.test/one",
                "last_checked": 0,
                "auto_update": True,
                "interval_hours": 1,
            },
        )

    def test_refresh_all_reports_only_the_profiles_it_kept(self):
        env = FakeEnvironment(mixed_port=7890)
        self.patch_environment(env)
        self.write_state(modern_state())
        fetch = self.patch_fetch(
            (SAMPLE_SUB, headers_for("One"), "u1"),
            (SECOND_SUB, headers_for("One"), "u2"),
        )
        first = commands.profile_add_subscription("https://example.test/one")["profile"]["id"]
        second = commands.profile_add_subscription("https://example.test/two")["profile"]["id"]
        first_cache = paths.profile_file(first).read_text()
        second_cache = paths.profile_file(second).read_text()
        fetch.side_effect = [
            (SAMPLE_SUB, headers_for("One"), "u3"),
            (SECOND_SUB, headers_for("One"), "u4"),
        ]
        env.manager.reload_config.side_effect = RuntimeError("reload failed")

        result = commands.profile_refresh_all()

        self.assertEqual(result["summary"]["updated"], [])
        self.assertEqual(
            {item["id"] for item in result["summary"]["failed"]}, {first, second}
        )
        self.assertEqual(paths.profile_file(first).read_text(), first_cache)
        self.assertEqual(paths.profile_file(second).read_text(), second_cache)

    def test_refresh_due_reports_only_the_profiles_it_kept(self):
        env = FakeEnvironment(mixed_port=7890)
        self.patch_environment(env)
        profile = self._subscription()
        data = modern_state(profiles_list=[profile], active=profile["id"])
        self.write_state(data)
        paths.profile_file(profile["id"]).write_text(SAMPLE_SUB, encoding="utf-8")
        cache_before = paths.profile_file(profile["id"]).read_text()
        self.patch_fetch((SECOND_SUB, headers_for("One"), "u2"))
        env.manager.reload_config.side_effect = RuntimeError("reload failed")

        result = commands.profile_refresh_due()

        self.assertEqual(result["summary"]["updated"], [])
        self.assertEqual(
            [item["id"] for item in result["summary"]["failed"]], [profile["id"]]
        )
        self.assertEqual(paths.profile_file(profile["id"]).read_text(), cache_before)

    def test_routing_due_rollback_restores_the_reported_status(self):
        env = FakeEnvironment(controller=True)
        self.patch_environment(env)
        self.write_state(modern_state(enabled=True))
        url = "https://example.test/r.yaml"
        old = "rules:\n  - DOMAIN-SUFFIX,old.example,DIRECT\n  - MATCH,PROXY\n"
        new = "rules:\n  - DOMAIN-SUFFIX,new.example,DIRECT\n  - MATCH,PROXY\n"
        self.patch_fetch((old, {}, url))
        profile_id = commands.routing_import(url, "Remote")["routing_added"]
        data = state.load()
        record = routing.find(data, profile_id)
        record["auto_update"] = True
        record["interval_hours"] = 1
        record["last_checked"] = 0
        data["settings"]["routing"] = profile_id
        state.save(data)
        env.manager.reload_config.side_effect = RuntimeError("reload failed")

        with mock.patch.object(
            commands.routing, "_fetch_yaml", return_value=(new, {}, url)
        ):
            result = commands.profile_refresh_due()

        self.assertEqual(result["summary"]["routing_updated"], [])
        self.assertEqual(
            [item["id"] for item in result["summary"]["routing_failed"]], [profile_id]
        )
        listed = next(
            item for item in result["routing"]["profiles"] if item["id"] == profile_id
        )
        self.assertEqual(listed["last_checked"], 0)
        saved = state.load()
        self.assertIn("old.example", routing.find(saved, profile_id)["yaml"])


class RoutingRefreshTests(IsolatedCase):
    def test_refresh_without_an_id_refreshes_the_selected_profile(self):
        env = FakeEnvironment(controller=False)
        self.patch_environment(env)
        self.write_state(modern_state())
        url = "https://example.test/r.yaml"
        self.patch_fetch(("rules:\n  - DOMAIN-SUFFIX,r.example,DIRECT\n  - MATCH,PROXY\n", {}, url))
        profile_id = commands.routing_import(url, "Remote")["routing_added"]
        data = state.load()
        data["settings"]["routing"] = profile_id
        state.save(data)
        with mock.patch.object(
            commands.routing, "_fetch_yaml", return_value=(None, {}, url)
        ):
            result = commands.routing_refresh()
        self.assertEqual(result["summary"]["routing_updated"], "")
        saved_state = state.load()
        self.assertGreater(routing.find(saved_state, profile_id)["last_checked"], 0)

    def test_refresh_rejects_the_selected_builtin_policy(self):
        env = FakeEnvironment(controller=False)
        self.patch_environment(env)
        self.write_state(modern_state())
        with self.assertRaisesRegex(commands.CommandFailure, "built-in"):
            commands.routing_refresh()


class SystemctlFailureTests(IsolatedCase):
    def _error(self):
        return util.CommandError(["systemctl"], -1, "", "timed out")

    def test_status_survives_systemctl_failures(self):
        env = FakeEnvironment(mixed_port=7890)
        self.patch_environment(env)
        self.write_state(
            modern_state(enabled=True, profiles_list=[PROFILE], active=PROFILE["id"])
        )
        error = self._error()
        env.manager.unit_facts.side_effect = error
        env.manager.unit_outdated.side_effect = error
        env.manager.cap_effective.side_effect = error

        result = commands.status()

        self.assertTrue(result["ok"])
        self.assertFalse(result["core"]["unit_active"])
        self.assertFalse(result["core"]["unit_outdated"])
        self.assertFalse(result["core"]["tun_caps"])

    def test_connect_does_not_recheck_systemd_after_capture_is_live(self):
        env = FakeEnvironment(mixed_port=7890)
        self.patch_environment(env)
        self.write_state(modern_state(enabled=False))
        env.manager.unit_active.side_effect = self._error()

        with mock.patch.object(commands, "_ensure_ready"):
            commands.connect("socks")

        self.assertTrue(state.load()["runtime"]["enabled"])

    def test_doctor_survives_systemctl_failures(self):
        env = FakeEnvironment(mixed_port=7890)
        self.patch_environment(env)
        self.write_state(
            modern_state(enabled=True, profiles_list=[PROFILE], active=PROFILE["id"])
        )
        error = self._error()
        env.manager.unit_active.side_effect = error
        env.manager.unit_exists.side_effect = error
        env.manager.unit_outdated.side_effect = error

        with mock.patch.object(
            commands, "run_ok", return_value=(True, "mihomo v1.19.0", "")
        ):
            result = commands.doctor()

        self.assertTrue(result["ok"], result["checks"])


class DoctorProbeTests(IsolatedCase):
    def test_a_hung_version_probe_is_reported_as_a_failed_check(self):
        env = FakeEnvironment(mixed_port=7890)
        self.patch_environment(env)
        self.write_state(
            modern_state(enabled=True, profiles_list=[PROFILE], active=PROFILE["id"])
        )
        error = util.CommandError(["/bin/true", "-v"], -1, "", "timed out")

        with mock.patch.object(commands, "run_ok", side_effect=error):
            result = commands.doctor()

        check = next(item for item in result["checks"] if item["id"] == "version")
        self.assertEqual(check["state"], "fail")
        self.assertFalse(result["ok"])


if __name__ == "__main__":
    unittest.main()
