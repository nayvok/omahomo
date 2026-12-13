import unittest
from unittest import mock

from support import FakeEnvironment, IsolatedCase, modern_state

from omahomo import commands, config, dns, paths, state, util


class DnsModelTests(unittest.TestCase):
    def test_defaults_use_cloudflare_and_the_system_resolver(self):
        value = dns.normalize(None)
        self.assertEqual(value["mode"], "managed")
        self.assertEqual(value["remote"], ["https://1.1.1.1/dns-query"])
        self.assertEqual(value["direct"], ["system"])
        self.assertEqual(value["bootstrap"], ["1.1.1.1", "1.0.0.1"])
        self.assertEqual(value["proxy_server"], ["1.1.1.1", "1.0.0.1"])
        self.assertFalse(value["ipv6"])
        self.assertNotIn("enhanced_mode", value)

    def test_old_yandex_defaults_migrate_to_cloudflare(self):
        value = dns.normalize(
            {
                "mode": "auto",
                "remote": ["https://8.8.8.8/dns-query"],
                "direct": ["https://77.88.8.8/dns-query"],
                "bootstrap": ["77.88.8.8", "8.8.8.8"],
                "proxy_server": ["77.88.8.8", "1.1.1.1"],
            }
        )
        self.assertEqual(value["remote"], ["https://1.1.1.1/dns-query"])
        self.assertEqual(value["direct"], ["system"])
        self.assertEqual(value["bootstrap"], ["1.1.1.1", "1.0.0.1"])
        self.assertEqual(value["proxy_server"], ["1.1.1.1", "1.0.0.1"])
        self.assertEqual(value["mode"], "auto")

    def test_legacy_toggle_becomes_a_mode(self):
        self.assertEqual(dns.normalize({}, legacy_provider_dns=True)["mode"], "auto")
        self.assertEqual(dns.normalize({}, legacy_provider_dns=False)["mode"], "managed")

    def test_invalid_values_fall_back_without_raising(self):
        value = dns.normalize(
            {
                "mode": "bogus",
                "remote": ["bad\nserver"],
                "direct": [],
                "bootstrap": ["dns.google"],
                "proxy_server": ["1.1.1.1"],
                "ipv6": "yes",
            }
        )
        self.assertEqual(value["mode"], "managed")
        self.assertEqual(value["remote"], dns.DEFAULT["remote"])
        self.assertEqual(value["direct"], dns.DEFAULT["direct"])
        self.assertEqual(value["bootstrap"], dns.DEFAULT["bootstrap"])
        self.assertTrue(value["ipv6"])

    def test_validate_rejects_an_effective_detour(self):
        candidate = dns.normalize(None)
        candidate["remote"] = ["https://dns.google/dns-query#PROXY"]
        with self.assertRaises(ValueError):
            dns.validate(candidate)

    def test_validate_rejects_a_bootstrap_hostname(self):
        candidate = dns.normalize(None)
        candidate["bootstrap"] = ["dns.google"]
        with self.assertRaises(ValueError):
            dns.validate(candidate)

    def test_validate_rejects_unknown_mode_and_empty_servers(self):
        candidate = dns.normalize(None)
        candidate["mode"] = "other"
        with self.assertRaises(ValueError):
            dns.validate(candidate)
        candidate = dns.normalize(None)
        candidate["remote"] = []
        with self.assertRaises(ValueError):
            dns.validate(candidate)

    def test_validate_rejects_removed_fake_ip_options(self):
        candidate = dns.normalize(None)
        candidate["enhanced_mode"] = "fake-ip"
        with self.assertRaises(ValueError):
            dns.validate(candidate)

    def test_remote_gets_the_main_group_and_direct_can_use_system(self):
        text = dns.render_block(
            {
                "mode": "managed",
                "remote": ["https://dns.google/dns-query"],
                "direct": ["system"],
                "bootstrap": ["1.1.1.1"],
                "proxy_server": ["1.1.1.1"],
            },
            proxy_group="→ Main",
        )
        self.assertIn('"https://dns.google/dns-query#→ Main"', text)
        self.assertIn('direct-nameserver:\n    - "system"\n', text)
        self.assertNotIn("enhanced-mode", text)
        self.assertNotIn("fake-ip", text)

    def test_lan_bypass_keeps_local_policy(self):
        text = dns.render_block(
            dns.DEFAULT,
            lan_bypass=True,
        )
        self.assertIn('    "*": system\n', text)
        self.assertIn('    "+.ts.net": system\n', text)

    def test_system_disables_dns(self):
        self.assertEqual(dns.render_block(None, dns_enabled=False), "dns:\n  enable: false\n")

    def test_profile_summary_reads_lists_and_scalars(self):
        summary = dns.profile_summary(
            """dns:
  enable: true
  enhanced-mode: fake-ip
  ipv6: true
  default-nameserver:
    - 1.1.1.1
  nameserver:
    - https://dns.google/dns-query
    - 8.8.8.8
  direct-nameserver: system
"""
        )
        self.assertTrue(summary["ipv6"])
        self.assertEqual(summary["remote"], ["https://dns.google/dns-query", "8.8.8.8"])
        self.assertEqual(summary["direct"], ["system"])
        self.assertEqual(summary["bootstrap"], ["1.1.1.1"])
        self.assertNotIn("enhanced_mode", summary)

    def test_resolve_mode_uses_profile_only_for_auto(self):
        self.assertEqual(dns.resolve_mode("auto", True), ("profile", ""))
        self.assertEqual(dns.resolve_mode("auto", False), ("managed", ""))
        self.assertEqual(dns.resolve_mode("system", False), ("system", ""))
        # ``profile`` is a legacy alias for ``auto``; it is never stored.
        self.assertEqual(dns.normalize({"mode": "profile"})["mode"], "auto")
        self.assertEqual(dns.validate(dns.normalize({"mode": "profile"}))["mode"], "auto")

    def test_usable_block_requires_enable_and_nameserver(self):
        self.assertFalse(dns.usable_block("dns:\n  enable: false\n"))
        self.assertFalse(dns.usable_block("dns:\n  enable: true\n"))
        self.assertFalse(dns.usable_block("dns:\n  nameserver: []\n"))
        self.assertTrue(
            dns.usable_block(
                "dns:\n  enable: true\n  nameserver:\n    - https://dns.google/dns-query\n"
            )
        )

    def test_query_name_supports_idna_and_rejects_bad_names(self):
        self.assertEqual(dns.query_name("пример.рф"), "xn--e1afmkfd.xn--p1ai")
        with self.assertRaises(ValueError):
            dns.query_name("bad name")
        with self.assertRaises(ValueError):
            dns.query_name("")

    def test_query_type(self):
        self.assertEqual(dns.query_type("a"), "A")
        self.assertEqual(dns.query_type("AAAA"), "AAAA")
        with self.assertRaises(ValueError):
            dns.query_type("MX")


NATIVE = """\
mixed-port: 7890
dns:
  enable: true
  listen: 0.0.0.0:1053
  enhanced-mode: fake-ip
  nameserver:
    - https://dns.google/dns-query
proxies:
  - name: "A"
    type: vless
    server: a.example
    port: 443
    uuid: 11111111-1111-1111-1111-111111111111
proxy-groups:
  - name: "→ Main"
    type: select
    proxies:
      - "A"
rules:
  - MATCH,→ Main
"""


class DnsConfigTests(unittest.TestCase):
    def test_auto_keeps_provider_dns_and_strips_listen(self):
        text = config.compose_native(
            NATIVE,
            "secret",
            "/tmp/ctrl.sock",
            settings={"dns": {"mode": "auto"}},
        )
        self.assertIn("nameserver:\n    - https://dns.google/dns-query\n", text)
        self.assertNotIn("listen:", text)
        self.assertIn("  enable: true\n", text)

    def test_managed_overrides_provider_dns(self):
        text = config.compose_native(
            NATIVE,
            "secret",
            "/tmp/ctrl.sock",
            settings={"dns": {"mode": "managed"}},
        )
        self.assertIn('nameserver:\n    - "https://1.1.1.1/dns-query#→ Main"\n', text)
        self.assertNotIn("https://dns.google/dns-query", text)

    def test_profile_mode_without_dns_falls_back(self):
        text = config.compose_native(
            NATIVE.replace(
                "dns:\n  enable: true\n  listen: 0.0.0.0:1053\n  enhanced-mode: fake-ip\n  nameserver:\n    - https://dns.google/dns-query\n",
                "",
            ),
            "secret",
            "/tmp/ctrl.sock",
            settings={"dns": {"mode": "profile"}},
        )
        self.assertIn('"https://1.1.1.1/dns-query#→ Main"', text)

    def test_disabled_profile_dns_falls_back_to_omahomo(self):
        text = config.compose_native(
            NATIVE.replace("  enable: true\n", "  enable: false\n", 1),
            "secret",
            "/tmp/ctrl.sock",
            settings={"dns": {"mode": "auto"}},
        )
        self.assertIn('"https://1.1.1.1/dns-query#→ Main"', text)
        self.assertNotIn("https://dns.google/dns-query", text)

    def test_system_removes_provider_dns_and_hijack(self):
        text = config.compose_native(
            NATIVE,
            "secret",
            "/tmp/ctrl.sock",
            settings={"dns": {"mode": "system"}},
        )
        self.assertIn("dns:\n  enable: false\n", text)
        self.assertNotIn("dns-hijack", text)
        self.assertNotIn("https://dns.google/dns-query", text)

    def test_managed_system_uses_no_dns_listener(self):
        text = config.build_from_proxies(
            'proxies:\n  - name: "A"\n    type: vless\n    server: a.example\n    port: 443\n    uuid: 11111111-1111-1111-1111-111111111111\n',
            "s",
            "/tmp/sock",
            settings={"dns": {"mode": "system"}},
        )
        self.assertIn("dns:\n  enable: false\n", text)
        self.assertNotIn("dns-hijack", text)
        self.assertNotIn("nameserver:", text)


class DnsStateTests(IsolatedCase):
    def test_schema_8_migrates_the_legacy_toggle(self):
        for legacy, expected in ((True, "auto"), (False, "managed"), (None, "managed")):
            data = modern_state()
            data["version"] = 7
            data["settings"].pop("dns", None)
            if legacy is not None:
                data["settings"]["use_provider_dns"] = legacy
            self.write_state(data)
            st = state.load()
            self.assertEqual(st["version"], 8)
            self.assertEqual(st["settings"]["dns"]["mode"], expected)
            self.assertNotIn("use_provider_dns", st["settings"])

    def test_schema_7_upgrade_keeps_a_backup(self):
        data = modern_state()
        data["version"] = 7
        self.write_state(data)
        commands.dns_show()
        self.assertIn("state.json.v7.bak", self.backups())

    def test_invalid_dns_is_normalized(self):
        data = modern_state()
        data["settings"]["dns"] = "bad"
        self.write_state(data)
        st = state.load()
        self.assertEqual(st["settings"]["dns"]["mode"], "managed")
        self.assertEqual(st["settings"]["dns"]["remote"], dns.DEFAULT["remote"])

    def test_profile_mode_migrates_to_auto(self):
        data = modern_state()
        data["settings"]["dns"] = {"mode": "profile"}
        self.write_state(data)
        st = state.load()
        self.assertEqual(st["settings"]["dns"]["mode"], "auto")


class DnsCommandTests(IsolatedCase):
    def test_set_saves_when_disconnected(self):
        self.write_state(modern_state())
        env = self.patch_environment(FakeEnvironment(controller=False))
        result = commands.dns_set({"mode": "system", "remote": ["https://dns.google/dns-query"]})
        self.assertTrue(result["ok"])
        self.assertEqual(result["dns"]["mode"], "system")
        self.assertEqual(result["dns"]["effective"], "system")
        self.assertFalse(any(name == "reload" for name in env.names()))

    def test_set_rejects_invalid_values_without_changing_state(self):
        data = modern_state()
        self.write_state(data)
        self.patch_environment(FakeEnvironment(controller=False))
        before = state.load()["settings"]["dns"]
        with self.assertRaises(commands.CommandFailure):
            commands.dns_set({"bootstrap": ["dns.google"]})
        self.assertEqual(state.load()["settings"]["dns"], before)

    def test_test_reports_answers(self):
        self.write_state(modern_state())
        env = self.patch_environment(FakeEnvironment())
        env.api.dns_query.return_value = {
            "Status": 0,
            "Answer": [{"name": "example.com.", "type": 1, "TTL": 60, "data": "93.184.216.34"}],
        }
        result = commands.dns_test("example.com")
        self.assertTrue(result["ok"])
        self.assertEqual(result["dns_test"]["answers"][0]["data"], "93.184.216.34")
        self.assertEqual(result["dns_test"]["type"], "A")
        env.api.dns_query.assert_called_once_with("example.com", "A")

    def test_flush_calls_both_caches(self):
        self.write_state(modern_state())
        env = self.patch_environment(FakeEnvironment())
        result = commands.dns_flush()
        self.assertTrue(result["flushed"])
        env.api.flush_dns.assert_called_once_with()

    def test_legacy_setting_alias_maps_to_a_mode(self):
        self.write_state(modern_state())
        self.patch_environment(FakeEnvironment(controller=False))
        result = commands.settings_set("use_provider_dns", "0")
        self.assertTrue(result["ok"])
        self.assertEqual(state.load()["settings"]["dns"]["mode"], "managed")
        self.assertNotIn("use_provider_dns", state.load()["settings"])

    def test_show_explains_profile_dns_availability(self):
        self.write_state(modern_state())
        self.patch_environment(FakeEnvironment(controller=False))
        shown = commands.dns_show()
        self.assertTrue(shown["ok"])
        self.assertFalse(shown["dns"]["profile_has_dns"])
        self.assertEqual(shown["dns"]["effective"], "managed")


class DnsApplyTests(IsolatedCase):
    def _native_profile(self):
        data = modern_state(
            extra_settings={"dns": {"mode": "auto"}},
            profiles_list=[
                {
                    "id": "sub-test",
                    "kind": "subscription",
                    "name": "Test",
                    "url": "https://example.test/sub",
                    "format": "clash",
                    "config_mode": "native",
                    "node_count": 1,
                }
            ],
            active="sub-test",
        )
        self.write_state(data)
        util.atomic_write(paths.profile_file("sub-test"), NATIVE, 0o600)
        return data

    def test_native_profile_dns_is_reported_and_used_by_auto(self):
        self._native_profile()
        self.patch_environment(FakeEnvironment(controller=False))
        shown = commands.dns_show()
        self.assertTrue(shown["dns"]["profile_has_dns"])
        self.assertEqual(shown["dns"]["effective"], "profile")
        self.assertEqual(shown["dns"]["profile"]["remote"], ["https://dns.google/dns-query"])

    def test_disabled_native_profile_dns_is_reported_but_not_used(self):
        self._native_profile()
        util.atomic_write(
            paths.profile_file("sub-test"),
            NATIVE.replace("  enable: true\n", "  enable: false\n", 1),
            0o600,
        )
        self.patch_environment(FakeEnvironment(controller=False))
        shown = commands.dns_show()
        self.assertFalse(shown["dns"]["profile_has_dns"])
        self.assertTrue(shown["dns"]["profile_dns_present"])
        self.assertEqual(shown["dns"]["effective"], "managed")
        self.assertEqual(shown["dns"]["warning"], "profile-dns-unusable")

    def test_connected_apply_reloads_and_persists(self):
        self._native_profile()
        env = self.patch_environment(FakeEnvironment())
        result = commands.dns_set({"mode": "system"})
        self.assertTrue(result["ok"])
        self.assertEqual(result["dns"]["effective"], "system")
        self.assertIn(("reload", None), env.calls)
        self.assertIn("dns:\n  enable: false\n", self.read_config())

    def test_reload_failure_rolls_state_and_config_back(self):
        self._native_profile()
        env = self.patch_environment(FakeEnvironment())
        self.write_config("# old config\n")
        before_state = state.load()["settings"]["dns"]
        before_config = self.read_config()
        env.manager.reload_config.side_effect = RuntimeError("reload failed")
        with self.assertRaises(RuntimeError):
            commands.dns_set({"mode": "system"})
        self.assertEqual(state.load()["settings"]["dns"], before_state)
        self.assertEqual(self.read_config(), before_config)


class DnsApiTests(unittest.TestCase):
    def test_dns_query_and_flush_use_the_controller(self):
        from omahomo.api import Api

        client = Api("/tmp/s", "secret")
        with mock.patch.object(client, "_request", return_value={"Status": 0}) as request:
            self.assertEqual(client.dns_query("example.com", "A"), {"Status": 0})
            request.assert_called_once_with("GET", "/dns/query?name=example.com&type=A")
        with mock.patch.object(client, "_request") as request:
            self.assertTrue(client.flush_dns())
            self.assertEqual(
                request.call_args_list,
                [
                    mock.call("POST", "/cache/dns/flush"),
                    mock.call("POST", "/cache/fakeip/flush"),
                ],
            )


if __name__ == "__main__":
    unittest.main()


class IndentedProviderBlockTests(unittest.TestCase):
    FOUR = (
        "dns:\n"
        "    enable: true\n"
        "    nameserver:\n"
        "        - https://dns.example/dns-query\n"
        "    direct-nameserver:\n"
        "        - system\n"
    )

    def test_four_space_block_is_usable(self):
        self.assertTrue(dns.usable_block(self.FOUR))
        summary = dns.profile_summary(self.FOUR)
        self.assertEqual(summary["remote"], ["https://dns.example/dns-query"])
        self.assertEqual(summary["direct"], ["system"])

    def test_four_space_block_keeps_its_servers_when_forced_enabled(self):
        result = config._force_dns_enabled(self.FOUR)
        self.assertIn("    enable: true", result)
        self.assertIn("https://dns.example/dns-query", result)


class NativeTunLanTests(unittest.TestCase):
    def test_native_tun_resolves_lan_names_but_keeps_vpn_dns(self):
        text = config.compose_native(
            "proxies:\n  - name: \"A\"\n    type: vless\n    server: a.example\n    port: 443\n    uuid: 11111111-1111-1111-1111-111111111111\n",
            "secret",
            "/tmp/ctrl.sock",
            settings={"capture": {"socks": True, "system": False, "tun": True}},
        )
        self.assertIn('"+.lan": system', text)
        self.assertNotIn('"*": system', text)
        self.assertIn("dns-query#PROXY", text)

    def test_native_socks_only_keeps_no_lan_policy(self):
        text = config.compose_native(
            "proxies:\n  - name: \"A\"\n    type: vless\n    server: a.example\n    port: 443\n    uuid: 11111111-1111-1111-1111-111111111111\n",
            "secret",
            "/tmp/ctrl.sock",
            settings={"capture": {"socks": True, "system": False, "tun": False}},
        )
        self.assertNotIn("nameserver-policy:", text)


class IndentlessSequenceTests(unittest.TestCase):
    def test_nameserver_list_may_align_with_its_key(self):
        block = "dns:\n  enable: true\n  nameserver:\n  - 1.1.1.1\n"
        self.assertTrue(dns.usable_block(block))
        self.assertEqual(dns.profile_summary(block)["remote"], ["1.1.1.1"])
