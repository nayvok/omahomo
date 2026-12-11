import base64
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from support import FakeEnvironment, IsolatedCase, modern_state

from omahomo import commands, nodes, profiles

UUID = "11111111-2222-3333-4444-555555555555"
UUID2 = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


def vmess_link(**overrides):
    data = {
        "v": "2",
        "ps": "VMess WS",
        "add": "vmess.example.com",
        "port": "443",
        "id": UUID,
        "aid": "0",
        "scy": "auto",
        "net": "ws",
        "type": "none",
        "host": "cdn.example.com",
        "path": "/ws",
        "tls": "tls",
        "sni": "cdn.example.com",
    }
    data.update(overrides)
    payload = base64.b64encode(json.dumps(data).encode("utf-8")).decode("ascii")
    return "vmess://" + payload


TROJAN = (
    "trojan://p%40ss@trojan.example.com:443?sni=trojan.example.com&type=ws"
    "&path=%2Ft&host=cdn.example.com&allowInsecure=1#Trojan"
)


def ss_link(method="aes-256-gcm", password="secret", host="ss.example.com", port=8388, name="SS"):
    userinfo = base64.urlsafe_b64encode(("%s:%s" % (method, password)).encode()).decode().rstrip("=")
    return "ss://%s@%s:%d#%s" % (userinfo, host, port, urllib.parse.quote(name))


HY2 = (
    "hysteria2://p%40ss@hy.example.com:443?sni=hy.example.com&insecure=1"
    "&obfs=salamander&obfs-password=op#HY2"
)
TUIC = (
    "tuic://%s:pw@tuic.example.com:443?sni=tuic.example.com"
    "&congestion_control=bbr&udp_relay_mode=native&allow_insecure=1#TUIC" % UUID
)
VLESS = (
    "vless://%s@vless.example.com:443?type=tcp&security=tls&sni=vless.example.com#VLESS" % UUID2
)
XHTTP = (
    "vless://%s@xhttp.example.com:443?type=xhttp&security=reality"
    "&sni=xhttp.example.com&fp=firefox&pbk=urG7cl-X5IkihCYFCySLh2vUsocEEbMFbDdAQUUXEXk"
    "&sid=abcd&mode=packet-up&path=%%2Fapi%%2Fclient%%2Fupdate&host=cdn.xhttp.example"
    "&extra=%s#XHTTP" % (UUID, urllib.parse.quote(json.dumps({
        "headers": {"X-Forwarded-For": "203.0.113.1"},
        "noGRPCHeader": False,
        "xPaddingBytes": "100-1000",
        "scMaxEachPostBytes": 1000000,
        "scMinPostsIntervalMs": 30,
        "xmux": {
            "maxConnections": 2,
            "cMaxReuseTimes": 0,
            "hMaxReusableSecs": "1800-3000",
        },
    }, separators=(",", ":"))))
)


class LinkParserTests(unittest.TestCase):
    def test_vless_xhttp(self):
        proxy = nodes.parse_link(XHTTP)["proxy"]
        self.assertEqual(proxy["network"], "xhttp")
        self.assertEqual(proxy["xhttp-opts"]["path"], "/api/client/update")
        self.assertEqual(proxy["xhttp-opts"]["host"], "cdn.xhttp.example")
        self.assertEqual(proxy["xhttp-opts"]["mode"], "packet-up")
        self.assertEqual(proxy["xhttp-opts"]["x-padding-bytes"], "100-1000")
        self.assertEqual(proxy["xhttp-opts"]["sc-max-each-post-bytes"], 1000000)
        self.assertEqual(proxy["xhttp-opts"]["reuse-settings"]["max-connections"], 2)
        self.assertEqual(proxy["alpn"], ["h2"])
        block = nodes.proxies_block([{"proxy": proxy}])
        self.assertIn('    network: "xhttp"\n', block)
        self.assertIn("    xhttp-opts:\n", block)
        self.assertIn('      mode: "packet-up"\n', block)
        self.assertIn("      reuse-settings:\n", block)

    def test_parse_base64_link_list(self):
        body = base64.b64encode((VLESS + "\n" + XHTTP).encode()).decode()
        parsed, errors = nodes.parse_links(body)
        self.assertEqual(errors, [])
        self.assertEqual(len(parsed), 2)
        self.assertEqual(parsed[1]["proxy"]["network"], "xhttp")

    def test_vmess(self):
        proxy = nodes.parse_link(vmess_link())["proxy"]
        self.assertEqual(proxy["type"], "vmess")
        self.assertEqual(proxy["server"], "vmess.example.com")
        self.assertEqual(proxy["port"], 443)
        self.assertEqual(proxy["uuid"], UUID)
        self.assertEqual(proxy["alterId"], 0)
        self.assertEqual(proxy["cipher"], "auto")
        self.assertIs(proxy["tls"], True)
        self.assertEqual(proxy["servername"], "cdn.example.com")
        self.assertEqual(proxy["network"], "ws")
        self.assertEqual(proxy["ws-opts"], {"path": "/ws", "headers": {"Host": "cdn.example.com"}})

    def test_vmess_rejects_bad_json_and_missing_fields(self):
        for link in (
            "vmess://not-base64",
            "vmess://" + base64.b64encode(b"[]").decode(),
            vmess_link(add=""),
            vmess_link(port="0"),
            vmess_link(id="not-a-uuid"),
            vmess_link(net="quic"),
            vmess_link(scy="des"),
            vmess_link(tls="reality"),
            vmess_link(type="http"),
        ):
            with self.subTest(link=link[:30]):
                with self.assertRaises(nodes.NodeError):
                    nodes.parse_link(link)

    def test_trojan_ws(self):
        proxy = nodes.parse_link(TROJAN)["proxy"]
        self.assertEqual(proxy["type"], "trojan")
        self.assertEqual(proxy["password"], "p@ss")
        self.assertEqual(proxy["sni"], "trojan.example.com")
        self.assertIs(proxy["skip-cert-verify"], True)
        self.assertEqual(proxy["network"], "ws")
        self.assertEqual(proxy["ws-opts"], {"path": "/t", "headers": {"Host": "cdn.example.com"}})

    def test_trojan_grpc(self):
        link = "trojan://pw@t.example.com:443?type=grpc&serviceName=svc&sni=t.example.com#T"
        proxy = nodes.parse_link(link)["proxy"]
        self.assertEqual(proxy["grpc-opts"], {"grpc-service-name": "svc"})

    def test_shadowsocks_sip002_and_plain(self):
        proxy = nodes.parse_link(ss_link())["proxy"]
        self.assertEqual(proxy["type"], "ss")
        self.assertEqual(proxy["cipher"], "aes-256-gcm")
        self.assertEqual(proxy["password"], "secret")
        self.assertIs(proxy["udp"], True)

        plain = "ss://aes-128-gcm:p%40ss@ss.example.com:8389#Plain"
        proxy = nodes.parse_link(plain)["proxy"]
        self.assertEqual(proxy["cipher"], "aes-128-gcm")
        self.assertEqual(proxy["password"], "p@ss")

    def test_shadowsocks_legacy(self):
        body = base64.urlsafe_b64encode(
            b"chacha20-ietf-poly1305:pw@legacy.example.com:8388"
        ).decode().rstrip("=")
        proxy = nodes.parse_link("ss://" + body + "#Legacy")["proxy"]
        self.assertEqual(proxy["server"], "legacy.example.com")
        self.assertEqual(proxy["port"], 8388)
        self.assertEqual(proxy["password"], "pw")

    def test_shadowsocks_rejects_plugins(self):
        link = ss_link().replace("#SS", "?plugin=obfs-local#SS")
        with self.assertRaises(nodes.NodeError):
            nodes.parse_link(link)

    def test_hysteria2(self):
        proxy = nodes.parse_link(HY2)["proxy"]
        self.assertEqual(proxy["type"], "hysteria2")
        self.assertEqual(proxy["password"], "p@ss")
        self.assertEqual(proxy["sni"], "hy.example.com")
        self.assertIs(proxy["skip-cert-verify"], True)
        self.assertEqual(proxy["obfs"], "salamander")
        self.assertEqual(proxy["obfs-password"], "op")

    def test_hysteria2_hy2_alias(self):
        proxy = nodes.parse_link(HY2.replace("hysteria2://", "hy2://", 1))["proxy"]
        self.assertEqual(proxy["type"], "hysteria2")

    def test_hysteria2_rejects_bad_obfs(self):
        with self.assertRaises(nodes.NodeError):
            nodes.parse_link(HY2.replace("salamander", "unknown"))
        with self.assertRaises(nodes.NodeError):
            nodes.parse_link(HY2.replace("&obfs-password=op", ""))

    def test_tuic(self):
        proxy = nodes.parse_link(TUIC)["proxy"]
        self.assertEqual(proxy["type"], "tuic")
        self.assertEqual(proxy["uuid"], UUID)
        self.assertEqual(proxy["password"], "pw")
        self.assertEqual(proxy["alpn"], ["h3"])
        self.assertEqual(proxy["congestion-controller"], "bbr")
        self.assertEqual(proxy["udp-relay-mode"], "native")
        self.assertIs(proxy["skip-cert-verify"], True)

    def test_tuic_rejects_bad_credentials(self):
        for link in (
            "tuic://no-colon@t.example.com:443#T",
            "tuic://not-a-uuid:pw@t.example.com:443#T",
            TUIC.replace("congestion_control=bbr", "congestion_control=wat"),
            TUIC.replace("udp_relay_mode=native", "udp_relay_mode=wat"),
        ):
            with self.subTest(link=link[:40]):
                with self.assertRaises(nodes.NodeError):
                    nodes.parse_link(link)

    def test_unknown_scheme(self):
        with self.assertRaises(nodes.NodeError):
            nodes.parse_link("http://example.com")
        with self.assertRaises(nodes.NodeError):
            nodes.parse_link("not a link")
        with self.assertRaises(nodes.NodeError):
            nodes.parse_link("")

    def test_errors_do_not_echo_secrets(self):
        secrets = ["p%40ss", UUID2]
        for link in (TROJAN, TUIC, HY2):
            with self.assertRaises(nodes.NodeError) as ctx:
                nodes.parse_link(link.replace(":443?", ":bad?"))
            for secret in secrets:
                self.assertNotIn(secret, str(ctx.exception))
            self.assertNotIn("://", str(ctx.exception))

    def test_block_renders_all_protocols(self):
        parsed = [
            nodes.parse_link(VLESS),
            nodes.parse_link(vmess_link()),
            nodes.parse_link(TROJAN),
            nodes.parse_link(ss_link()),
            nodes.parse_link(HY2),
            nodes.parse_link(TUIC),
            nodes.parse_link(XHTTP),
        ]
        block = nodes.proxies_block(parsed)
        for expected in (
            "proxies:\n",
            '    type: "vless"\n',
            '    type: "vmess"\n',
            '    type: "trojan"\n',
            '    type: "ss"\n',
            '    type: "hysteria2"\n',
            '    type: "tuic"\n',
            '    alterId: 0\n',
            '    obfs: "salamander"\n',
            '    alpn: ["h3"]\n',
        ):
            self.assertIn(expected, block)

    @unittest.skipUnless(shutil.which("mihomo"), "mihomo is not installed")
    def test_mihomo_accepts_generated_config(self):
        parsed = [
            nodes.parse_link(VLESS),
            nodes.parse_link(vmess_link()),
            nodes.parse_link(TROJAN),
            nodes.parse_link(ss_link()),
            nodes.parse_link(HY2),
            nodes.parse_link(TUIC),
            nodes.parse_link(XHTTP),
        ]
        names = ", ".join(json.dumps(item["name"]) for item in parsed)
        text = (
            "mixed-port: 0\nallow-lan: false\nmode: rule\nlog-level: silent\n"
            + nodes.proxies_block(parsed)
            + "proxy-groups:\n  - name: PROXY\n    type: select\n    proxies: [%s]\n"
            "rules:\n  - MATCH,PROXY\n" % names
        )
        with tempfile.NamedTemporaryFile("w", suffix=".yaml") as handle:
            handle.write(text)
            handle.flush()
            result = subprocess.run(
                ["mihomo", "-t", "-f", handle.name],
                capture_output=True,
                text=True,
                timeout=30,
            )
        self.assertEqual(result.returncode, 0, result.stderr)


class AddByPasteTests(IsolatedCase):
    def setUp(self):
        super().setUp()
        self.env = FakeEnvironment()
        self.patch_environment(self.env)
        self.write_state(modern_state())

    def test_detect_input(self):
        self.assertEqual(profiles.detect_input("https://example.test/sub"), "subscription")
        self.assertEqual(profiles.detect_input(VLESS), "links")
        self.assertEqual(profiles.detect_input("\n".join([VLESS, TROJAN])), "links")
        self.assertEqual(profiles.detect_input("proxies:\n  - name: A\n    type: ss\n"), "yaml")
        self.assertEqual(profiles.detect_input("mixed-port: 7890\n"), "yaml")
        self.assertEqual(profiles.detect_input(""), "empty")
        self.assertEqual(profiles.detect_input("hello"), "unknown")

    def test_auto_add_subscription(self):
        self.patch_fetch((SAMPLE, {}, "https://example.test/sub"))
        result = commands.profile_add_auto("https://example.test/sub")
        self.assertTrue(result["ok"])
        self.assertEqual(result["summary"]["kind"], "subscription")
        self.assertEqual(result["profile"]["kind"], "subscription")
        self.assertIn("SAMPLE", self.read_config())

    def test_auto_add_links(self):
        result = commands.profile_add_auto("\n".join([VLESS, vmess_link(), TROJAN, ss_link(), HY2, TUIC]))
        self.assertTrue(result["ok"])
        self.assertEqual(result["summary"]["kind"], "links")
        self.assertEqual(result["summary"]["added"], 6)
        self.assertEqual(result["profile"]["kind"], "manual")
        self.assertEqual(result["profile"]["node_count"], 6)
        config = self.read_config()
        for proxy_type in ("vless", "vmess", "trojan", "ss", "hysteria2", "tuic"):
            self.assertIn('type: "%s"' % proxy_type, config)

    def test_auto_add_yaml(self):
        result = commands.profile_add_auto(SAMPLE)
        self.assertTrue(result["ok"])
        self.assertEqual(result["summary"]["kind"], "yaml")
        self.assertEqual(result["profile"]["kind"], "local")
        self.assertIn("SAMPLE", self.read_config())

    def test_auto_add_unknown_is_rejected(self):
        with self.assertRaises(commands.CommandFailure):
            commands.profile_add_auto("just some text")

    def test_auto_add_duplicate_links_is_not_an_error(self):
        commands.profile_add_auto(VLESS)
        result = commands.profile_add_auto(VLESS)
        self.assertTrue(result["ok"])
        self.assertEqual(result["summary"]["added"], 0)
        self.assertEqual(result["summary"]["duplicates"], 1)
        self.assertEqual(result["profile"]["node_count"], 1)

    def test_auto_add_links_reports_bad_lines_but_keeps_good_ones(self):
        result = commands.profile_add_auto(VLESS + "\nnot-a-link")
        self.assertTrue(result["ok"])
        self.assertEqual(result["summary"]["added"], 1)
        self.assertEqual(len(result["summary"]["errors"]), 1)


SAMPLE = """\
proxies:
  - name: "SAMPLE"
    type: vless
    server: sample.example
    port: 443
    uuid: 11111111-1111-1111-1111-111111111111
    tls: true
proxy-groups:
  - name: PROXY
    type: select
    proxies: [SAMPLE]
rules:
  - MATCH,PROXY
"""


if __name__ == "__main__":
    unittest.main()
