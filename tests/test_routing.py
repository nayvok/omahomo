import json
import unittest
from unittest import mock

from support import FakeEnvironment, IsolatedCase, modern_state

from omahomo import commands, config, routing, state, subscription

SOURCE = """\
proxies:
  - name: "One"
    type: vless
    server: one.example
    port: 443
    uuid: 11111111-1111-1111-1111-111111111111
"""

NATIVE = """\
proxy-groups:
  - name: Streaming
    type: select
    proxies: [PROXY, DIRECT]
rule-providers:
  ads:
    type: http
    behavior: domain
    format: mrs
    url: https://example.test/ads.mrs
    path: ./ruleset/ads.mrs
    interval: 86400
  games:
    type: http
    behavior: classical
    format: yaml
    url: https://example.test/games.yaml
    interval: 7200
rules:
  - RULE-SET,ads,REJECT
  - DOMAIN-SUFFIX,netflix.com,Streaming
  - MATCH,PROXY
"""


class RoutingParseTests(unittest.TestCase):
    def test_builtins_are_global_and_lan_only(self):
        self.assertEqual(routing.builtin_ids(), ["builtin:global", "builtin:lan"])
        self.assertEqual(routing.builtin_plan("builtin:global")["rules"], ["MATCH,PROXY"])
        lan = routing.builtin_plan("builtin:lan")
        self.assertTrue(lan["lan_bypass"])
        for rule in (
            "DOMAIN-SUFFIX,lan,DIRECT",
            "DOMAIN-SUFFIX,home.arpa,DIRECT",
            "DOMAIN-REGEX,^[^.]+$,DIRECT",
            "DOMAIN-SUFFIX,ts.net,DIRECT",
            "IP-CIDR,100.64.0.0/10,DIRECT,no-resolve",
            "IP-CIDR6,ff00::/8,DIRECT,no-resolve",
        ):
            self.assertIn(rule, lan["rules"])
        self.assertEqual(lan["rules"][-1], "MATCH,PROXY")
        self.assertEqual(lan["providers"], "")
        parsed = routing.parse_yaml(routing.builtin_yaml("builtin:lan"))
        self.assertEqual(parsed["rules"], lan["rules"])

    def test_parse_plain_rules_and_yaml_list(self):
        self.assertEqual(
            routing.parse_yaml("DOMAIN-SUFFIX,example.com,DIRECT")["rules"],
            ["DOMAIN-SUFFIX,example.com,DIRECT", "MATCH,PROXY"],
        )
        parsed = routing.parse_yaml("- DOMAIN-SUFFIX,example.com,DIRECT\n- MATCH,DIRECT\n")
        self.assertEqual(parsed["rules"], ["DOMAIN-SUFFIX,example.com,DIRECT", "MATCH,DIRECT"])

    def test_parse_native_map(self):
        parsed = routing.parse_yaml(NATIVE, "Route")
        self.assertEqual(parsed["name"], "Route")
        self.assertEqual(len(parsed["rules"]), 3)
        self.assertEqual(parsed["group_meta"][0]["name"], "Streaming")
        self.assertEqual(len(parsed["provider_meta"]), 2)
        self.assertEqual(parsed["provider_meta"][1]["path"], "./ruleset/games.yaml")
        self.assertIn("rule-providers:", parsed["providers"])
        self.assertIn("interval: 7200", parsed["providers"])

    def test_match_is_appended_only_when_missing(self):
        parsed = routing.parse_yaml("DOMAIN-SUFFIX,a.test,DIRECT\n")
        self.assertEqual(parsed["rules"][-1], "MATCH,PROXY")
        parsed = routing.parse_yaml("DOMAIN-SUFFIX,a.test,DIRECT\nMATCH,DIRECT\n")
        self.assertEqual(parsed["rules"][-1], "MATCH,DIRECT")
        self.assertEqual(parsed["rules"].count("MATCH,DIRECT"), 1)

    def test_indentless_proxy_list_is_accepted(self):
        parsed = routing.parse_yaml(
            """\
proxy-groups:
  - name: Custom
    type: select
    proxies:
    - PROXY
    - DIRECT
rules:
  - MATCH,Custom
"""
        )
        self.assertEqual(parsed["group_meta"][0]["proxies"], ["PROXY", "DIRECT"])

    def test_proxy_and_auto_groups_are_app_owned(self):
        parsed = routing.parse_yaml(
            """\
proxy-groups:
  - name: PROXY
    type: select
    proxies: [DIRECT]
  - name: AUTO
    type: url-test
    proxies: [DIRECT]
  - name: Custom
    type: select
    proxies: [PROXY, AUTO]
rules:
  - MATCH,Custom
"""
        )
        self.assertEqual([group["name"] for group in parsed["group_meta"]], ["Custom"])
        self.assertNotIn("  - name: PROXY", parsed["groups"][0])

    def test_rule_targets_and_providers_are_checked(self):
        with self.assertRaisesRegex(routing.RoutingError, "unknown target"):
            routing.parse_yaml("DOMAIN-SUFFIX,a.test,Missing\n")
        with self.assertRaisesRegex(routing.RoutingError, "missing rule provider"):
            routing.parse_yaml("RULE-SET,missing,DIRECT\n")
        with self.assertRaisesRegex(routing.RoutingError, "unknown target"):
            routing.parse_yaml(
                """\
proxy-groups:
  - name: G
    type: select
    proxies: [Missing]
rules:
  - MATCH,G
"""
            )
        with self.assertRaisesRegex(routing.RoutingError, "uses a proxy provider"):
            routing.parse_yaml(
                """\
proxy-groups:
  - name: G
    type: select
    use: [provider]
    proxies: [PROXY]
rules:
  - MATCH,G
"""
            )

    def test_duplicate_groups_are_rejected(self):
        with self.assertRaisesRegex(routing.RoutingError, "duplicated"):
            routing.parse_yaml(
                """\
proxy-groups:
  - name: G
    type: select
    proxies: [PROXY]
  - name: G
    type: select
    proxies: [DIRECT]
rules:
  - MATCH,G
"""
            )

    def test_yaml_features_and_json_are_rejected(self):
        for text in ("{", "incy://routing/add/abc", "rules:\n  - &a MATCH,PROXY\n", "rules:\n  - MATCH,PROXY\n\t- x\n"):
            with self.assertRaises(routing.RoutingError):
                routing.parse_yaml(text)
        with self.assertRaisesRegex(routing.RoutingError, "no rules"):
            routing.parse_yaml("proxies: []\n")
        with self.assertRaisesRegex(routing.RoutingError, "too large"):
            routing.parse_yaml("x" * (routing.MAX_YAML_BYTES + 1))

    def test_rule_provider_urls_must_be_public_https(self):
        template = """\
rule-providers:
  ads:
    type: http
    behavior: domain
    format: mrs
    url: %s
    path: ./ruleset/ads.mrs
rules:
  - RULE-SET,ads,REJECT
"""
        for url in ("http://example.test/a.mrs", "https://127.0.0.1/a.mrs", "https://localhost/a.mrs"):
            with self.assertRaisesRegex(routing.RoutingError, "routing rule provider url"):
                routing.parse_yaml(template % url)

    def test_provider_paths_are_kept_inside_ruleset(self):
        parsed = routing.parse_yaml(
            """\
rule-providers:
  ads:
    type: http
    behavior: domain
    format: yaml
    url: https://example.test/ads.yaml
    path: ../../.ssh/authorized_keys
rules:
  - RULE-SET,ads,REJECT
"""
        )
        self.assertEqual(parsed["provider_meta"][0]["path"], "./ruleset/ads.yaml")

    def test_rule_provider_type_file_is_rejected(self):
        with self.assertRaisesRegex(routing.RoutingError, "type: http"):
            routing.parse_yaml(
                """\
rule-providers:
  ads:
    type: file
    behavior: domain
    format: yaml
    url: https://example.test/ads.yaml
rules:
  - RULE-SET,ads,REJECT
"""
            )

    def test_ignored_top_level_keys_are_reported(self):
        parsed = routing.parse_yaml(
            """\
proxies: []
dns:
  enable: true
rules:
  - MATCH,PROXY
"""
        )
        self.assertEqual(parsed["ignored"], ["dns", "proxies"])


class RoutingStateTests(IsolatedCase):
    def test_import_manual_and_update(self):
        st = state.load()
        record, changed = routing.import_value(st, NATIVE, "Route")
        self.assertTrue(changed)
        self.assertEqual(record["source"], "manual")
        self.assertTrue(record["yaml"].startswith("proxy-groups:"))
        parsed = routing.parse_yaml(record["yaml"])
        self.assertEqual(len(parsed["provider_meta"]), 2)
        same, changed = routing.import_value(st, NATIVE, "Route")
        self.assertFalse(changed)
        self.assertEqual(same["id"], record["id"])
        updated, changed = routing.update(
            st, record["id"], "rules:\n  - MATCH,DIRECT\n", "Renamed"
        )
        self.assertTrue(changed)
        self.assertEqual(updated["name"], "Renamed")
        self.assertEqual(routing.parse_yaml(updated["yaml"])["rules"], ["MATCH,DIRECT"])
        builtin, _ = routing.update(
            st, routing.BUILTIN_LAN, "rules:\n  - MATCH,DIRECT\n", "Home"
        )
        self.assertEqual(builtin["id"], routing.BUILTIN_LAN)
        self.assertFalse(routing.needs_normalize(st))
        self.assertEqual(routing.builtin_name(st, routing.BUILTIN_LAN), "Home")
        self.assertTrue(routing.reset_builtin(st, routing.BUILTIN_LAN))
        self.assertEqual(routing.builtin_name(st, routing.BUILTIN_LAN), "")

    def test_github_page_url_is_normalized_to_raw(self):
        self.assertEqual(
            routing.normalize_source(
                "https://github.com/hydraponique/roscomvpn-routing/blob/main/MIHOMO/default.yaml"
            ),
            "https://raw.githubusercontent.com/hydraponique/roscomvpn-routing/main/MIHOMO/default.yaml",
        )
        self.assertEqual(
            routing.normalize_source(
                "https://raw.githubusercontent.com/hydraponique/roscomvpn-routing/refs/heads/main/MIHOMO/default.yaml"
            ),
            "https://raw.githubusercontent.com/hydraponique/roscomvpn-routing/main/MIHOMO/default.yaml",
        )
        self.assertEqual(
            routing.normalize_source(
                "https://github.com/hydraponique/roscomvpn-routing/blob/main/MIHOMO/default.yaml"
            ),
            routing.normalize_source(
                "https://raw.githubusercontent.com/hydraponique/roscomvpn-routing/refs/heads/main/MIHOMO/default.yaml"
            ),
        )

    def test_github_import_uses_raw_url_and_repository_name(self):
        st = state.load()
        headers = {}
        with mock.patch.object(
            subscription,
            "fetch",
            return_value=(NATIVE, headers, "https://raw.githubusercontent.com/o/r/main/default.yaml"),
        ) as fetch:
            record, changed = routing.import_value(
                st,
                "https://github.com/o/r/blob/main/MIHOMO/default.yaml",
            )
        self.assertTrue(changed)
        self.assertEqual(record["name"], "r/default")
        self.assertEqual(record["url"], "https://raw.githubusercontent.com/o/r/main/MIHOMO/default.yaml")
        fetch.assert_called_once()
        self.assertEqual(
            fetch.call_args.args[0],
            "https://raw.githubusercontent.com/o/r/main/MIHOMO/default.yaml",
        )

    def test_url_profile_can_be_renamed_without_changing_source(self):
        st = state.load()
        with mock.patch.object(
            subscription, "fetch", return_value=(NATIVE, {}, "https://example.test/r.yaml")
        ):
            record, _ = routing.import_value(st, "https://example.test/r.yaml", "Remote")
        before = (record["url"], record["yaml"])
        renamed, changed = routing.rename(st, record["id"], "  RoscomVPN   default  ")
        self.assertTrue(changed)
        self.assertEqual(renamed["name"], "RoscomVPN default")
        self.assertEqual((renamed["url"], renamed["yaml"]), before)
        same, changed = routing.rename(st, record["id"], "RoscomVPN default")
        self.assertFalse(changed)
        self.assertEqual(same["id"], record["id"])
        with self.assertRaisesRegex(routing.RoutingError, "empty"):
            routing.rename(st, record["id"], "  ")
        with self.assertRaisesRegex(routing.RoutingError, "built-in"):
            routing.rename(st, routing.BUILTIN_LAN, "Home")
        with mock.patch.object(
            subscription, "fetch", return_value=(NATIVE, {}, "https://example.test/r.yaml")
        ):
            again, _ = routing.import_value(st, "https://example.test/r.yaml")
        self.assertEqual(again["name"], "RoscomVPN default")

    def test_blob_and_refs_raw_url_are_the_same_source(self):
        st = state.load()
        raw = "https://raw.githubusercontent.com/o/r/refs/heads/main/default.yaml"
        blob = "https://github.com/o/r/blob/main/default.yaml"
        with mock.patch.object(
            subscription, "fetch", return_value=(NATIVE, {}, raw)
        ) as fetch:
            first, _ = routing.import_value(st, raw, "Remote")
            second, _ = routing.import_value(st, blob)
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(second["name"], "Remote")
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(len(st["routing_profiles"]), 1)

    def test_url_import_and_refresh(self):
        st = state.load()
        headers = {"etag": "\"1\"", "last-modified": "date"}
        with mock.patch.object(
            subscription, "fetch", return_value=(NATIVE, headers, "https://example.test/r.yaml")
        ) as fetch:
            record, changed = routing.import_value(st, "https://example.test/r.yaml", "Remote")
        self.assertTrue(changed)
        self.assertEqual(record["source"], "url")
        self.assertEqual(record["etag"], "\"1\"")
        fetch.assert_called_once()
        with mock.patch.object(
            subscription, "fetch", return_value=(None, {}, "https://example.test/r.yaml")
        ):
            same, changed = routing.refresh(st, record["id"])
        self.assertFalse(changed)
        self.assertEqual(same["id"], record["id"])

    def test_url_source_must_be_https(self):
        st = state.load()
        with self.assertRaisesRegex(routing.RoutingError, "must be https"):
            routing.import_value(st, "http://example.test/r.yaml")

    def test_managed_url_profile_is_not_editable(self):
        st = state.load()
        with mock.patch.object(
            subscription, "fetch", return_value=(NATIVE, {}, "https://example.test/r.yaml")
        ):
            record, _ = routing.import_value(st, "https://example.test/r.yaml", "Remote")
        with self.assertRaisesRegex(routing.RoutingError, "managed"):
            routing.update(st, record["id"], NATIVE)

    def test_remove_selected_profile_falls_back_to_global(self):
        st = state.load()
        record, _ = routing.import_value(st, NATIVE, "Route")
        st["settings"]["routing"] = record["id"]
        self.assertTrue(routing.remove(st, record["id"]))
        self.assertEqual(routing.selected(st), routing.BUILTIN_GLOBAL)
        self.assertEqual(st["settings"]["routing"], routing.BUILTIN_GLOBAL)

    def test_state_migration_drops_happ_profiles_and_remaps_direct(self):
        data = modern_state()
        data["version"] = 4
        data["settings"]["routing"] = "builtin:direct"
        data["settings"]["routing_switch"] = "ask"
        data["settings"]["routing_suggestion"] = {"id": "route-old"}
        data["routing_profiles"] = [
            {"id": "route-old", "name": "Old", "data": {"Name": "Old"}, "source": "manual"}
        ]
        self.write_state(data)
        self.patch_environment(FakeEnvironment())
        result = commands.status()
        self.assertEqual(result["routing"]["selected"], "builtin:lan")
        self.assertEqual(result["routing"]["profiles"], [])
        saved = self.read_state()
        self.assertEqual(saved["version"], 6)
        self.assertNotIn("routing_switch", saved["settings"])
        self.assertNotIn("routing_suggestion", saved["settings"])

    def test_routing_rename_command_keeps_source(self):
        data = modern_state()
        self.write_state(data)
        self.patch_environment(FakeEnvironment())
        stored = commands.routing_import(NATIVE, "Native")
        profile_id = stored["routing_added"]
        result = commands.routing_rename(profile_id, "RoscomVPN default")
        self.assertEqual(result["summary"]["routing_renamed"], profile_id)
        shown = commands.routing_show(profile_id)
        self.assertEqual(shown["profile"]["name"], "RoscomVPN default")
        self.assertTrue(shown["yaml"].startswith("proxy-groups:"))
        with self.assertRaisesRegex(commands.CommandFailure, "built-in"):
            commands.routing_rename("builtin:lan", "Home")

    def test_routing_show_reports_native_metadata(self):
        data = modern_state()
        self.write_state(data)
        self.patch_environment(FakeEnvironment())
        stored = commands.routing_import(NATIVE, "Native")
        profile_id = stored["routing_added"]
        shown = commands.routing_show(profile_id)
        self.assertEqual(shown["counts"]["groups"], 1)
        self.assertEqual(shown["counts"]["providers"], 2)
        self.assertEqual(shown["groups"][0]["name"], "Streaming")
        self.assertEqual(shown["providers"][0]["name"], "ads")
        self.assertTrue(shown["editable"])
        self.assertTrue(shown["yaml"].startswith("proxy-groups:"))

    def test_provider_refresh_uses_controller(self):
        data = modern_state()
        self.write_state(data)
        env = self.patch_environment(FakeEnvironment())
        stored = commands.routing_import(NATIVE, "Native")
        profile_id = stored["routing_added"]
        result = commands.routing_providers_refresh(profile_id)
        self.assertEqual(result["summary"]["providers_updated"], ["ads", "games"])
        self.assertEqual(env.api.update_rule_provider.call_count, 2)
        commands.routing_edit("builtin:lan", NATIVE, "Native LAN")
        result = commands.routing_providers_refresh("builtin:lan")
        self.assertEqual(result["summary"]["providers_updated"], ["ads", "games"])
        self.assertEqual(env.api.update_rule_provider.call_count, 4)

    def test_builtin_show_and_remove(self):
        self.write_state(modern_state())
        self.patch_environment(FakeEnvironment())
        shown = commands.routing_show("builtin:lan")
        self.assertTrue(shown["builtin"])
        self.assertTrue(shown["editable"])
        self.assertFalse(shown["customized"])
        self.assertIn("DOMAIN-REGEX,^[^.]+$,DIRECT", shown["rules"])
        self.assertTrue(shown["yaml"].startswith("# Local names and addresses stay direct."))
        self.assertEqual(shown["rules"][-1], "MATCH,PROXY")
        with self.assertRaisesRegex(commands.CommandFailure, "built-in"):
            commands.routing_remove("builtin:lan")

    def test_builtin_can_be_renamed_edited_and_reset(self):
        self.write_state(modern_state())
        self.patch_environment(FakeEnvironment())
        custom = (
            "rules:\n"
            "  - DOMAIN-SUFFIX,example.test,DIRECT\n"
            "  - IP-CIDR,192.168.50.0/24,DIRECT,no-resolve\n"
            "  - MATCH,PROXY\n"
        )
        edited = commands.routing_edit("builtin:lan", custom, "My LAN")
        self.assertEqual(edited["summary"]["routing_updated"], "builtin:lan")
        shown = commands.routing_show("builtin:lan")
        self.assertTrue(shown["editable"])
        self.assertTrue(shown["customized"])
        self.assertEqual(shown["profile"]["name"], "My LAN")
        self.assertEqual(shown["rules"][0], "DOMAIN-SUFFIX,example.test,DIRECT")
        status = commands.status()["routing"]
        self.assertEqual(status["builtin_names"]["builtin:lan"], "My LAN")
        self.assertTrue(status["builtin_customized"]["builtin:lan"])
        self.assertTrue(routing.plan_for(state.load(), "builtin:lan")["lan_bypass"])
        commands.routing_reset("builtin:lan")
        restored = commands.routing_show("builtin:lan")
        self.assertFalse(restored["customized"])
        self.assertIn("DOMAIN-SUFFIX,lan,DIRECT", restored["rules"])


class RoutingConfigTests(unittest.TestCase):
    def test_native_plan_renders_groups_providers_and_rules(self):
        plan = routing.parse_yaml(NATIVE)
        text = config.build_from_proxies(SOURCE, "s", "/tmp/sock", routing_plan=plan)
        self.assertIn("  - name: Streaming", text)
        self.assertIn("rule-providers:", text)
        self.assertIn("  ads:", text)
        self.assertIn("    format: mrs", text)
        self.assertIn("    path: \"./ruleset/ads.mrs\"", text)
        self.assertIn("  - RULE-SET,ads,REJECT", text)
        self.assertIn("  - DOMAIN-SUFFIX,netflix.com,Streaming", text)
        self.assertIn("  - MATCH,PROXY", text)

    def test_builtin_tun_excludes_match_mode(self):
        global_tun = config._tun_block({"tun_stack": "gvisor"}, lan_bypass=False)
        lan_tun = config._tun_block({"tun_stack": "gvisor"}, lan_bypass=True)
        self.assertNotIn("    - 10.0.0.0/8\n", global_tun)
        self.assertIn("    - 10.0.0.0/8\n", lan_tun)
        self.assertIn("    - 192.168.0.0/16\n", lan_tun)

    def test_private_rule_set_is_gone_from_dns(self):
        text = config.build_from_proxies(
            SOURCE, "s", "/tmp/sock", routing_plan=routing.builtin_plan()
        )
        self.assertNotIn("rule-set:private-domains", text)
        self.assertIn("+.lan", text)

    def test_lan_bypass_dns_resolves_local_names_directly(self):
        text = config.build_from_proxies(
            SOURCE, "s", "/tmp/sock", routing_plan=routing.builtin_plan("builtin:lan")
        )
        self.assertIn('    - "*"\n', text)
        self.assertIn('    - "+.home.arpa"\n', text)
        self.assertIn("  nameserver-policy:\n", text)
        self.assertIn('    "*": system\n', text)
        self.assertIn('    "+.lan": system\n', text)
        self.assertNotIn("nameserver-policy", config.build_from_proxies(
            SOURCE, "s", "/tmp/sock", routing_plan=routing.builtin_plan()
        ))

    def test_unsafe_provider_path_is_rewritten(self):
        plan = routing.parse_yaml(NATIVE)
        plan["providers"] = plan["providers"].replace(
            "./ruleset/ads.mrs", "../../.ssh/authorized_keys"
        )
        text = config.build_from_proxies(SOURCE, "s", "/tmp/sock", routing_plan=plan)
        self.assertIn('path: "./ruleset/ads.mrs"', text)
        self.assertNotIn("authorized_keys", text)

    def test_provider_refresh_is_registered_in_api(self):
        api = __import__("omahomo.api", fromlist=["Api"]).Api("/tmp/x", "s")
        self.assertTrue(callable(api.update_rule_provider))


if __name__ == "__main__":
    unittest.main()
