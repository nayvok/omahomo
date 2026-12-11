import base64
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from support import FakeEnvironment, IsolatedCase, SAMPLE_SUB, headers_for, modern_state

from omahomo import commands, config, paths, routing, state, subscription, util

PROFILE = {
    "Name": "TestRoute",
    "GlobalProxy": "true",
    "LastUpdated": "1700000000",
    "RouteOrder": "block-proxy-direct",
    "RemoteDNSDomain": "https://8.8.8.8/dns-query",
    "RemoteDNSIP": "8.8.8.8",
    "DomesticDNSDomain": "https://77.88.8.8/dns-query",
    "DomesticDNSIP": "77.88.8.8",
    "DnsHosts": {"lkfl2.nalog.ru": "213.24.64.175"},
    "DirectSites": ["geosite:ru", "domain:example.ru"],
    "DirectIp": ["geoip:ru", "10.0.0.0/8"],
    "ProxySites": ["geosite:youtube", "full:only.example"],
    "ProxyIp": ["1.1.1.1"],
    "BlockSites": ["geosite:category-ads-all"],
    "BlockIp": ["203.0.113.0/24"],
}


def encoded(profile=None):
    return base64.b64encode(json.dumps(profile or PROFILE).encode("utf-8")).decode("ascii")


class RoutingParseTests(unittest.TestCase):
    def test_normalize_profile(self):
        profile = routing.normalize_profile(PROFILE)
        self.assertEqual(profile["Name"], "TestRoute")
        self.assertTrue(profile["GlobalProxy"])
        self.assertEqual(profile["LastUpdated"], 1700000000)
        self.assertEqual(profile["RouteOrder"], "block-proxy-direct")
        self.assertEqual(profile["DnsHosts"], {"lkfl2.nalog.ru": "213.24.64.175"})
        minimal = routing.normalize_profile({"Name": "Minimal"})
        self.assertEqual(minimal["Name"], "Minimal")
        self.assertTrue(minimal["GlobalProxy"])
        with self.assertRaises(routing.RoutingError):
            routing.normalize_profile("nope")

    def test_plain_http_dns_is_dropped(self):
        profile = routing.normalize_profile(
            {"Name": "DNS", "RemoteDNSDomain": "http://1.1.1.1/dns-query",
             "DomesticDNSDomain": "https://77.88.8.8/dns-query"}
        )
        self.assertEqual(profile["RemoteDNSDomain"], "")
        self.assertEqual(profile["DomesticDNSDomain"], "https://77.88.8.8/dns-query")

    def test_decode_value(self):
        self.assertEqual(routing.decode_value(encoded())["data"]["Name"], "TestRoute")
        link = routing.decode_value("incy://routing/onadd/" + encoded())
        self.assertFalse(link["auto"])
        self.assertEqual(link["data"]["Name"], "TestRoute")
        happ = routing.decode_value("happ://routing/add/" + encoded())
        self.assertEqual(happ["data"]["Name"], "TestRoute")
        auto = routing.decode_value("://autorouting/onadd/https://example.test/route.json")
        self.assertEqual(auto["url"], "https://example.test/route.json")
        self.assertTrue(auto["auto"])
        self.assertIsNone(routing.decode_value("off"))
        with self.assertRaises(routing.RoutingError):
            routing.decode_value("not base64")

    def test_routing_enable_header_can_turn_off_routing(self):
        link = "happ://routing/onadd/" + encoded()
        self.assertEqual(routing.extract({"routing": link, "routing-enable": "false"}, ""), [])
        self.assertEqual(routing.extract({"routing": link, "routing-enable": "0"}, ""), [])
        self.assertEqual(len(routing.extract({"routing": link, "routing-enable": "true"}, "")), 1)
        self.assertEqual(len(routing.extract({"routing": link}, "")), 1)

    def test_extract_headers_and_body(self):
        headers = {"routing": encoded(), "autorouting": "incy://autorouting/onadd/https://e.test/r.json"}
        candidates = routing.extract(headers, "")
        self.assertEqual([item["auto"] for item in candidates], [False, True])
        body = "\n".join(["proxies: []", "://routing/onadd/" + encoded()])
        candidates = routing.extract({}, body)
        self.assertEqual(len(candidates), 1)
        self.assertFalse(candidates[0]["auto"])
        self.assertEqual(routing.extract({"routing": "off"}, ""), [])

    def test_route_order_and_rules(self):
        plan = routing.plan_from_data(PROFILE)
        rules = plan["rules"]
        block = next(index for index, item in enumerate(rules) if item.startswith("RULE-SET,site-category-ads-all,REJECT"))
        proxy = next(index for index, item in enumerate(rules) if item.startswith("RULE-SET,site-youtube,PROXY"))
        direct = next(index for index, item in enumerate(rules) if item.startswith("RULE-SET,site-category-ru,DIRECT"))
        self.assertLess(block, proxy)
        self.assertLess(proxy, direct)
        self.assertIn("IP-CIDR,10.0.0.0/8,DIRECT,no-resolve", rules)
        self.assertIn("IP-CIDR,203.0.113.0/24,REJECT,no-resolve", rules)
        self.assertEqual(rules[-1], "MATCH,PROXY")

    def test_global_direct_profile(self):
        profile = dict(PROFILE, GlobalProxy="false", DirectSites=[], DirectIp=[], ProxySites=[], ProxyIp=[], BlockSites=["geosite:category-ads"])
        plan = routing.plan_from_data(profile)
        self.assertEqual(plan["rules"][-1], "MATCH,DIRECT")

    def test_roscom_base_uses_roscom_mrs(self):
        profile = dict(PROFILE, Geositeurl="https://cdn.jsdelivr.net/gh/hydraponique/roscomvpn-geosite/release/geosite.dat",
                       Geoipurl="https://cdn.jsdelivr.net/gh/hydraponique/roscomvpn-geoip/release/geoip.dat")
        plan = routing.plan_from_data(profile)
        urls = [item["url"] for item in plan["providers"]]
        self.assertTrue(any("roscomvpn-geosite" in item for item in urls))
        # geoip:ru is not in the RoscomVPN geoip catalogue; it falls back to MetaCubeX.
        self.assertFalse(any("roscomvpn-geoip" in item for item in urls))
        direct = dict(profile, DirectIp=["geoip:direct"])
        direct_urls = [item["url"] for item in routing.plan_from_data(direct)["providers"]]
        self.assertTrue(any("roscomvpn-geoip" in item for item in direct_urls))

    def test_default_profile_uses_metacube_mrs(self):
        plan = routing.plan_from_data(PROFILE)
        urls = [item["url"] for item in plan["providers"]]
        self.assertTrue(all("metacube" in url.lower() for url in urls))
        # Names published only by RoscomVPN still use its catalogue.
        special = routing.plan_from_data(dict(PROFILE, ProxySites=["geosite:twitch-ads"]))
        special_urls = [item["url"] for item in special["providers"]]
        self.assertTrue(any("roscomvpn" in url for url in special_urls))

    def test_routing_urls_cannot_target_local_addresses(self):
        for url in (
            "http://127.0.0.1:9090/routing.json",
            "http://localhost/routing.json",
            "http://[::1]/routing.json",
            "http://192.168.1.1/routing.json",
        ):
            with self.assertRaises(routing.RoutingError):
                routing.fetch_json(url)
        with mock.patch.object(subscription, "fetch") as fetch:
            with self.assertRaises(routing.RoutingError):
                routing.fetch_json("http://169.254.169.254/latest/meta-data")
        fetch.assert_not_called()

    def test_private_rule_sets_are_downloaded_directly(self):
        plan = routing.builtin_plan(routing.BUILTIN_GLOBAL)
        private = [item for item in plan["providers"] if item["key"].startswith("private-")]
        self.assertEqual(len(private), 2)
        self.assertTrue(all(item["proxy"] == "DIRECT" for item in private))
        text = config.build(
            "proxies:\n  - name: One\n    type: vless\n", "s", "/tmp/sock", routing_plan=plan
        )
        self.assertIn("    proxy: DIRECT\n", text)
        # A provider-supplied plan cannot smuggle an arbitrary proxy group.
        custom = dict(plan["providers"][0], proxy="EVIL")
        block = config._providers_block([custom])
        self.assertIn("    proxy: PROXY\n", block)
        self.assertNotIn("EVIL", block)

    def test_geo_summary_reports_sources_cache_and_warnings(self):
        profile = dict(
            PROFILE,
            ProxySites=["geosite:youtube", "geosite:bad/name"],
            Geositeurl="https://example.test/custom-geosite.dat",
        )
        plan = routing.plan_from_data(profile)
        geo = routing.geo_summary(plan, routing.normalize_profile(profile))
        self.assertEqual(geo["sources"], ["MetaCubeX"])
        self.assertGreater(geo["sets"], 2)
        self.assertGreaterEqual(geo["cached"], 0)
        codes = [item["code"] for item in geo["warnings"]]
        self.assertIn("invalid_categories", codes)
        self.assertIn("custom_url_ignored", codes)
        invalid = next(item for item in geo["warnings"] if item["code"] == "invalid_categories")
        self.assertIn("geosite:bad/name", invalid["items"])
        custom = next(item for item in geo["warnings"] if item["code"] == "custom_url_ignored")
        self.assertEqual(custom["kind"], "geosite")

    def test_geo_summary_reports_roscom_fallback(self):
        profile = dict(
            PROFILE,
            Geositeurl="https://cdn.jsdelivr.net/gh/hydraponique/roscomvpn-geosite/release/geosite.dat",
            Geoipurl="https://cdn.jsdelivr.net/gh/hydraponique/roscomvpn-geoip/release/geoip.dat",
        )
        plan = routing.plan_from_data(profile)
        geo = routing.geo_summary(plan, routing.normalize_profile(profile))
        self.assertIn("RoscomVPN", geo["sources"])
        self.assertIn("MetaCubeX", geo["sources"])
        fallback = next(item for item in geo["warnings"] if item["code"] == "roscom_fallback")
        self.assertIn("geosite:category-ads-all", fallback["items"])
        self.assertNotIn("geosite:youtube", fallback["items"])


class RoutingInstallTests(IsolatedCase):
    def test_install_updates_by_name_and_timestamp(self):
        st = state.load()
        first, changed = routing.import_value(st, json.dumps(PROFILE), source="manual")
        self.assertTrue(changed)
        before = first["updated_at"]
        same, changed = routing.import_value(st, json.dumps(PROFILE), source="manual")
        self.assertFalse(changed)
        self.assertEqual(same["id"], first["id"])
        self.assertEqual(same["updated_at"], before)
        newer = dict(PROFILE, LastUpdated="1700000100", ProxySites=["geosite:telegram"])
        updated, changed = routing.import_value(st, json.dumps(newer), source="manual")
        self.assertTrue(changed)
        self.assertEqual(updated["id"], first["id"])
        self.assertEqual(updated["data"]["ProxySites"], ["geosite:telegram"])
        older = dict(PROFILE, LastUpdated="1600000000", ProxySites=["geosite:youtube"])
        kept, changed = routing.import_value(st, json.dumps(older), source="manual")
        self.assertFalse(changed)
        self.assertEqual(kept["data"]["ProxySites"], ["geosite:telegram"])

    def test_remove_for_profile_resets_selection(self):
        st = state.load()
        profile, _ = routing.import_value(
            st, json.dumps(PROFILE), source="subscription", source_profile="sub-test", source_name="TestVPN"
        )
        st["settings"]["routing"] = profile["id"]
        removed = routing.remove_for_profile(st, "sub-test")
        self.assertEqual(len(removed), 1)
        self.assertEqual(routing.selected(st), routing.BUILTIN_DEFAULT)
        self.assertEqual(st["settings"]["routing"], routing.BUILTIN_DEFAULT)
        self.assertIsNone(routing.find(st, profile["id"]))

    def test_build_renders_imported_plan(self):
        plan = routing.plan_from_data(PROFILE)
        text = config.build("proxies:\n  - name: One\n    type: vless\n", "s", "/tmp/sock", routing_plan=plan)
        self.assertIn("rule-providers:", text)
        self.assertIn("site-category-ru", text)
        self.assertIn("RULE-SET,site-category-ru,DIRECT", text)
        self.assertIn("MATCH,PROXY", text)
        self.assertIn("lkfl2.nalog.ru", text)
        self.assertNotIn("RULE-SET,category-ads,REJECT-DROP", text)

    def test_same_profile_is_not_duplicated_across_sources(self):
        st = state.load()
        first, _ = routing.import_value(st, json.dumps(PROFILE), source="subscription", source_profile="sub-a", source_name="A")
        second, changed = routing.import_value(st, json.dumps(PROFILE), source="manual")
        self.assertFalse(changed)
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(len(st["routing_profiles"]), 1)

    def test_update_keeps_profile_id_and_changes_data(self):
        st = state.load()
        first, _ = routing.import_value(st, json.dumps(PROFILE), source="manual")
        changed_data = dict(PROFILE, Name="Renamed", ProxySites=["geosite:github"])
        updated, changed = routing.update(st, first["id"], json.dumps(changed_data))
        self.assertTrue(changed)
        self.assertEqual(updated["id"], first["id"])
        self.assertEqual(updated["name"], "Renamed")
        self.assertEqual(updated["data"]["ProxySites"], ["geosite:github"])
        self.assertTrue(routing.editable(updated))

    def test_update_rejects_subscription_and_url_profiles(self):
        st = state.load()
        subscription, _ = routing.import_value(
            st, json.dumps(PROFILE), source="subscription", source_profile="sub-a", source_name="A"
        )
        with self.assertRaises(routing.RoutingError):
            routing.update(st, subscription["id"], json.dumps(PROFILE))
        linked, _ = routing._store_profile(
            st,
            routing.normalize_profile(PROFILE),
            source="manual",
            url="https://example.test/route.json",
        )
        with self.assertRaises(routing.RoutingError):
            routing.update(st, linked["id"], json.dumps(PROFILE))

    def test_update_unknown_profile_is_an_error(self):
        st = state.load()
        with self.assertRaises(routing.RoutingError):
            routing.update(st, "route-missing", json.dumps(PROFILE))

    def test_import_command_adds_without_switching(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        self.write_state(modern_state())
        result = commands.routing_import(json.dumps(PROFILE))
        self.assertTrue(result["ok"])
        self.assertEqual(result["routing"]["selected"], "builtin:global")
        profile_id = result["routing"]["profiles"][0]["id"]
        self.assertEqual(result["routing"]["profiles"][0]["name"], "TestRoute")
        self.assertEqual(len(state.load()["routing_profiles"]), 1)
        selected = commands.routing_set(profile_id)
        self.assertEqual(selected["routing"]["selected"], profile_id)
        self.assertEqual(selected["settings"]["routing"], profile_id)

    def test_default_is_neutral_global(self):
        st = state.load()
        self.assertEqual(routing.selected(st), routing.BUILTIN_GLOBAL)
        plan = routing.plan(st)
        self.assertEqual(plan["rules"][-1], "MATCH,PROXY")
        self.assertFalse(any("category-ads" in rule for rule in plan["rules"]))
        self.assertEqual(routing.builtin_ids(), [routing.BUILTIN_GLOBAL, routing.BUILTIN_DIRECT])

    def test_refresh_unknown_profile_is_an_error(self):
        st = state.load()
        with self.assertRaises(routing.RoutingError):
            routing.refresh(st, "route-missing")

    def test_stdin_import_does_not_wait_for_eof(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        self.write_state(modern_state())
        helper = Path(__file__).resolve().parents[1] / "bin" / "omahomo"
        proc = subprocess.Popen(
            [sys.executable, str(helper), "routing", "import", "--stdin"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=dict(os.environ),
        )
        try:
            proc.stdin.write(json.dumps(PROFILE) + "\n")
            proc.stdin.flush()
            out, err = proc.communicate(timeout=5)
        finally:
            if proc.stdin:
                proc.stdin.close()
        self.assertEqual(proc.returncode, 0, err)
        result = json.loads(out)
        self.assertTrue(result["ok"])
        self.assertEqual(result["routing"]["selected"], "builtin:global")
        self.assertEqual(len(result["routing"]["profiles"]), 1)

    def test_stdin_edit_keeps_profile_id(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        self.write_state(modern_state())
        added = commands.routing_import(json.dumps(PROFILE))
        route_id = added["routing"]["profiles"][0]["id"]
        helper = Path(__file__).resolve().parents[1] / "bin" / "omahomo"
        changed = dict(PROFILE, Name="Edited through CLI")
        proc = subprocess.Popen(
            [sys.executable, str(helper), "routing", "edit", route_id, "--stdin"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=dict(os.environ),
        )
        try:
            proc.stdin.write(json.dumps(changed) + "\n")
            proc.stdin.flush()
            out, err = proc.communicate(timeout=5)
        finally:
            if proc.stdin:
                proc.stdin.close()
        self.assertEqual(proc.returncode, 0, err)
        result = json.loads(out)
        self.assertTrue(result["ok"])
        self.assertEqual(result["summary"]["routing_updated"], route_id)
        self.assertEqual(result["routing"]["profiles"][0]["id"], route_id)
        self.assertEqual(result["routing"]["profiles"][0]["name"], "Edited through CLI")

    def test_removing_unused_route_does_not_make_selection_explicit(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        self.write_state(modern_state())
        added = commands.routing_import(json.dumps(PROFILE))
        route_id = added["routing"]["profiles"][0]["id"]
        self.assertFalse(self.read_state()["settings"]["routing_explicit"])
        removed = commands.routing_remove(route_id)
        self.assertEqual(removed["routing"]["selected"], "builtin:global")
        self.assertFalse(self.read_state()["settings"]["routing_explicit"])

    def test_set_and_remove_builtin(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        self.write_state(modern_state())
        result = commands.routing_set("builtin:direct")
        self.assertEqual(result["routing"]["selected"], "builtin:direct")
        with self.assertRaises(commands.CommandFailure):
            commands.routing_remove("builtin:direct")
        result = commands.routing_import(json.dumps(PROFILE))
        profile_id = result["routing"]["profiles"][0]["id"]
        commands.routing_set(profile_id)
        removed = commands.routing_remove(profile_id)
        self.assertEqual(removed["routing"]["selected"], "builtin:global")


class SubscriptionRoutingTests(IsolatedCase):
    def test_subscription_header_installs_and_selects(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        self.write_state(modern_state())
        headers = headers_for("TestVPN")
        headers["routing"] = encoded()
        self.patch_fetch((SAMPLE_SUB, headers, "u1"))
        result = commands.profile_add_subscription("https://example.test/sub")
        self.assertEqual(len(result["routing"]["profiles"]), 1)
        route = result["routing"]["profiles"][0]
        self.assertEqual(route["source"], "subscription")
        self.assertEqual(route["source_name"], "TestVPN")
        self.assertEqual(result["routing"]["selected"], route["id"])
        self.assertIn("rule-providers:", self.read_config())
        self.assertIn("site-category-ru", self.read_config())

    def test_removing_subscription_removes_its_routes(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        self.write_state(modern_state())
        headers = headers_for("TestVPN")
        headers["routing"] = encoded()
        self.patch_fetch((SAMPLE_SUB, headers, "u1"))
        added = commands.profile_add_subscription("https://example.test/sub")
        route_id = added["routing"]["profiles"][0]["id"]
        removed = commands.profile_remove(added["profile"]["id"])
        self.assertEqual(removed["routing"]["profiles"], [])
        self.assertIsNone(routing.find(state.load(), route_id))
        self.assertEqual(removed["routing"]["selected"], routing.BUILTIN_DEFAULT)

    def test_refresh_keeps_routing_no_longer_sent_by_subscription(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        self.write_state(modern_state())
        headers = headers_for("TestVPN")
        headers["routing"] = encoded()
        disabled = headers_for("TestVPN")
        disabled["routing"] = encoded()
        disabled["routing-enable"] = "false"
        self.patch_fetch((SAMPLE_SUB, headers, "u1"), (SAMPLE_SUB, disabled, "u2"))
        added = commands.profile_add_subscription("https://example.test/sub")
        route_id = added["routing"]["profiles"][0]["id"]
        self.assertEqual(added["routing"]["selected"], route_id)

        refreshed = commands.profile_refresh(added["profile"]["id"])
        self.assertEqual(len(refreshed["routing"]["profiles"]), 1)
        self.assertIsNotNone(routing.find(state.load(), route_id))
        self.assertEqual(refreshed["routing"]["selected"], route_id)

    def test_ask_mode_suggests_instead_of_switching(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        data = modern_state()
        data["settings"]["routing_switch"] = "ask"
        self.write_state(data)
        headers = headers_for("TestVPN")
        headers["routing"] = encoded()
        self.patch_fetch((SAMPLE_SUB, headers, "u1"))
        result = commands.profile_add_subscription("https://example.test/sub")
        route = result["routing"]["profiles"][0]
        self.assertEqual(result["routing"]["selected"], routing.BUILTIN_DEFAULT)
        self.assertEqual(result["routing"]["suggestion"]["id"], route["id"])
        self.assertNotIn("site-category-ru", self.read_config())

        commands.routing_suggestion_clear()
        self.assertEqual(commands.status()["routing"]["suggestion"], {})
        selected = commands.routing_set(route["id"])
        self.assertEqual(selected["routing"]["selected"], route["id"])
        self.assertIn("site-category-ru", self.read_config())

    def test_off_mode_imports_without_switching_or_suggesting(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        data = modern_state()
        data["settings"]["routing_switch"] = "off"
        self.write_state(data)
        headers = headers_for("TestVPN")
        headers["routing"] = encoded()
        self.patch_fetch((SAMPLE_SUB, headers, "u1"))
        result = commands.profile_add_subscription("https://example.test/sub")
        self.assertEqual(len(result["routing"]["profiles"]), 1)
        self.assertEqual(result["routing"]["selected"], routing.BUILTIN_DEFAULT)
        self.assertEqual(result["routing"]["suggestion"], {})
        self.assertNotIn("site-category-ru", self.read_config())

    def test_changed_subscription_route_updates_and_stays_selected(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        self.write_state(modern_state())
        first = dict(PROFILE)
        second = dict(PROFILE, LastUpdated="1700000100", ProxySites=["geosite:telegram"])
        headers = headers_for("TestVPN")
        headers["routing"] = encoded(first)
        changed_headers = headers_for("TestVPN")
        changed_headers["routing"] = encoded(second)
        self.patch_fetch((SAMPLE_SUB, headers, "u1"), (SAMPLE_SUB, changed_headers, "u2"))
        added = commands.profile_add_subscription("https://example.test/sub")
        route_id = added["routing"]["profiles"][0]["id"]
        refreshed = commands.profile_refresh(added["profile"]["id"])
        self.assertEqual(len(refreshed["routing"]["profiles"]), 1)
        self.assertEqual(refreshed["routing"]["profiles"][0]["id"], route_id)
        self.assertEqual(refreshed["routing"]["selected"], route_id)
        self.assertEqual(refreshed["routing"]["suggestion"], {})
        self.assertEqual(routing.find(state.load(), route_id)["data"]["ProxySites"], ["geosite:telegram"])

    def test_ask_suggestion_survives_refresh_and_switching_clears_it(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        data = modern_state()
        data["settings"]["routing_switch"] = "ask"
        self.write_state(data)
        headers = headers_for("TestVPN")
        headers["routing"] = encoded()
        self.patch_fetch((SAMPLE_SUB, headers, "u1"), (SAMPLE_SUB, headers, "u2"))
        added = commands.profile_add_subscription("https://example.test/sub")
        route_id = added["routing"]["suggestion"]["id"]
        refreshed = commands.profile_refresh(added["profile"]["id"])
        self.assertEqual(refreshed["routing"]["suggestion"]["id"], route_id)
        switched = commands.routing_use(route_id)
        self.assertEqual(switched["routing"]["selected"], route_id)
        self.assertEqual(switched["routing"]["suggestion"], {})

    def test_native_yaml_rules_are_not_replaced_by_subscription_route(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        self.write_state(modern_state())
        commands.profile_add_yaml(SAMPLE_SUB, name="Native")
        headers = headers_for("TestVPN")
        headers["routing"] = encoded()
        self.patch_fetch((SAMPLE_SUB, headers, "u1"))
        result = commands.profile_add_subscription("https://example.test/sub")
        self.assertEqual(result["routing"]["selected"], routing.BUILTIN_DEFAULT)
        self.assertEqual(result["routing"]["suggestion"], {})
        self.assertEqual(len(result["routing"]["profiles"]), 1)
        self.assertNotIn("site-category-ru", self.read_config())

    def test_manual_choice_survives_subscription_refresh(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        self.write_state(modern_state())
        headers = headers_for("TestVPN")
        headers["routing"] = encoded()
        self.patch_fetch((SAMPLE_SUB, headers, "u1"), (SAMPLE_SUB, headers, "u2"))
        added = commands.profile_add_subscription("https://example.test/sub")
        self.assertEqual(added["routing"]["selected"], added["routing"]["profiles"][0]["id"])
        commands.routing_use("builtin:global")

        refreshed = commands.profile_refresh(added["profile"]["id"])
        self.assertEqual(refreshed["routing"]["selected"], routing.BUILTIN_GLOBAL)
        self.assertEqual(len(refreshed["routing"]["profiles"]), 1)

    def test_autorouting_header_fetches_url(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        self.write_state(modern_state())
        headers = headers_for("EdgeVPN")
        headers["autorouting"] = "incy://autorouting/onadd/https://example.test/route.json"
        self.patch_fetch((SAMPLE_SUB, headers, "u1"))
        with mock.patch.object(routing, "fetch_json", return_value=PROFILE) as fetch:
            result = commands.profile_add_subscription("https://example.test/sub")
        fetch.assert_called_once_with("https://example.test/route.json")
        route = result["routing"]["profiles"][0]
        self.assertTrue(route["auto"])
        self.assertEqual(route["url"], "https://example.test/route.json")
        self.assertEqual(result["routing"]["selected"], route["id"])

    def test_routing_show_returns_rules_and_counts(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        self.write_state(modern_state())
        added = commands.routing_import(json.dumps(PROFILE))
        route_id = added["routing"]["profiles"][0]["id"]
        shown = commands.routing_show(route_id)
        self.assertTrue(shown["ok"])
        self.assertEqual(shown["profile"]["id"], route_id)
        self.assertTrue(shown["editable"])
        self.assertEqual(shown["data"]["ProxySites"], ["geosite:youtube", "full:only.example"])
        self.assertEqual(shown["counts"]["rules"], len(shown["plan"]["rules"]))
        self.assertGreater(shown["counts"]["providers"], 0)
        self.assertIn("RULE-SET,site-category-ru,DIRECT", shown["plan"]["rules"])
        self.assertIn("MetaCubeX", shown["geo"]["sources"])
        self.assertGreater(shown["geo"]["sets"], 0)
        builtin = commands.routing_show("builtin:global")
        self.assertTrue(builtin["builtin"])
        self.assertFalse(builtin["editable"])
        self.assertEqual(builtin["plan"]["rules"][-1], "MATCH,PROXY")
        self.assertEqual(builtin["geo"]["sources"], ["MetaCubeX"])
        self.assertEqual(builtin["geo"]["sets"], 2)
        with self.assertRaises(commands.CommandFailure):
            commands.routing_show("route-missing")

    def test_routing_edit_updates_in_place_and_reloads_selected_route(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        self.write_state(modern_state())
        added = commands.routing_import(json.dumps(PROFILE))
        route_id = added["routing"]["profiles"][0]["id"]
        commands.routing_set(route_id)
        changed_data = dict(PROFILE, Name="Edited", ProxySites=["geosite:github"])
        edited = commands.routing_edit(route_id, json.dumps(changed_data))
        self.assertEqual(edited["routing"]["selected"], route_id)
        self.assertEqual(len(edited["routing"]["profiles"]), 1)
        self.assertEqual(edited["routing"]["profiles"][0]["name"], "Edited")
        self.assertEqual(edited["summary"]["routing_updated"], route_id)
        stored = self.read_state()["routing_profiles"][0]
        self.assertEqual(stored["id"], route_id)
        self.assertEqual(stored["data"]["ProxySites"], ["geosite:github"])

    def test_routing_edit_rejects_managed_profile(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        self.write_state(modern_state())
        headers = headers_for("TestVPN")
        headers["routing"] = encoded()
        self.patch_fetch((SAMPLE_SUB, headers, "u1"))
        result = commands.profile_add_subscription("https://example.test/sub")
        route_id = result["routing"]["profiles"][0]["id"]
        with self.assertRaises(commands.CommandFailure):
            commands.routing_edit(route_id, json.dumps(PROFILE))

    def test_routing_switch_setting_validates_and_clears_suggestion(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        self.write_state(modern_state())
        added = commands.routing_import(json.dumps(PROFILE))
        route = added["routing"]["profiles"][0]
        st = state.load()
        routing.set_suggestion(st, routing.find(st, route["id"]))
        state.save(st)
        self.assertEqual(commands.status()["routing"]["suggestion"]["id"], route["id"])
        asked = commands.settings_set("routing_switch", "ask")
        self.assertEqual(asked["routing"]["switch"], "ask")
        self.assertEqual(asked["routing"]["suggestion"]["id"], route["id"])
        auto = commands.settings_set("routing_switch", "auto")
        self.assertEqual(auto["routing"]["switch"], "auto")
        self.assertEqual(auto["routing"]["suggestion"], {})
        with self.assertRaises(commands.CommandFailure):
            commands.settings_set("routing_switch", "sometimes")

    def test_legacy_routing_setting_is_migrated(self):
        for legacy in ("roscomvpn", "builtin:roscomvpn"):
            data = modern_state()
            data["settings"]["routing"] = legacy
            self.write_state(data)
            result = commands.status()
            self.assertEqual(result["routing"]["selected"], "builtin:global")
            self.assertEqual(self.read_state()["settings"]["routing"], "builtin:global")
            self.assertEqual(result["routing"]["builtins"], ["builtin:global", "builtin:direct"])


if __name__ == "__main__":
    unittest.main()
