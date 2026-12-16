import unittest
from unittest import mock

from support import FakeEnvironment, IsolatedCase, modern_state

from omahomo import commands, paths

PROFILE = {
    "id": "p1",
    "kind": "local",
    "name": "Test VPN",
    "format": "clash",
    "node_count": 2,
    "updated_at": 1700000000,
}


class DoctorTests(IsolatedCase):
    def prepare(self, env=None, capture=None, enabled=False, profiles_list=None, active=""):
        env = env or FakeEnvironment()
        self.patch_environment(env)
        data = modern_state(
            capture=capture or {"socks": True, "system": False, "tun": False},
            enabled=enabled,
            profiles_list=profiles_list if profiles_list is not None else [PROFILE],
            active=active or "p1",
        )
        self.write_state(data)
        self.write_config("mixed-port: 7890\n")
        return env

    def check(self, result, check_id):
        return next(item for item in result["checks"] if item["id"] == check_id)

    def test_disabled_tun_is_not_a_failure(self):
        self.prepare(enabled=True)
        result = commands.doctor()
        self.assertTrue(result["ok"])
        self.assertEqual(result["failures"], 0)
        self.assertEqual(self.check(result, "tun")["state"], "off")
        self.assertEqual(self.check(result, "system_proxy")["state"], "off")

    def test_disconnected_setup_has_no_failures(self):
        env = self.prepare(enabled=False)
        env.manager.controller_up.return_value = False
        result = commands.doctor()
        self.assertEqual(result["failures"], 0, result["checks"])
        self.assertEqual(self.check(result, "controller")["state"], "off")
        self.assertEqual(self.check(result, "listener")["state"], "off")
        self.assertEqual(self.check(result, "dns")["state"], "off")

    def test_tun_without_a_service_fails_with_setup_hint(self):
        env = self.prepare(capture={"socks": True, "system": False, "tun": True})
        env.manager.unit_exists.return_value = False
        result = commands.doctor()
        tun = self.check(result, "tun")
        self.assertEqual(tun["state"], "fail")
        self.assertEqual(tun["hint"], "tun-setup")
        self.assertFalse(result["ok"])

    def test_tun_interface_missing_while_connected_fails(self):
        env = self.prepare(capture={"socks": True, "system": False, "tun": True}, enabled=True)
        env.manager.cap_effective.return_value = True
        env.manager.tun_iface.return_value = False
        result = commands.doctor()
        tun = self.check(result, "tun")
        self.assertEqual(tun["state"], "fail")
        self.assertEqual(tun["detail"], "interface absent")
        self.assertEqual(tun["hint"], "reconnect")

    def test_tun_ready_with_service_while_disconnected_is_ok(self):
        env = self.prepare(capture={"socks": True, "system": False, "tun": True})
        env.manager.unit_exists.return_value = True
        result = commands.doctor()
        self.assertEqual(self.check(result, "tun")["state"], "ok")

    def test_inactive_outdated_unit_is_a_warning_with_outdated_hint(self):
        env = self.prepare(enabled=False)
        env.manager.unit_exists.return_value = True
        env.manager.unit_outdated.return_value = True
        env.manager.unit_active.return_value = False
        result = commands.doctor()
        item = self.check(result, "tun_setup")
        self.assertEqual(item["state"], "warn")
        self.assertEqual(item["hint"], "tun-outdated")
        self.assertEqual(result["failures"], 0, result["checks"])

    def test_active_outdated_unit_is_a_failure(self):
        env = self.prepare(enabled=False)
        env.manager.unit_exists.return_value = True
        env.manager.unit_outdated.return_value = True
        env.manager.unit_active.return_value = True
        result = commands.doctor()
        item = self.check(result, "tun_setup")
        self.assertEqual(item["state"], "fail")
        self.assertEqual(item["hint"], "tun-outdated")
        self.assertEqual(result["failures"], 1, result["checks"])

    def test_closed_listener_while_connected_fails(self):
        env = self.prepare(enabled=True)
        env.manager.api().configs.return_value = {"mixed-port": 0, "mode": "rule"}
        result = commands.doctor()
        listener = self.check(result, "listener")
        self.assertEqual(listener["state"], "fail")
        self.assertEqual(listener["hint"], "reconnect")

    def test_lost_controller_while_connected_fails(self):
        env = self.prepare(enabled=True)
        env.manager.controller_up.return_value = False
        result = commands.doctor()
        self.assertEqual(self.check(result, "controller")["state"], "fail")
        self.assertEqual(self.check(result, "controller")["hint"], "reconnect")

    def test_missing_core_offers_install(self):
        env = self.prepare()
        env.manager.mihomo_bin.return_value = ""
        result = commands.doctor()
        self.assertEqual(self.check(result, "mihomo")["state"], "fail")
        self.assertEqual(self.check(result, "mihomo")["hint"], "install-core")
        self.assertEqual(result["failures"], 1)

    def test_invalid_config_fails_with_a_regenerate_hint(self):
        self.prepare()
        with mock.patch.object(commands.config, "validate", return_value=(False, "bad yaml")):
            result = commands.doctor()
        item = self.check(result, "config_valid")
        self.assertEqual(item["state"], "fail")
        self.assertEqual(item["hint"], "regenerate-config")
        self.assertIn("bad yaml", item["detail"])

    def test_config_check_validates_the_runtime_config(self):
        env = self.prepare()
        with mock.patch.object(commands.config, "validate", return_value=(True, "ok")) as validate:
            result = commands.doctor()
        validate.assert_called_once_with(env.manager.mihomo_bin(), paths.config_file())
        self.assertEqual(self.check(result, "config_valid")["state"], "ok")

    def test_stray_system_proxy_is_a_failure(self):
        env = self.prepare(enabled=False)
        env.sys_state["active"] = True
        result = commands.doctor()
        item = self.check(result, "system_proxy")
        self.assertEqual(item["state"], "fail")
        self.assertEqual(item["hint"], "clear-system-proxy")

    def test_system_proxy_missing_while_connected_fails(self):
        self.prepare(capture={"socks": True, "system": True, "tun": False}, enabled=True)
        result = commands.doctor()
        item = self.check(result, "system_proxy")
        self.assertEqual(item["state"], "fail")
        self.assertEqual(item["hint"], "reconnect")

    def test_dns_query_failure_when_connected_fails(self):
        env = self.prepare(enabled=True)
        env.api.dns_query.side_effect = RuntimeError("no answer")
        result = commands.doctor()
        item = self.check(result, "dns")
        self.assertEqual(item["state"], "fail")
        self.assertIn("query failed", item["detail"])

    def test_no_profiles_is_a_setup_issue(self):
        env = self.prepare(profiles_list=[], active="")
        env.manager.controller_up.return_value = False
        result = commands.doctor()
        item = self.check(result, "profile")
        self.assertEqual(item["state"], "fail")
        self.assertEqual(item["hint"], "add-profile")


if __name__ == "__main__":
    unittest.main()


class RoutingDoctorTests(IsolatedCase):
    def test_invalid_routing_profile_is_reported(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        route_id = "route-0123456789ab"
        data = modern_state(profiles_list=[PROFILE], active="p1")
        data["settings"]["routing"] = route_id
        data["routing_profiles"] = [
            {
                "id": route_id,
                "name": "Broken",
                "source": "manual",
                "yaml": "rules:\n  - MATCH,MissingGroup\n",
                "auto_update": False,
                "interval_hours": 0,
            }
        ]
        self.write_state(data)
        self.write_config("mixed-port: 7890\n")
        result = commands.doctor()
        item = next(check for check in result["checks"] if check["id"] == "routing")
        self.assertEqual(item["state"], "fail")
        self.assertEqual(item["hint"], "select-routing")
