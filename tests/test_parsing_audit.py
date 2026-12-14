import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

from omahomo import config, dns, routing  # noqa: E402


PROXIES = """\
proxies:
  - name: A
    type: vless
    server: a.example
    port: 443
    uuid: 11111111-1111-1111-1111-111111111111
"""


class NativeDnsYamlTests(unittest.TestCase):
    """A profile DNS block must not hide its listen key behind YAML syntax."""

    def _source(self, extra):
        return (
            PROXIES
            + "dns:\n"
            + "  enable: true\n"
            + "  nameserver:\n"
            + "    - https://dns.example/dns-query\n"
            + extra
            + "rules:\n"
            + "  - MATCH,PROXY\n"
        )

    def test_merge_key_variants_are_not_used_as_profile_dns(self):
        variants = [
            "  fallback-filter: &f\n    listen: 0.0.0.0:53\n  <<: *f\n",
            "  fallback-filter: &f\n    listen: 0.0.0.0:53\n  << : *f\n",
            "  fallback-filter: &f\n    listen: 0.0.0.0:53\n  \"<<\" : *f\n",
            "  fallback-filter: &f\n    listen: 0.0.0.0:53\n  &m <<:\n    *f\n",
        ]
        for extra in variants:
            with self.subTest(extra=extra):
                source = self._source(extra)
                block = config.dns_block(source)
                self.assertFalse(dns.usable_block(block))
                self.assertEqual(config._force_dns_enabled(block), "")
                text = config.compose_native(
                    source,
                    "secret",
                    "/tmp/ctrl.sock",
                    settings={"dns": {"mode": "auto"}},
                )
                self.assertNotIn("0.0.0.0:53", text)
                self.assertNotIn("dns.example", text)
                self.assertIn("https://1.1.1.1/dns-query", text)

    def test_quoted_key_yaml_escape_cannot_hide_listen(self):
        source = self._source('  "\\x6cisten": 0.0.0.0:53\n')
        block = config.dns_block(source)
        self.assertFalse(dns.usable_block(block))
        self.assertEqual(config._force_dns_enabled(block), "")
        text = config.compose_native(
            source,
            "secret",
            "/tmp/ctrl.sock",
            settings={"dns": {"mode": "auto"}},
        )
        self.assertNotIn("0.0.0.0:53", text)
        self.assertNotIn("dns.example", text)
        self.assertIn("https://1.1.1.1/dns-query", text)

    def test_plain_profile_dns_without_merge_is_still_used(self):
        source = self._source("")
        text = config.compose_native(
            source,
            "secret",
            "/tmp/ctrl.sock",
            settings={"dns": {"mode": "auto"}},
        )
        self.assertIn("https://dns.example/dns-query", text)
        self.assertNotIn("listen:", text)

    def test_native_rule_provider_url_cannot_hide_a_local_host_behind_yaml_escape(self):
        block = (
            "rule-providers:\n"
            "  ads:\n"
            "    type: http\n"
            "    behavior: domain\n"
            "    format: yaml\n"
            "    url: \"https://\\x6cocalhost/ads.yaml\"\n"
            "    path: ./ruleset/ads.yaml\n"
        )
        with self.assertRaises(ValueError):
            config._secure_rule_providers(block)


class RoutingUnsafeYamlTests(unittest.TestCase):
    def _group(self, body):
        return (
            "proxy-groups:\n"
            "  - name: G\n"
            + body
            + "rules:\n"
            "  - MATCH,G\n"
        )

    def test_url_hidden_behind_quoted_explicit_or_spaced_key_is_rejected(self):
        bodies = [
            '    type: url-test\n    include-all: true\n    "url": "http://127.0.0.1:8080/health"\n',
            "    type: url-test\n    include-all: true\n    'url': 'http://127.0.0.1:8080/health'\n",
            "    type: url-test\n    include-all: true\n    ? url\n    : http://127.0.0.1:8080/health\n",
            "    type: url-test\n    include-all: true\n    url : http://127.0.0.1:8080/health\n",
            "    type: url-test\n    include-all: true\n    url:\n      http://127.0.0.1:8080/health\n",
            "    type: url-test\n    include-all: true\n    x:\n      &anchor value\n",
            "    type: url-test\n    include-all: true\n    x:\n      &evil\n      url: http://127.0.0.1:8080/health\n    << :\n      *evil\n",
            "    type: |-\n      select\n    proxies: [DIRECT]\n",
        ]
        for body in bodies:
            with self.subTest(body=body):
                with self.assertRaises(routing.RoutingError):
                    routing.parse_yaml(self._group(body))

    def test_mixed_flow_group_entry_is_rejected(self):
        text = (
            "proxy-groups:\n"
            "  - name: G\n"
            "    type: select\n"
            "    proxies: [PROXY]\n"
            "  - {name: E, type: url-test, include-all: true, "
            'url: "http://127.0.0.1:8080/health"}\n'
            "rules:\n"
            "  - MATCH,G\n"
        )
        with self.assertRaisesRegex(routing.RoutingError, "mix flow and block"):
            routing.parse_yaml(text)

    def test_yaml_escape_in_group_url_is_rejected(self):
        text = self._group(
            '    type: url-test\n    url: "https://\\x6cocalhost/health"\n'
            "    proxies: [DIRECT]\n"
        )
        with self.assertRaisesRegex(routing.RoutingError, "unsupported characters"):
            routing.parse_yaml(text)
        with self.assertRaisesRegex(routing.RoutingError, "unsupported characters"):
            routing._https_url("https://\\x6cocalhost/health")

    def test_flow_style_profile_with_quoted_keys_is_still_accepted(self):
        parsed = routing.parse_yaml(
            'proxy-groups: [{"name": "G", "type": "select", "proxies": ["PROXY"]}]\n'
            'rules: ["MATCH,G"]\n'
        )
        self.assertEqual(parsed["group_meta"][0]["name"], "G")

    def test_public_https_group_url_is_still_accepted(self):
        parsed = routing.parse_yaml(
            self._group(
                "    type: url-test\n"
                '    url: "https://example.test/health"\n'
                "    interval: 300\n"
                "    proxies: [DIRECT]\n"
            )
        )
        self.assertEqual(parsed["group_meta"][0]["url"], "https://example.test/health")

    def test_flow_provider_name_cannot_inject_yaml_lines(self):
        text = (
            '{"rule-providers": {"bad\\nrules:\\n  - MATCH,DIRECT": '
            '{"type": "http", "behavior": "domain", "format": "mrs", '
            '"url": "https://example.test/a.mrs"}}, '
            '"rules": ["MATCH,PROXY"]}'
        )
        with self.assertRaises(routing.RoutingError):
            routing.parse_yaml(text)

    def test_hidden_rule_provider_entry_is_rejected_at_parse_time(self):
        text = (
            "rule-providers:\n"
            "  good:\n"
            "    type: http\n"
            "    behavior: domain\n"
            "    format: yaml\n"
            "    url: https://example.test/good.yaml\n"
            "    path: ./ruleset/good.yaml\n"
            "  bad.name:\n"
            "      type: http\n"
            "      behavior: domain\n"
            "      format: yaml\n"
            "      url: http://127.0.0.1:8080/bad.yaml\n"
            "      path: ./ruleset/bad.yaml\n"
            "rules:\n"
            "  - MATCH,PROXY\n"
        )
        with self.assertRaisesRegex(routing.RoutingError, "invalid entry"):
            routing.parse_yaml(text)

    def test_implicit_match_cannot_be_silently_truncated(self):
        rules = "".join("  - DOMAIN-SUFFIX,n%d.test,DIRECT\n" % i for i in range(routing.MAX_RULES))
        with self.assertRaisesRegex(routing.RoutingError, "too many rules"):
            routing.parse_yaml("rules:\n" + rules)
        # One fewer rule still fits together with the generated MATCH.
        rules = "".join("  - DOMAIN-SUFFIX,n%d.test,DIRECT\n" % i for i in range(routing.MAX_RULES - 1))
        parsed = routing.parse_yaml("rules:\n" + rules)
        self.assertEqual(parsed["rules"][-1], "MATCH,PROXY")
        self.assertEqual(len(parsed["rules"]), routing.MAX_RULES)


if __name__ == "__main__":
    unittest.main()
