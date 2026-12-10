import json
import sys
import unittest
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

from omahomo import nodes  # noqa: E402


UUID = "11111111-2222-3333-4444-555555555555"
HOST = "node.example.com"


def make_link(query="", name="Test Node", uuid=UUID, host=HOST, port=443, fragment=None):
    link = "vless://%s@%s:%d" % (uuid, host, port)
    if query:
        link += "?" + query
    if fragment is not None:
        link += "#" + fragment
    elif name is not None:
        link += "#" + urllib.parse.quote(name, safe="")
    return link


class ParseLinkTests(unittest.TestCase):
    def assert_node_error(self, link):
        with self.assertRaises(nodes.NodeError) as ctx:
            nodes.parse_link(link)
        message = str(ctx.exception)
        self.assertNotIn(UUID, message)
        self.assertNotIn(UUID.upper(), message)
        self.assertNotIn("vless://", message)
        self.assertNotIn(link, message)
        return message

    def test_reality_link(self):
        link = make_link(
            "type=tcp&security=reality&sni=TLS.example.com&fp=chrome"
            "&pbk=PUBLIC-KEY&sid=abcd1234&flow=xtls-rprx-vision"
            "&headerType=none&encryption=none&spx=%2F",
            name="Reality Node",
        )
        parsed = nodes.parse_link(link)
        self.assertEqual(parsed["name"], "Reality Node")
        self.assertEqual(parsed["link"], link)
        proxy = parsed["proxy"]
        self.assertEqual(proxy["name"], "Reality Node")
        self.assertEqual(proxy["type"], "vless")
        self.assertEqual(proxy["server"], HOST)
        self.assertEqual(proxy["port"], 443)
        self.assertEqual(proxy["uuid"], UUID)
        self.assertIs(proxy["udp"], True)
        self.assertIs(proxy["tls"], True)
        self.assertEqual(proxy["servername"], "TLS.example.com")
        self.assertEqual(proxy["client-fingerprint"], "chrome")
        self.assertEqual(proxy["flow"], "xtls-rprx-vision")
        self.assertEqual(proxy["network"], "tcp")
        self.assertEqual(
            proxy["reality-opts"],
            {"public-key": "PUBLIC-KEY", "short-id": "abcd1234"},
        )
        self.assertNotIn("skip-cert-verify", proxy)
        self.assertNotIn("link", proxy)

        block = nodes.proxies_block([parsed])
        self.assertIn('  - name: "Reality Node"\n', block)
        self.assertIn(
            '    reality-opts:\n'
            '      public-key: "PUBLIC-KEY"\n'
            '      short-id: "abcd1234"\n',
            block,
        )
        self.assertIn('    network: "tcp"\n', block)
        self.assertNotIn("skip-cert-verify", block)

    def test_tls_ws_link(self):
        link = make_link(
            "type=ws&security=tls&path=%2Fws%3Fed%3D2048&host=cdn.example.com",
            name="WS Node",
        )
        proxy = nodes.parse_link(link)["proxy"]
        self.assertIs(proxy["tls"], True)
        self.assertEqual(proxy["network"], "ws")
        self.assertEqual(proxy["servername"], "cdn.example.com")
        self.assertEqual(
            proxy["ws-opts"],
            {"path": "/ws?ed=2048", "headers": {"Host": "cdn.example.com"}},
        )
        block = nodes.proxies_block([nodes.parse_link(link)])
        self.assertIn('    network: "ws"\n', block)
        self.assertIn('    ws-opts:\n      path: "/ws?ed=2048"\n', block)
        self.assertIn('      headers:\n        Host: "cdn.example.com"\n', block)

    def test_tls_grpc_link(self):
        link = make_link(
            "type=grpc&security=tls&serviceName=grpc-svc&sni=grpc.example.com"
            "&alpn=h2,http%2F1.1",
            name="GRPC Node",
        )
        parsed = nodes.parse_link(link)
        proxy = parsed["proxy"]
        self.assertIs(proxy["tls"], True)
        self.assertEqual(proxy["servername"], "grpc.example.com")
        self.assertEqual(proxy["network"], "grpc")
        self.assertEqual(proxy["grpc-opts"], {"grpc-service-name": "grpc-svc"})
        self.assertEqual(proxy["alpn"], ["h2", "http/1.1"])

        block = nodes.proxies_block([parsed])
        self.assertIn('    network: "grpc"\n', block)
        self.assertIn(
            '    grpc-opts:\n      grpc-service-name: "grpc-svc"\n', block
        )
        self.assertIn('    alpn: ["h2", "http/1.1"]\n', block)

    def test_h2_link(self):
        link = make_link(
            "type=h2&security=tls&host=h2.example.com&path=%2Fh2&sni=h2.example.com",
            name="H2 Node",
        )
        parsed = nodes.parse_link(link)
        proxy = parsed["proxy"]
        self.assertEqual(proxy["network"], "h2")
        self.assertEqual(
            proxy["h2-opts"], {"host": ["h2.example.com"], "path": "/h2"}
        )
        block = nodes.proxies_block([parsed])
        self.assertIn('    network: "h2"\n', block)
        self.assertIn(
            '    h2-opts:\n      host: ["h2.example.com"]\n      path: "/h2"\n',
            block,
        )

    def test_plain_link_has_no_tls(self):
        link = make_link(
            "type=tcp&security=none&sni=ignored.example.com", name="Plain Node"
        )
        parsed = nodes.parse_link(link)
        proxy = parsed["proxy"]
        self.assertNotIn("tls", proxy)
        self.assertNotIn("servername", proxy)
        self.assertNotIn("skip-cert-verify", proxy)
        self.assertEqual(proxy["network"], "tcp")
        block = nodes.proxies_block([parsed])
        self.assertNotIn("tls: true", block)
        self.assertNotIn("servername", block)

    def test_flow_only_for_tcp(self):
        link = make_link(
            "type=ws&security=tls&path=%2Fws&flow=xtls-rprx-vision",
            name="WS Flow",
        )
        proxy = nodes.parse_link(link)["proxy"]
        self.assertNotIn("flow", proxy)

    def test_skip_cert_verify(self):
        for query in (
            "type=tcp&security=tls&allowInsecure=1",
            "type=tcp&security=tls&insecure=true",
        ):
            with self.subTest(query=query):
                proxy = nodes.parse_link(make_link(query, name="TLS"))["proxy"]
                self.assertIs(proxy["skip-cert-verify"], True)
        proxy = nodes.parse_link(
            make_link("type=tcp&security=tls&allowInsecure=0", name="TLS")
        )["proxy"]
        self.assertNotIn("skip-cert-verify", proxy)

    def test_percent_encoded_name(self):
        display = '🇳🇱 "Нидерланды" Amsterdam'
        link = make_link("type=tcp&security=tls&sni=example.com", name=display)
        parsed = nodes.parse_link(link)
        self.assertEqual(parsed["name"], display)
        quoted = json.dumps(display, ensure_ascii=False)
        block = nodes.proxies_block([parsed])
        self.assertIn("  - name: %s\n" % quoted, block)
        self.assertIn('\\"', block)

    def test_cyrillic_name(self):
        display = "🇷🇺 Москва"
        parsed = nodes.parse_link(make_link("type=tcp", name=display))
        self.assertEqual(parsed["name"], display)
        self.assertIn(
            '  - name: "🇷🇺 Москва"\n', nodes.proxies_block([parsed])
        )

    def test_name_sanitizing_and_truncating(self):
        fragment = urllib.parse.quote("\n  Ночь   Москва \t\n", safe="")
        parsed = nodes.parse_link(make_link("type=tcp", fragment=fragment))
        self.assertEqual(parsed["name"], "Ночь Москва")
        self.assertNotIn("\n", parsed["name"])

        long_name = "a" * 80
        parsed = nodes.parse_link(make_link("type=tcp", name=long_name))
        self.assertEqual(parsed["name"], "a" * nodes.MAX_NAME)
        self.assertEqual(len(parsed["name"]), 64)

    def test_empty_fragment_falls_back_to_host_port(self):
        link = make_link("type=tcp", name=None)
        self.assertEqual(nodes.parse_link(link)["name"], "%s:443" % HOST)
        blank = make_link("type=tcp", fragment="%20%20")
        self.assertEqual(nodes.parse_link(blank)["name"], "%s:443" % HOST)

    def test_uppercase_uuid_and_scheme(self):
        link = make_link("type=tcp", name="Upper", uuid=UUID.upper()).replace(
            "vless://", "VLESS://", 1
        )
        proxy = nodes.parse_link(link)["proxy"]
        self.assertEqual(proxy["uuid"], UUID.upper())

    def test_unique_name(self):
        taken = []
        for _ in range(3):
            taken.append(nodes.unique_name("x", taken))
        self.assertEqual(taken, ["x", "x 2", "x 3"])
        self.assertEqual(nodes.unique_name("x", ["x", "x 2"]), "x 3")
        self.assertEqual(nodes.unique_name("new", ["x", "x 2"]), "new")
        self.assertEqual(nodes.unique_name("x", []), "x")

    def test_rejects_unsupported_transports(self):
        for network in ("quic", "kcp", "http", "httpupgrade"):
            with self.subTest(network=network):
                self.assert_node_error(
                    make_link("type=%s&security=tls" % network, name="Bad")
                )

    def test_rejects_bad_header_type(self):
        self.assert_node_error(
            make_link("type=tcp&security=tls&headerType=http", name="Bad")
        )

    def test_rejects_reality_without_public_key(self):
        message = self.assert_node_error(
            make_link("type=tcp&security=reality&sni=example.com", name="Bad")
        )
        self.assertIn("public key", message.lower())

    def test_rejects_bad_uuid(self):
        for uuid in ("not-a-uuid", "11111111222233334444555555555555", ""):
            with self.subTest(uuid=uuid):
                link = make_link("type=tcp", name="Bad", uuid=uuid)
                self.assert_node_error(link)

    def test_rejects_bad_port(self):
        for port in (0, 70000):
            with self.subTest(port=port):
                link = make_link("type=tcp", name="Bad", port=port)
                self.assert_node_error(link)
        self.assert_node_error(
            "vless://%s@%s:abc?type=tcp#Bad" % (UUID, HOST)
        )
        self.assert_node_error("vless://%s@%s?type=tcp#Bad" % (UUID, HOST))
        self.assert_node_error("vless://%s@:443?type=tcp#Bad" % UUID)

    def test_rejects_bad_security(self):
        self.assert_node_error(
            make_link("type=tcp&security=xtls", name="Bad")
        )

    def test_rejects_encryption(self):
        self.assert_node_error(
            make_link("type=tcp&encryption=aes-128-gcm", name="Bad")
        )

    def test_rejects_malformed_percent_encoding(self):
        self.assert_node_error(
            "vless://%s@%s:443?type=tcp&path=%%ZZ#Bad" % (UUID, HOST)
        )
        self.assert_node_error(
            "vless://%s@%s:443?type=tcp#Bad%%E0%%A4%%A" % (UUID, HOST)
        )

    def test_error_messages_are_not_the_link(self):
        link = make_link("type=quic&security=tls", name="Bad")
        with self.assertRaises(nodes.NodeError) as ctx:
            nodes.parse_link(link)
        self.assertNotIn(UUID, str(ctx.exception))
        self.assertNotIn("vless://", str(ctx.exception))


class ProxiesBlockTests(unittest.TestCase):
    def _nodes(self):
        first = nodes.parse_link(
            make_link("type=tcp&security=tls&sni=one.example.com", name="One")
        )
        second = nodes.parse_link(
            make_link(
                "type=ws&security=tls&path=%2Fws&host=two.example.com",
                name="Two",
            )
        )
        return [first, second]

    def test_two_nodes(self):
        block = nodes.proxies_block(self._nodes())
        self.assertTrue(block.startswith("proxies:\n"))
        entries = [
            line for line in block.splitlines() if line.startswith("  - name: ")
        ]
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0], '  - name: "One"')
        self.assertEqual(entries[1], '  - name: "Two"')
        self.assertTrue(block.endswith("\n"))
        self.assertFalse(block.endswith("\n\n"))
        self.assertNotIn("\t", block)
        self.assertNotIn("\n\n", block)
        self.assertIn("    port: 443\n", block)
        self.assertIn("    udp: true\n", block)

    def test_duplicate_name_is_rejected(self):
        first = nodes.parse_link(make_link("type=tcp", name="Same"))
        second = nodes.parse_link(make_link("type=ws", name="Same"))
        with self.assertRaises(nodes.NodeError):
            nodes.proxies_block([first, second])

    def test_empty_list_is_rejected(self):
        for value in ([], ()):
            with self.subTest(value=value):
                with self.assertRaises(nodes.NodeError):
                    nodes.proxies_block(value)


if __name__ == "__main__":
    unittest.main()
