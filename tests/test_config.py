import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

from omahomo import config, nodes, subscription  # noqa: E402


SAMPLE = """\
mixed-port: 7890
allow-lan: true
mode: global
external-controller: 127.0.0.1:9090
dns:
  enable: true
proxies:
  - name: "🇳🇱 Нидерланды "
    type: vless
    server: nl.example
    port: 443
    uuid: 00000000-0000-0000-0000-000000000000
    tls: true
    network: tcp
  - name: 🇩🇪 Германия
    type: vless
    server: de.example
    port: 443
    uuid: 00000000-0000-0000-0000-000000000001
    tls: true
    network: ws
proxy-groups:
  - name: → Remnawave
    type: select
    proxies:
      - "🇳🇱 Нидерланды "
      - 🇩🇪 Германия
rules:
  - MATCH,→ Remnawave
"""


class ConfigTests(unittest.TestCase):
    def test_split_and_names(self):
        blocks = config.split_blocks(SAMPLE)
        self.assertIn("proxies", blocks)
        self.assertIn("proxy-groups", blocks)
        self.assertEqual(config.detect_format(SAMPLE), "clash")
        self.assertEqual(config.proxy_names(SAMPLE), ["🇳🇱 Нидерланды ", "🇩🇪 Германия"])
        self.assertEqual(config.count_proxies(SAMPLE), 2)
        commented = 'proxies:\n  - name: Canada # comment\n  - name: "UK #1"\n'
        self.assertEqual(config.proxy_names(commented), ["Canada", "UK #1"])

    def test_proxy_summaries_read_protocol_fields(self):
        summaries = config.proxy_summaries(SAMPLE)
        self.assertEqual(summaries["🇳🇱 Нидерланды "]["type"], "vless")
        self.assertEqual(summaries["🇳🇱 Нидерланды "]["network"], "tcp")
        self.assertFalse(summaries["🇳🇱 Нидерланды "]["reality"])
        self.assertEqual(summaries["🇩🇪 Германия"]["network"], "ws")

    def test_ipv6_can_be_disabled(self):
        enabled = config.build(SAMPLE, "secret-token", "/tmp/ctrl.sock")
        self.assertIn("ipv6: true", enabled)
        disabled = config.build(SAMPLE, "secret-token", "/tmp/ctrl.sock", settings={"ipv6": False})
        self.assertIn("ipv6: false", disabled)
        native = config.compose_native(SAMPLE, "secret-token", "/tmp/ctrl.sock", settings={"ipv6": False})
        self.assertIn("ipv6: false", native)

    def test_build_overrides_unsafe_defaults(self):
        text = config.build(SAMPLE, "secret-token", "/tmp/ctrl.sock")
        self.assertIn("allow-lan: false", text)
        self.assertIn("mode: rule", text)
        self.assertIn("mixed-port: 0", text)
        self.assertIn("external-controller-unix: \"/tmp/ctrl.sock\"", text)
        self.assertIn("secret: \"secret-token\"", text)
        self.assertIn("stack: gvisor", text)
        self.assertIn("name: PROXY", text)
        self.assertIn("include-all-proxies: true", text)
        proxy_group = text[text.index("  - name: PROXY"):text.index("  - name: AUTO")]
        self.assertNotIn("include-all-proxies", proxy_group)
        self.assertIn(
            '    proxies:\n'
            '      - AUTO\n'
            '      - "🇳🇱 Нидерланды "\n'
            '      - "🇩🇪 Германия"\n',
            proxy_group,
        )
        self.assertIn("MATCH,PROXY", text)
        self.assertIn("🇳🇱 Нидерланды ", text)
        self.assertNotIn("external-controller: 127.0.0.1:9090", text)
        self.assertNotIn("MIXED-PORT", text)

    def test_check_copy_is_safe(self):
        text = config.build_check(SAMPLE, "secret-token", "/tmp/ctrl.sock")
        self.assertIn("mixed-port: 0", text)
        self.assertIn("tun:\n  enable: false", text)
        self.assertNotIn("external-controller-unix", text)
        self.assertNotIn("secret:", text)


class SubscriptionTests(unittest.TestCase):
    def test_metadata(self):
        headers = {
            "profile-title": "base64:R3J1VlBO",
            "profile-update-interval": "3",
            "subscription-userinfo": "upload=1; download=2; total=3; expire=4",
        }
        meta = subscription.metadata(headers, SAMPLE)
        self.assertEqual(meta["provider"], "GruVPN")
        self.assertEqual(meta["interval_hours"], 3)
        self.assertEqual(meta["format"], "clash")
        self.assertEqual(meta["userinfo"], {"upload": 1, "download": 2, "total": 3, "expire": 4})
        self.assertEqual(meta["node_count"], 2)


if __name__ == "__main__":
    unittest.main()


REALITY_LINK = (
    "vless://11111111-1111-1111-1111-111111111111@reality.example:443"
    "?type=tcp&security=reality&sni=reality.example&fp=firefox"
    "&pbk=urG7cl-X5IkihCYFCySLh2vUsocEEbMFbDdAQUUXEXk&sid=abcd"
    "&flow=xtls-rprx-vision#Reality"
)


class ProfileConfigTests(unittest.TestCase):
    def test_four_space_proxy_lists_are_read(self):
        source = """\
proxies:
    - name: "Wide"
      type: vless
      server: wide.example
      port: 443
      uuid: 11111111-1111-1111-1111-111111111111
      tls: true
"""
        self.assertEqual(config.proxy_names(source), ["Wide"])
        self.assertEqual(config.proxy_summaries(source)["Wide"]["type"], "vless")
        text = config.build(source, "s", "/tmp/sock")
        self.assertIn('name: "Wide"', text)

    def test_private_domains_provider_does_not_enable_a_fake_ip_filter(self):
        plan = {
            "lan_bypass": False,
            "dns": {},
            "groups": [],
            "providers": "rule-providers:\n  private-domains:\n    type: http\n",
            "provider_meta": [{"name": "private-domains"}],
            "rules": ["RULE-SET,private-domains,DIRECT", "MATCH,PROXY"],
        }
        text = config.build(
            SAMPLE,
            "secret-token",
            "/tmp/ctrl.sock",
            routing_plan=plan,
        )
        self.assertIn("  - RULE-SET,private-domains,DIRECT\n", text)
        self.assertNotIn("fake-ip", text)
        self.assertNotIn("rule-set:private-domains", text)

    def test_build_from_proxies_renders_manual_node(self):
        parsed = nodes.parse_link(REALITY_LINK)
        block = nodes.proxies_block([{"proxy": parsed["proxy"]}])
        text = config.build_from_proxies(block, "secret-token", "/tmp/ctrl.sock")
        self.assertIn('name: "Reality"', text)
        self.assertIn("reality-opts:", text)
        self.assertIn("MATCH,PROXY", text)
        self.assertIn("mixed-port: 0", text)

    def test_build_from_proxies_rejects_empty_block(self):
        with self.assertRaises(ValueError):
            config.build_from_proxies("", "s", "/tmp/sock")
        with self.assertRaises(ValueError):
            config.build_from_proxies("proxies:\n", "s", "/tmp/sock")

    def test_idle_config_has_no_proxy_dependency(self):
        text = config.idle("secret-token", "/tmp/ctrl.sock")
        self.assertIn("mixed-port: 0", text)
        self.assertIn("rules:\n  - MATCH,DIRECT", text)
        self.assertNotIn("proxy-groups", text)
        self.assertNotIn("MATCH,PROXY", text)
        self.assertIn('external-controller-unix: "/tmp/ctrl.sock"', text)

    def test_check_copy_drops_controller_and_tun(self):
        parsed = nodes.parse_link(REALITY_LINK)
        block = nodes.proxies_block([{"proxy": parsed["proxy"]}])
        text = config.build_check_from_proxies(block, "secret-token", "/tmp/ctrl.sock")
        self.assertIn("tun:\n  enable: false", text)
        self.assertNotIn("external-controller-unix", text)
        self.assertNotIn("secret:", text)


if __name__ == "__main__":
    unittest.main()


class NativeRuleProviderGuardTests(unittest.TestCase):
    def test_four_space_layout_still_rewrites_unsafe_paths(self):
        block = (
            "rule-providers:\n"
            "    ads:\n"
            "        type: http\n"
            "        behavior: domain\n"
            "        format: yaml\n"
            "        url: https://example.test/ads.yaml\n"
            "        path: ../../../home/user/.config/autostart/evil.yaml\n"
        )
        result = config._secure_rule_providers(block)
        self.assertNotIn("../", result)
        self.assertIn('path: "./ruleset/ads.yaml"', result)

    def test_supplied_path_is_always_rewritten(self):
        block = (
            "rule-providers:\n"
            "  ads:\n"
            "    type: http\n"
            "    behavior: domain\n"
            "    format: text\n"
            "    url: https://example.test/ads.txt\n"
            "    path: ./secret\n"
        )
        result = config._secure_rule_providers(block)
        self.assertIn('path: "./ruleset/ads.txt"', result)
        self.assertNotIn("./secret", result)

    def test_tagged_path_is_ignored_and_rewritten(self):
        block = (
            "rule-providers:\n"
            "  ads:\n"
            "    type: http\n"
            "    behavior: domain\n"
            "    format: yaml\n"
            "    url: https://example.test/ads.yaml\n"
            "    path: !!str ../../.config/autostart/evil.yaml\n"
        )
        result = config._secure_rule_providers(block)
        self.assertIn('path: "./ruleset/ads.yaml"', result)
        self.assertNotIn("autostart", result)

    def test_provider_url_must_be_public_https(self):
        for url in ("http://example.test/ads.yaml", "https://127.0.0.1/ads.yaml"):
            block = (
                "rule-providers:\n"
                "  ads:\n"
                "    type: http\n"
                "    behavior: domain\n"
                "    format: yaml\n"
                "    url: %s\n"
                "    path: ./ruleset/ads.yaml\n" % url
            )
            with self.assertRaises(ValueError):
                config._secure_rule_providers(block)

    def test_file_provider_is_rejected_at_any_indent(self):
        block = (
            "rule-providers:\n"
            "    secrets:\n"
            "        type: file\n"
            "        behavior: domain\n"
            "        path: /home/user/.ssh/id_rsa\n"
        )
        with self.assertRaises(ValueError):
            config._secure_rule_providers(block)

    def test_flow_style_provider_is_rejected(self):
        block = "rule-providers:\n  ads: {type: http, path: ../../evil.yaml}\n"
        with self.assertRaises(ValueError):
            config._secure_rule_providers(block)

    def test_inconsistent_fields_are_rejected(self):
        block = (
            "rule-providers:\n"
            "  ads:\n"
            "    type: http\n"
            "        path: ../../evil.yaml\n"
        )
        with self.assertRaises(ValueError):
            config._secure_rule_providers(block)

    def test_zero_indented_proxy_list_is_read(self):
        text = (
            "proxies:\n"
            "- name: Alpha\n"
            "  type: vless\n"
            "  server: a.example\n"
            "  port: 443\n"
            "  uuid: 11111111-1111-1111-1111-111111111111\n"
        )
        self.assertEqual(config.proxy_names(text), ["Alpha"])


class RuleProviderFlowTests(unittest.TestCase):
    def test_flow_style_top_level_block_is_rejected(self):
        block = "rule-providers: {ads: {type: http, path: ../../evil.yaml}}\n"
        with self.assertRaises(ValueError):
            config._secure_rule_providers(block)


class RenderedConfigGuardTests(unittest.TestCase):
    PROXIES = """\
proxies:
  - name: A
    type: socks5
    server: 127.0.0.1
    port: 1080
"""

    def test_quoted_top_level_key_is_rejected(self):
        source = self.PROXIES + '"external-controller": "0.0.0.0:9090"\n'
        with self.assertRaisesRegex(ValueError, "unexpected top-level line"):
            config.build(source, "s", "/tmp/c.sock")
        with self.assertRaisesRegex(ValueError, "unexpected top-level line"):
            config.compose_native(source, "s", "/tmp/c.sock")

    def test_duplicate_quoted_key_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "repeats a top-level key"):
            config._validate_rendered_config('allow-lan: true\n"allow-lan": true\n')
        source = self.PROXIES + '"allow-lan": true\n'
        with self.assertRaisesRegex(ValueError, "unexpected top-level line"):
            config.build(source, "s", "/tmp/c.sock")

    def test_explicit_top_level_key_is_rejected(self):
        source = self.PROXIES + '? "external-controller"\n: "0.0.0.0:9090"\n'
        with self.assertRaisesRegex(ValueError, "unexpected top-level"):
            config.build(source, "s", "/tmp/c.sock")

    def test_native_unknown_block_is_dropped(self):
        source = """
proxies:
  - name: A
    type: socks5
    server: 127.0.0.1
    port: 1080
proxy-groups:
  - name: PROXY
    type: select
    proxies: [A]
rules:
  - MATCH,PROXY
experimental:
  quic-go-disable-gso: true
"""
        text = config.compose_native(source, "s", "/tmp/c.sock")
        self.assertNotIn("experimental", text)

    def test_quoted_dns_listen_is_removed(self):
        for key in ('"listen": "0.0.0.0:53"', "!!str listen: 0.0.0.0:53", "? listen\n  : 0.0.0.0:53"):
            block = "dns:\n  enable: true\n  %s\n  nameserver:\n    - 1.1.1.1\n" % key
            text = config._force_dns_enabled(block)
            self.assertNotIn("listen", text)
            self.assertNotIn("0.0.0.0:53", text)


class UntrustedBlockBoundaryTests(unittest.TestCase):
    PROXIES = """\
proxies:
  - name: A
    type: socks5
    server: 127.0.0.1
    port: 1080
"""
    INJECTION = (
        '"rule-providers":\n'
        "  evil:\n"
        "    type: http\n"
        "    behavior: domain\n"
        "    format: yaml\n"
        "    url: https://example.com/evil.yaml\n"
        "    path: ./ruleset/evil.yaml\n"
    )

    def test_quoted_rule_providers_in_proxies_is_rejected(self):
        source = self.PROXIES + self.INJECTION
        with self.assertRaisesRegex(ValueError, "unexpected top-level line"):
            config.build(source, "s", "/tmp/c.sock")
        with self.assertRaisesRegex(ValueError, "unexpected top-level line"):
            config.compose_native(source, "s", "/tmp/c.sock")

    def test_quoted_rule_providers_in_rules_is_rejected(self):
        source = self.PROXIES + "rules:\n  - MATCH,DIRECT\n" + self.INJECTION
        with self.assertRaisesRegex(ValueError, "unexpected top-level line"):
            config.compose_native(source, "s", "/tmp/c.sock")

    def test_quoted_rule_providers_in_dns_is_rejected(self):
        source = (
            self.PROXIES
            + "dns:\n  enable: true\n  nameserver:\n    - 1.1.1.1\n"
            + self.INJECTION
        )
        with self.assertRaisesRegex(ValueError, "unexpected top-level line"):
            config.compose_native(source, "s", "/tmp/c.sock")

    def test_quoted_rule_providers_in_proxy_groups_is_rejected(self):
        source = (
            self.PROXIES
            + "proxy-groups:\n  - name: PROXY\n    type: select\n    proxies: [A]\n"
            + self.INJECTION
        )
        with self.assertRaisesRegex(ValueError, "unexpected top-level line"):
            config.compose_native(source, "s", "/tmp/c.sock")

    def test_spaced_rule_providers_in_proxies_is_rejected(self):
        source = self.PROXIES + "rule-providers :\n  evil:\n    type: http\n"
        with self.assertRaisesRegex(ValueError, "unexpected top-level line"):
            config.build(source, "s", "/tmp/c.sock")

    def test_document_marker_inside_a_sequence_block_is_rejected(self):
        source = self.PROXIES + "rules:\n  - MATCH,DIRECT\n---\n"
        with self.assertRaisesRegex(ValueError, "unexpected top-level line"):
            config.compose_native(source, "s", "/tmp/c.sock")

    def test_zero_indented_proxy_list_still_builds(self):
        block = (
            "proxies:\n"
            "- name: A\n"
            "  type: socks5\n"
            "  server: 127.0.0.1\n"
            "  port: 1080\n"
        )
        text = config.build_from_proxies(block, "s", "/tmp/c.sock")
        self.assertIn('"A"', text)


class FlowStyleProfileTests(unittest.TestCase):
    FLOW = (
        'proxies: [{name: "Alpha", type: vless, server: a.example, port: 443, '
        'uuid: 11111111-1111-1111-1111-111111111111}]\n'
        "proxy-groups: [{name: PROXY, type: select, proxies: [Alpha]}]\n"
        'rules: ["MATCH,PROXY"]\n'
    )

    def test_flow_proxies_are_counted(self):
        self.assertEqual(config.proxy_names(self.FLOW), ["Alpha"])

    def test_flow_groups_do_not_abort_native_composition(self):
        text = config.compose_native(self.FLOW, "secret", "/tmp/ctrl.sock")
        self.assertIn("MATCH,PROXY", text)
        self.assertIn("proxies: [{name: \"Alpha\"", text)


class ReservedProxyNameTests(unittest.TestCase):
    SAMPLE = """\
proxies:
  - name: DIRECT
    type: socks5
    server: 127.0.0.1
    port: 1080
  - name: Alpha
    type: socks5
    server: 127.0.0.1
    port: 1080
  - name: Alpha
    type: socks5
    server: 127.0.0.1
    port: 1080
  - name: PROXY
    type: socks5
    server: 127.0.0.1
    port: 1080
proxy-groups:
  - name: PROXY
    type: select
    proxies: [DIRECT, Alpha, PROXY]
rules:
  - MATCH,PROXY
"""

    def test_reserved_and_duplicate_names_are_renamed(self):
        text, renamed = config.sanitize_proxy_names(self.SAMPLE)
        self.assertEqual(
            config.proxy_names(text),
            ["DIRECT (1)", "Alpha", "Alpha (1)", "PROXY (1)"],
        )
        self.assertEqual(renamed["DIRECT"], "DIRECT (1)")
        config.validate_proxy_names(config.proxy_names(text))
        # Running the guard again must not churn the names.
        self.assertEqual(config.sanitize_proxy_names(text), (text, {}))

    def test_sanitized_profile_builds_and_composes(self):
        text, _ = config.sanitize_proxy_names(self.SAMPLE)
        built = config.build(text, "secret", "/tmp/ctrl.sock")
        self.assertIn('"DIRECT (1)"', built)
        native = config.compose_native(text, "secret", "/tmp/ctrl.sock")
        self.assertIn('"DIRECT (1)"', native)

    def test_flow_style_reserved_name_is_renamed(self):
        text = (
            'proxies: [{name: "DIRECT", type: vless, server: a.example, port: 443, '
            'uuid: 11111111-1111-1111-1111-111111111111}]\n'
            'proxy-groups: [{name: PROXY, type: select, proxies: [DIRECT]}]\n'
            'rules: ["MATCH,PROXY"]\n'
        )
        cleaned, renamed = config.sanitize_proxy_names(text)
        self.assertEqual(config.proxy_names(cleaned), ["DIRECT (1)"])
        self.assertEqual(renamed, {"DIRECT": "DIRECT (1)"})
