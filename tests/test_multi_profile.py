import unittest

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


class MultiSubscriptionTests(IsolatedCase):
    def setUp(self):
        super().setUp()
        self.env = FakeEnvironment()
        self.patch_environment(self.env)
        self.write_state(modern_state())

    def add(self, url, body, provider):
        headers = headers_for(provider)
        return headers, (body, headers, url)

    def test_three_subscriptions_and_independent_routing(self):
        _, result_a = self.add("https://example.test/a", SUB_A, "Alpha")
        _, result_b = self.add("https://example.test/b", SUB_B, "Beta")
        _, result_c = self.add("https://example.test/c", SUB_C, "Gamma")
        fetch = self.patch_fetch(result_a, result_b, result_c)

        first = commands.profile_add_subscription("https://example.test/a")
        self.assertEqual(first["profile"]["provider"], "Alpha")
        self.assertEqual(len(first["profiles"]), 1)
        self.assertEqual(first["routing"]["profiles"], [])

        second = commands.profile_add_subscription("https://example.test/b")
        self.assertEqual(second["profile"]["provider"], "Beta")
        self.assertEqual(len(second["profiles"]), 2)
        third = commands.profile_add_subscription("https://example.test/c")
        self.assertEqual(third["profile"]["provider"], "Gamma")
        self.assertEqual(len(third["profiles"]), 3)

        route_a = commands.routing_import(
            "rules:\n  - DOMAIN-SUFFIX,a.example,DIRECT\n  - MATCH,PROXY\n", "RouteA"
        )["routing_added"]
        route_b = commands.routing_import(
            "rules:\n  - DOMAIN-SUFFIX,b.example,DIRECT\n  - MATCH,PROXY\n", "RouteB"
        )["routing_added"]
        self.assertEqual(len(commands.status()["routing"]["profiles"]), 2)

        switched = commands.routing_set(route_a)
        self.assertEqual(switched["routing"]["selected"], route_a)
        self.assertIn("DOMAIN-SUFFIX,a.example,DIRECT", self.read_config())

        switched = commands.routing_set(route_b)
        self.assertEqual(switched["routing"]["selected"], route_b)
        self.assertIn("DOMAIN-SUFFIX,b.example,DIRECT", self.read_config())

        fetch.side_effect = [(SUB_A, headers_for("Alpha"), "a2")]
        refreshed = commands.profile_refresh(first["profile"]["id"])
        self.assertEqual(refreshed["routing"]["selected"], route_b)
        self.assertEqual(len(refreshed["routing"]["profiles"]), 2)

        removed = commands.profile_remove(first["profile"]["id"])
        self.assertEqual(len(removed["profiles"]), 2)
        self.assertEqual(len(removed["routing"]["profiles"]), 2)
        self.assertEqual(removed["routing"]["selected"], route_b)

        removed = commands.routing_remove(route_b)
        self.assertEqual(removed["routing"]["selected"], routing.BUILTIN_GLOBAL)
        self.assertIn("MATCH,PROXY", self.read_config())
        self.assertEqual(len(removed["routing"]["profiles"]), 1)

        commands.profile_remove(second["profile"]["id"])
        final = commands.profile_remove(third["profile"]["id"])
        self.assertEqual(final["profiles"], [])
        self.assertIn("MATCH,DIRECT", self.read_config())

    def test_five_routing_profiles_stay_selectable(self):
        commands.profile_add_links(LINK_REALITY)
        ids = []
        for index in range(5):
            ids.append(
                commands.routing_import(
                    "rules:\n  - DOMAIN-SUFFIX,r%d.example,DIRECT\n  - DOMAIN-SUFFIX,p%d.example,PROXY\n"
                    % (index, index),
                    "Route%d" % index,
                )["routing_added"]
            )
        status = commands.status()
        self.assertEqual(len(status["routing"]["profiles"]), 5)
        self.assertEqual(len({item["id"] for item in status["routing"]["profiles"]}), 5)
        selected = commands.routing_set(ids[-1])
        self.assertEqual(selected["routing"]["selected"], ids[-1])
        text = self.read_config()
        self.assertIn("DOMAIN-SUFFIX,r4.example,DIRECT", text)
        self.assertIn("DOMAIN-SUFFIX,p4.example,PROXY", text)
        self.assertNotIn("r3.example", text)

    def test_removing_active_subscription_switches_to_remaining(self):
        _, result_a = self.add("https://example.test/a", SUB_A, "Alpha")
        _, result_b = self.add("https://example.test/b", SUB_B, "Beta")
        self.patch_fetch(result_a, result_b)
        commands.profile_add_subscription("https://example.test/a")
        second = commands.profile_add_subscription("https://example.test/b")
        self.assertEqual(second["profile"]["provider"], "Beta")
        removed = commands.profile_remove(second["profile"]["id"])
        self.assertEqual(removed["profile"]["provider"], "Alpha")
        self.assertIn("A-one", self.read_config())
        self.assertEqual(removed["routing"]["profiles"], [])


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
        headers_a = headers_for("Alpha")
        headers_b = headers_for("Beta")
        headers_c = headers_for("Gamma")
        self.patch_fetch(
            (SUB_A, headers_a, "a"),
            (SUB_B, headers_b, "b"),
            (SUB_C, headers_c, "c"),
        )
        commands.profile_add_subscription("https://example.test/a")
        commands.profile_add_subscription("https://example.test/b")
        commands.profile_add_subscription("https://example.test/c")
        added = commands.profile_add_links("\n".join([LINK_REALITY, LINK_WS, LINK_GRPC, LINK_H2]))
        self.assertEqual(added["profile"]["node_count"], 4)
        self.assertEqual(len(added["profiles"]), 4)
        self.assertEqual(profiles.active(state.load())["id"], "manual")

        route_b = commands.routing_import(
            "rules:\n  - DOMAIN-SUFFIX,b.example,DIRECT\n  - MATCH,PROXY\n", "RouteB"
        )["routing_added"]
        selected = commands.routing_set(route_b)
        self.assertEqual(selected["routing"]["selected"], route_b)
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

    def test_builtin_lan_can_be_edited_while_selected(self):
        headers = headers_for("Sub")
        self.patch_fetch((SUB_A, headers, "sub"))
        commands.profile_add_subscription("https://example.test/sub")
        commands.routing_set("builtin:lan")
        self.assertIn('    "*": system\n', self.read_config())
        custom = (
            "rules:\n"
            "  - DOMAIN-SUFFIX,example.test,DIRECT\n"
            "  - MATCH,PROXY\n"
        )
        commands.routing_edit("builtin:lan", custom, "Home LAN")
        self.assertEqual(commands.status()["routing"]["selected"], "builtin:lan")
        self.assertEqual(
            commands.status()["routing"]["builtin_names"]["builtin:lan"], "Home LAN"
        )
        text = self.read_config()
        self.assertIn("DOMAIN-SUFFIX,example.test,DIRECT", text)
        self.assertIn("nameserver-policy:", text)
        commands.routing_reset("builtin:lan")
        text = self.read_config()
        self.assertIn("DOMAIN-SUFFIX,lan,DIRECT", text)
        self.assertNotIn("DOMAIN-SUFFIX,example.test,DIRECT", text)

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

    def test_manual_profile_keeps_routing_while_subscription_has_route(self):
        headers = headers_for("Sub")
        self.patch_fetch((SUB_A, headers, "sub"))
        commands.profile_add_subscription("https://example.test/sub")
        route_id = commands.routing_import(
            "rules:\n  - DOMAIN-SUFFIX,telegram.org,DIRECT\n  - MATCH,PROXY\n", "RouteA"
        )["routing_added"]
        commands.routing_set(route_id)
        commands.profile_add_links(LINK_REALITY)
        self.assertIn("DOMAIN-SUFFIX,telegram.org,DIRECT", self.read_config())
        self.assertIn("Reality", self.read_config())
        # Switching back to the subscription does not lose the route.
        switched = commands.profile_use(next(p["id"] for p in profiles.listings(state.load()) if p["kind"] == "subscription"))
        self.assertIn("DOMAIN-SUFFIX,telegram.org,DIRECT", self.read_config())
        self.assertIn("A-one", self.read_config())


if __name__ == "__main__":
    unittest.main()
