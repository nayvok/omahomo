import base64
import json
import unittest
from unittest import mock

from support import FakeEnvironment, IsolatedCase, headers_for, modern_state

from omahomo import commands, config, paths, profiles, routing, state

SUB_A = """\
proxies:
  - name: "A-one"
    type: vless
    server: a1.example
    port: 443
    uuid: 11111111-1111-1111-1111-111111111111
    tls: true
  - name: "A-two"
    type: vless
    server: a2.example
    port: 443
    uuid: 11111111-1111-1111-1111-111111111112
    tls: true
proxy-groups:
  - name: PROXY
    type: select
    proxies: [A-one, A-two]
rules:
  - MATCH,PROXY
"""

SUB_B = """\
proxies:
  - name: "B-one"
    type: vless
    server: b1.example
    port: 443
    uuid: 22222222-2222-2222-2222-222222222222
    tls: true
proxy-groups:
  - name: PROXY
    type: select
    proxies: [B-one]
rules:
  - MATCH,PROXY
"""

SUB_C = """\
proxies:
  - name: "C-one"
    type: vless
    server: c1.example
    port: 443
    uuid: 33333333-3333-3333-3333-333333333333
    tls: true
proxy-groups:
  - name: PROXY
    type: select
    proxies: [C-one]
rules:
  - MATCH,PROXY
"""

LINK_REALITY = (
    "vless://aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa@reality.example:443"
    "?type=tcp&security=reality&sni=reality.example&fp=chrome"
    "&pbk=urG7cl-X5IkihCYFCySLh2vUsocEEbMFbDdAQUUXEXk&sid=abcd"
    "&flow=xtls-rprx-vision#Reality"
)
LINK_WS = (
    "vless://bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb@ws.example:8443"
    "?type=ws&security=tls&sni=ws.example&path=%2Fws&host=cdn.ws.example#WS"
)
LINK_GRPC = (
    "vless://cccccccc-cccc-cccc-cccc-cccccccccccc@grpc.example:443"
    "?type=grpc&security=tls&sni=grpc.example&serviceName=grpcsvc#gRPC"
)
LINK_H2 = (
    "vless://dddddddd-dddd-dddd-dddd-dddddddddddd@h2.example:443"
    "?type=h2&security=tls&sni=h2.example&host=h2.example&path=%2Fh2#H2"
)


def route(name, direct="geosite:category-ru", proxy="geosite:youtube", updated="1700000001"):
    return {
        "Name": name,
        "GlobalProxy": "true",
        "LastUpdated": updated,
        "DirectSites": [direct],
        "ProxySites": [proxy],
        "BlockSites": ["geosite:category-ads"],
    }


def route_header(profile):
    return base64.b64encode(json.dumps(profile).encode("utf-8")).decode("ascii")


class MultiSubscriptionTests(IsolatedCase):
    def setUp(self):
        super().setUp()
        self.env = FakeEnvironment()
        self.patch_environment(self.env)
        self.write_state(modern_state())

    def add(self, url, body, provider, routing_profile=None, autorouting=None):
        headers = headers_for(provider)
        if routing_profile is not None:
            headers["routing"] = route_header(routing_profile)
        if autorouting is not None:
            headers["autorouting"] = autorouting
        return headers, (body, headers, url)

    def test_three_subscriptions_and_routing_profiles(self):
        headers_a, result_a = self.add(
            "https://example.test/a", SUB_A, "Alpha", route("RouteA", "geosite:category-ru", "geosite:youtube")
        )
        headers_b, result_b = self.add(
            "https://example.test/b", SUB_B, "Beta", route("RouteB", "geosite:telegram", "geosite:github", "1700000002")
        )
        headers_c, result_c = self.add("https://example.test/c", SUB_C, "Gamma")
        fetch = self.patch_fetch(result_a, result_b, result_c)

        first = commands.profile_add_subscription("https://example.test/a")
        self.assertEqual(first["profile"]["provider"], "Alpha")
        self.assertEqual(len(first["profiles"]), 1)
        self.assertEqual(len(first["routing"]["profiles"]), 1)
        route_a = first["routing"]["profiles"][0]
        self.assertEqual(route_a["name"], "RouteA")
        self.assertEqual(first["routing"]["selected"], route_a["id"])
        self.assertIn("A-one", self.read_config())
        self.assertIn("site-category-ru", self.read_config())

        second = commands.profile_add_subscription("https://example.test/b")
        self.assertEqual(second["profile"]["provider"], "Beta")
        self.assertEqual(len(second["profiles"]), 2)
        self.assertEqual(len(second["routing"]["profiles"]), 2)
        self.assertEqual(second["routing"]["selected"], route_a["id"], "a second provider must not silently override an explicit route")
        self.assertIn("B-one", self.read_config())
        self.assertNotIn("A-one", self.read_config())

        third = commands.profile_add_subscription("https://example.test/c")
        self.assertEqual(third["profile"]["provider"], "Gamma")
        self.assertEqual(len(third["profiles"]), 3)
        self.assertEqual(len(third["routing"]["profiles"]), 2)
        self.assertEqual(third["routing"]["selected"], route_a["id"])
        self.assertIn("C-one", self.read_config())

        route_b = next(item for item in third["routing"]["profiles"] if item["name"] == "RouteB")
        switched = commands.routing_set(route_b["id"])
        self.assertEqual(switched["routing"]["selected"], route_b["id"])
        self.assertIn("site-telegram", self.read_config())
        self.assertIn("site-github", self.read_config())
        self.assertNotIn("site-category-ru", self.read_config())

        # Refreshing an inactive subscription updates its stored route without
        # disturbing the active route.
        fetch.side_effect = [(SUB_A, headers_a, "a2")]
        refreshed = commands.profile_refresh(first["profile"]["id"])
        self.assertEqual(refreshed["routing"]["selected"], route_b["id"])
        self.assertIn("site-telegram", self.read_config())
        self.assertEqual(len(refreshed["routing"]["profiles"]), 2)

        # Removing the subscription that owns the inactive route removes only
        # that route.
        removed = commands.profile_remove(first["profile"]["id"])
        self.assertEqual(len(removed["profiles"]), 2)
        self.assertEqual(len(removed["routing"]["profiles"]), 1)
        self.assertEqual(removed["routing"]["selected"], route_b["id"])
        self.assertIn("site-telegram", self.read_config())

        # Removing the subscription that owns the selected route falls back to
        # the neutral global policy.
        removed = commands.profile_remove(second["profile"]["id"])
        self.assertEqual(removed["routing"]["selected"], routing.BUILTIN_GLOBAL)
        self.assertEqual(removed["routing"]["profiles"], [])
        self.assertIn("MATCH,PROXY", self.read_config())
        self.assertIn("C-one", self.read_config())

        final = commands.profile_remove(third["profile"]["id"])
        self.assertEqual(final["profiles"], [])
        self.assertIn("MATCH,DIRECT", self.read_config())

    def test_autorouting_profile_and_same_name_from_two_subscriptions(self):
        headers_a, result_a = self.add("https://example.test/a", SUB_A, "Alpha")
        headers_b, result_b = self.add("https://example.test/b", SUB_B, "Beta")
        self.patch_fetch(result_a, result_b)
        with mock.patch.object(routing, "fetch_json", side_effect=[route("SharedRoute", "geosite:category-ru", "geosite:youtube")]):
            first = commands.profile_add_subscription("https://example.test/a")
        # Replace the static profile with an autorouting URL for the same sub.
        headers_a["autorouting"] = "incy://autorouting/onadd/https://example.test/route.json"
        headers_a.pop("routing", None)
        self.patch_fetch((SUB_A, headers_a, "a3"))
        with mock.patch.object(routing, "fetch_json", return_value=route("SharedRoute", "geosite:telegram", "geosite:github")):
            refreshed = commands.profile_refresh(first["profile"]["id"])
        self.assertEqual(len(refreshed["routing"]["profiles"]), 1)
        self.assertTrue(refreshed["routing"]["profiles"][0]["auto"])
        self.assertTrue(refreshed["routing"]["profiles"][0]["url"].endswith("/route.json"))

        # A different subscription may use the same route name; it stays a
        # separate profile because it belongs to a different subscription.
        headers_b["routing"] = route_header(route("SharedRoute", "geosite:category-ru", "geosite:youtube"))
        self.patch_fetch((SUB_B, headers_b, "b3"))
        second = commands.profile_add_subscription("https://example.test/b")
        self.assertEqual(len(second["routing"]["profiles"]), 2)
        self.assertEqual({item["name"] for item in second["routing"]["profiles"]}, {"SharedRoute"})

    def test_five_routing_profiles_stay_selectable(self):
        results = []
        for index in range(5):
            profile = route(
                "Route%d" % index,
                "domain:r%d.example" % index,
                "domain:p%d.example" % index,
                "17000000%02d" % index,
            )
            headers = headers_for("Provider%d" % index)
            headers["routing"] = route_header(profile)
            results.append((SUB_A, headers, "u%d" % index))
        self.patch_fetch(*results)
        for index in range(5):
            commands.profile_add_subscription("https://example.test/%d" % index)
        status = commands.status()
        self.assertEqual(len(status["routing"]["profiles"]), 5)
        self.assertEqual(len({item["id"] for item in status["routing"]["profiles"]}), 5)
        last = status["routing"]["profiles"][-1]
        selected = commands.routing_set(last["id"])
        self.assertEqual(selected["routing"]["selected"], last["id"])
        text = self.read_config()
        self.assertIn("DOMAIN-SUFFIX,r4.example,DIRECT", text)
        self.assertIn("DOMAIN-SUFFIX,p4.example,PROXY", text)
        self.assertNotIn("r3.example", text)

    def test_removing_active_subscription_switches_to_remaining(self):
        headers_a, result_a = self.add("https://example.test/a", SUB_A, "Alpha", route("RouteA"))
        headers_b, result_b = self.add("https://example.test/b", SUB_B, "Beta", route("RouteB"))
        self.patch_fetch(result_a, result_b)
        first = commands.profile_add_subscription("https://example.test/a")
        second = commands.profile_add_subscription("https://example.test/b")
        self.assertEqual(second["profile"]["provider"], "Beta")
        removed = commands.profile_remove(second["profile"]["id"])
        self.assertEqual(removed["profile"]["provider"], "Alpha")
        self.assertIn("A-one", self.read_config())
        self.assertEqual(len(removed["routing"]["profiles"]), 1)
        self.assertEqual(removed["routing"]["profiles"][0]["name"], "RouteA")


class MultiVlessTests(IsolatedCase):
    def setUp(self):
        super().setUp()
        self.env = FakeEnvironment()
        self.env.manager.node_names.return_value = ["Reality", "WS", "gRPC", "H2", "WS-duplicate-name"]
        self.patch_environment(self.env)
        self.write_state(modern_state())

    def test_many_transports_duplicates_and_removal(self):
        links = "\n".join([
            LINK_REALITY,
            LINK_WS,
            LINK_GRPC,
            LINK_H2,
            LINK_REALITY,          # duplicate link
            LINK_WS + "-duplicate-name",  # unique link, same name
            "not-a-vless-link",
        ])
        result = commands.profile_add_links(links)
        self.assertEqual(result["summary"]["added"], 5)
        self.assertEqual(len(result["summary"]["errors"]), 1)
        self.assertEqual(result["profile"]["kind"], "manual")
        self.assertEqual(result["profile"]["node_count"], 5)
        names = [row["name"] for row in result["nodes"] if row["kind"] == "node"]
        self.assertEqual(len(names), 5)
        self.assertEqual(len(set(names)), 5, "duplicate names must get a suffix")
        text = self.read_config()
        for name in ("Reality", "WS", "gRPC", "H2"):
            self.assertIn(name, text)
        self.assertIn("grpc-opts:", text)
        self.assertIn("h2-opts:", text)

        # Add a subscription alongside the manual profile and switch between
        # them; the manual server set must survive.
        headers = headers_for("Sub")
        self.patch_fetch((SUB_A, headers, "sub"))
        added = commands.profile_add_subscription("https://example.test/sub")
        self.assertEqual(added["profile"]["provider"], "Sub")
        self.assertIn("A-one", self.read_config())
        manual = commands.profile_use("manual")
        self.assertEqual(manual["profile"]["kind"], "manual")
        self.assertIn("Reality", self.read_config())
        self.assertNotIn("A-one", self.read_config())
        self.assertEqual(manual["profile"]["node_count"], 5)

        removed = commands.profile_remove_node("manual", "Reality")
        self.assertEqual(removed["profile"]["node_count"], 4)
        self.assertNotIn("Reality", self.read_config())
        for name in ("WS", "gRPC", "H2"):
            self.assertIn(name, self.read_config())

    def test_three_subscriptions_and_five_manual_nodes_together(self):
        headers_a = headers_for("Alpha"); headers_a["routing"] = route_header(route("RouteA", "domain:a.example", "domain:pa.example"))
        headers_b = headers_for("Beta"); headers_b["routing"] = route_header(route("RouteB", "domain:b.example", "domain:pb.example", "1700000002"))
        headers_c = headers_for("Gamma")
        self.patch_fetch(
            (SUB_A, headers_a, "a"),
            (SUB_B, headers_b, "b"),
            (SUB_C, headers_c, "c"),
        )
        commands.profile_add_subscription("https://example.test/a")
        commands.profile_add_subscription("https://example.test/b")
        third = commands.profile_add_subscription("https://example.test/c")
        route_b = next(item for item in third["routing"]["profiles"] if item["name"] == "RouteB")
        added = commands.profile_add_links("\n".join([LINK_REALITY, LINK_WS, LINK_GRPC, LINK_H2]))
        self.assertEqual(added["profile"]["node_count"], 4)
        self.assertEqual(len(added["profiles"]), 4)
        self.assertEqual(profiles.active(state.load())["id"], "manual")

        selected = commands.routing_set(route_b["id"])
        self.assertEqual(selected["routing"]["selected"], route_b["id"])
        text = self.read_config()
        for name in ("Reality", "WS", "gRPC", "H2"):
            self.assertIn(name, text)
        self.assertIn("DOMAIN-SUFFIX,b.example,DIRECT", text)
        self.assertNotIn("A-one", text)

        subscription = next(item for item in profiles.listings(state.load()) if item["provider"] == "Beta")
        switched = commands.profile_use(subscription["id"])
        self.assertEqual(switched["profile"]["provider"], "Beta")
        self.assertIn("B-one", self.read_config())
        self.assertIn("DOMAIN-SUFFIX,b.example,DIRECT", self.read_config())
        self.assertNotIn("Reality", self.read_config())

    def test_last_manual_node_falls_back_to_subscription(self):
        headers = headers_for("Sub")
        self.patch_fetch((SUB_A, headers, "sub"))
        commands.profile_add_subscription("https://example.test/sub")
        commands.profile_add_links(LINK_REALITY)
        self.assertEqual(profiles.active(state.load())["id"], "manual")
        removed = commands.profile_remove_node("manual", "Reality")
        self.assertEqual(removed["profile"]["provider"], "Sub")
        self.assertIn("A-one", self.read_config())
        self.assertIsNone(profiles.find(state.load(), "manual"))

    def test_manual_profile_keeps_global_routing_while_subscription_has_route(self):
        headers = headers_for("Sub")
        headers["routing"] = route_header(route("RouteA", "geosite:telegram", "geosite:youtube"))
        self.patch_fetch((SUB_A, headers, "sub"))
        commands.profile_add_subscription("https://example.test/sub")
        commands.profile_add_links(LINK_REALITY)
        self.assertIn("site-telegram", self.read_config())
        self.assertIn("Reality", self.read_config())
        # Switching back to the subscription does not lose the route.
        switched = commands.profile_use(next(p["id"] for p in profiles.listings(state.load()) if p["kind"] == "subscription"))
        self.assertIn("site-telegram", self.read_config())
        self.assertIn("A-one", self.read_config())


if __name__ == "__main__":
    unittest.main()
