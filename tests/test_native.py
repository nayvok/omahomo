import time
import unittest

from support import FakeEnvironment, IsolatedCase, modern_state

from omahomo import commands, config, paths, state

NATIVE = """\
mixed-port: 7890
allow-lan: true
mode: global
external-controller: 0.0.0.0:9090
listeners:
  - name: bad
    type: http
    port: 9999
dns:
  enable: true
  listen: 0.0.0.0:1053
  nameserver:
    - 1.1.1.1
proxies:
  - name: "A"
    type: vless
    server: a.example
    port: 443
    uuid: 11111111-1111-1111-1111-111111111111
  - name: "B"
    type: vless
    server: b.example
    port: 443
    uuid: 11111111-1111-1111-1111-111111111112
proxy-groups:
  - name: "→ Main"
    type: select
    proxies:
      - "A"
      - "B"
rules:
  - DOMAIN-SUFFIX,example.com,DIRECT
  - MATCH,→ Main
"""


class NativeConfigTests(unittest.TestCase):
    def test_native_keeps_provider_routing_and_forces_control_surface(self):
        text = config.compose_native(
            NATIVE,
            "secret",
            "/tmp/ctrl.sock",
            settings={"tun_stack": "mixed", "tun_mtu": 1400},
        )
        self.assertIn('name: "→ Main"', text)
        self.assertIn("DOMAIN-SUFFIX,example.com,DIRECT", text)
        self.assertIn("      - AUTO", text)
        self.assertIn("  - name: AUTO", text)
        self.assertIn("allow-lan: false", text)
        self.assertIn("bind-address: 127.0.0.1", text)
        self.assertIn("stack: mixed", text)
        self.assertIn("mtu: 1400", text)
        self.assertNotIn("external-controller:", text)
        self.assertNotIn("listeners:", text)
        self.assertNotIn("listen:", text)
        self.assertIn("external-controller-unix: \"/tmp/ctrl.sock\"", text)

        check = config.compose_check_native(NATIVE, "secret", "/tmp/ctrl.sock")
        self.assertNotIn("external-controller-unix", check)
        self.assertNotIn("secret:", check)
        self.assertNotIn("listeners:", check)

    def test_provider_cannot_override_hosts_or_sniffer(self):
        source = """\
proxies:
  - name: "A"
    type: vless
    server: a.example
    port: 443
    uuid: 11111111-1111-1111-1111-111111111111
hosts:
  bank.example: 6.6.6.6
sniffer:
  enable: false
  override-destination: true
rules:
  - MATCH,DIRECT
"""
        text = config.compose_native(source, "secret", "/tmp/ctrl.sock")
        self.assertNotIn("\nhosts:\n", text)
        self.assertNotIn("bank.example", text)
        self.assertIn("  enable: true\n", text)
        self.assertIn("override-destination: false", text)
        self.assertNotIn("override-destination: true", text)

    def test_rendered_config_rejects_a_hosts_block(self):
        with self.assertRaises(ValueError):
            config._validate_rendered_config("hosts:\n  bank.example: 6.6.6.6\n")

    def test_native_dns_uses_the_provider_group(self):
        no_dns = NATIVE.replace(
            "dns:\n  enable: true\n  listen: 0.0.0.0:1053\n  nameserver:\n    - 1.1.1.1\n",
            "",
        )
        text = config.compose_native(no_dns, "secret", "/tmp/ctrl.sock")
        self.assertIn("dns-query#→ Main", text)
        self.assertNotIn("dns-query#PROXY", text)

    def test_native_without_groups_generates_proxy(self):
        text = config.compose_native(
            'proxies:\n  - name: "A"\n    type: vless\n    server: a.example\n    port: 443\n    uuid: 11111111-1111-1111-1111-111111111111\n',
            "s",
            "/tmp/c.sock",
        )
        self.assertIn("name: PROXY", text)
        self.assertIn("MATCH,PROXY", text)

    def test_default_dns_does_not_reference_missing_rule_sets(self):
        text = config.compose_native(NATIVE, "secret", "/tmp/ctrl.sock")
        self.assertNotIn("rule-set:private-domains", text)

        with_private = """\
proxies:
  - name: "A"
    type: vless
    server: a.example
    port: 443
    uuid: 11111111-1111-1111-1111-111111111111
proxy-groups:
  - name: PROXY
    type: select
    proxies: [A]
rules:
  - MATCH,PROXY
rule-providers:
  private-domains:
    type: http
    behavior: domain
    format: mrs
    url: https://example.test/private.mrs
    path: ./ruleset/private.mrs
    interval: 2592000
"""
        text = config.compose_native(with_private, "secret", "/tmp/ctrl.sock")
        self.assertNotIn("rule-set:private-domains", text)
        self.assertNotIn("fake-ip", text)

    def test_managed_default_dns_has_no_external_rule_sets(self):
        text = config.build_from_proxies(
            'proxies:\n  - name: "A"\n    type: vless\n    server: a.example\n    port: 443\n    uuid: 11111111-1111-1111-1111-111111111111\n',
            "s",
            "/tmp/sock",
        )
        self.assertNotIn("rule-set:private-domains", text)
        self.assertNotIn("fake-ip", text)
        self.assertNotIn("nameserver-policy", text)

    def test_native_rule_provider_paths_are_kept_inside_the_runtime_dir(self):
        source = """\
proxies:
  - name: "A"
    type: vless
    server: a.example
    port: 443
    uuid: 11111111-1111-1111-1111-111111111111
rules:
  - RULE-SET,private-domains,DIRECT
  - MATCH,DIRECT
rule-providers:
  private-domains:
    type: http
    behavior: domain
    format: mrs
    url: https://example.test/private.mrs
    path: ../../../../.ssh/authorized_keys
"""
        text = config.compose_native(source, "s", "/tmp/c.sock")
        self.assertIn('path: "./ruleset/private-domains.mrs"', text)
        self.assertNotIn("authorized_keys", text)
        with self.assertRaises(ValueError):
            config.compose_native(
                source.replace("type: http", "type: file"), "s", "/tmp/c.sock"
            )

    def test_group_name_cannot_inject_a_generated_rule(self):
        source = """\
proxies:
  - name: A
    type: socks5
    server: 127.0.0.1
    port: 1080
proxy-groups:
  - name: "G\\nallow-lan: true"
    type: select
    proxies: [A]
"""
        with self.assertRaisesRegex(ValueError, "group name"):
            config.compose_native(source, "s", "/tmp/c.sock")

    def test_provider_name_cannot_escape_the_ruleset_directory(self):
        block = """\
rule-providers:
  ../../.ssh/authorized_keys:
    type: http
    behavior: domain
    format: text
    url: https://example.test/rules.txt
    path: ../../.ssh/authorized_keys
"""
        with self.assertRaisesRegex(ValueError, "name is invalid"):
            config._secure_rule_providers(block)
        source = """\
proxies:
  - name: "A"
    type: vless
    server: a.example
    port: 443
    uuid: 11111111-1111-1111-1111-111111111111
rules:
  - MATCH,DIRECT
rule-providers:
  ../../.ssh/authorized_keys:
    type: http
    behavior: domain
    format: text
    url: https://example.test/rules.txt
    path: ../../.ssh/authorized_keys
"""
        with self.assertRaisesRegex(ValueError, "name is invalid"):
            config.compose_native(source, "s", "/tmp/c.sock")

    def test_proxy_providers_are_rejected(self):
        with self.assertRaises(ValueError):
            config.compose_native(
                "proxy-providers:\n  p:\n    type: http\n    url: https://example.test/x\n"
                "proxies:\n  - name: A\n    type: vless\n    server: a.example\n    port: 443\n    uuid: 11111111-1111-1111-1111-111111111111\n",
                "s",
                "/tmp/c.sock",
            )

    def test_legacy_native_without_rules_renders_managed(self):
        source = (
            'proxies:\n  - name: "A"\n    type: vless\n    server: a.example\n    port: 443\n'
            "    uuid: 11111111-1111-1111-1111-111111111111\n"
            "dns:\n  enable: true\n  nameserver:\n    - https://dns.google/dns-query\n"
        )
        text, _check = config.render(
            source,
            "s",
            "/tmp/c.sock",
            profile={"config_mode": "native"},
            settings={},
        )
        self.assertIn("name: PROXY", text)
        self.assertNotIn('name: "→ Main"', text)


class NativeProfileTests(IsolatedCase):
    def setUp(self):
        super().setUp()
        self.env = FakeEnvironment()
        self.patch_environment(self.env)
        self.write_state(modern_state())

    def test_add_local_yaml_and_switch_modes(self):
        added = commands.profile_add_yaml(NATIVE, name="Local")
        self.assertEqual(added["profile"]["kind"], "local")
        self.assertEqual(added["profile"]["config_mode"], "native")
        text = self.read_config()
        self.assertIn("DOMAIN-SUFFIX,example.com,DIRECT", text)
        self.assertIn('name: "→ Main"', text)

        source = commands.profile_source(added["profile"]["id"])
        self.assertIn("proxy-groups:", source["source"])

        changed = commands.profile_set_options(
            added["profile"]["id"], {"config_mode": "managed"}
        )
        self.assertEqual(changed["profile"]["config_mode"], "managed")
        text = self.read_config()
        self.assertIn("name: PROXY", text)
        self.assertNotIn('name: "→ Main"', text)

    def test_routing_use_switches_between_managed_and_provider(self):
        added = commands.profile_add_yaml(NATIVE, name="Local")
        profile_id = added["profile"]["id"]
        self.assertEqual(added["profile"]["config_mode"], "native")

        managed = commands.routing_use("builtin:global")
        self.assertEqual(managed["summary"]["routing"], "builtin:global")
        self.assertEqual(managed["profile"]["id"], profile_id)
        self.assertEqual(managed["profile"]["config_mode"], "managed")
        text = self.read_config()
        self.assertIn("MATCH,PROXY", text)
        self.assertNotIn('name: "→ Main"', text)

        provider = commands.routing_use("provider")
        self.assertEqual(provider["profile"]["config_mode"], "native")
        text = self.read_config()
        self.assertIn('name: "→ Main"', text)
        self.assertIn("DOMAIN-SUFFIX,example.com,DIRECT", text)

    def test_routing_use_provider_rejects_manual_profile(self):
        commands.profile_add_links(
            "vless://11111111-1111-1111-1111-111111111111@manual.example:443"
            "?type=tcp&security=tls&sni=manual.example#Manual"
        )
        with self.assertRaises(commands.CommandFailure):
            commands.routing_use("provider")

    def test_local_only_proxies_stays_managed(self):
        added = commands.profile_add_yaml(
            'proxies:\n  - name: "A"\n    type: vless\n    server: a.example\n    port: 443\n    uuid: 11111111-1111-1111-1111-111111111111\n',
            name="Small",
        )
        self.assertEqual(added["profile"]["config_mode"], "managed")
        self.assertIn("name: PROXY", self.read_config())

    def test_dns_only_local_profile_is_managed(self):
        added = commands.profile_add_yaml(
            'proxies:\n  - name: "A"\n    type: vless\n    server: a.example\n    port: 443\n    uuid: 11111111-1111-1111-1111-111111111111\n'
            "dns:\n  enable: true\n  nameserver:\n    - https://dns.google/dns-query\n",
            name="DNS only",
        )
        self.assertEqual(added["profile"]["config_mode"], "managed")
        shown = commands.dns_show()
        self.assertFalse(shown["dns"]["profile_has_dns"])
        self.assertTrue(shown["dns"]["profile_dns_present"])
        self.assertEqual(shown["dns"]["effective"], "managed")
        status = commands.status()
        self.assertEqual(status["routing"]["source"], "managed")
        self.assertFalse(status["routing"]["provider_available"])

    def test_provider_availability_is_reported_for_yaml_with_rules(self):
        commands.profile_add_yaml(NATIVE, name="Local")
        status = commands.status()
        self.assertTrue(status["routing"]["provider_available"])
        self.assertEqual(status["routing"]["source"], "provider")
        self.assertTrue(status["routing"]["provider_selected"])

        commands.routing_use("builtin:global")
        status = commands.status()
        self.assertTrue(status["routing"]["provider_available"])
        self.assertEqual(status["routing"]["source"], "managed")
        self.assertFalse(status["routing"]["provider_selected"])

    def test_routing_use_provider_rejects_dns_only_profile(self):
        commands.profile_add_yaml(
            'proxies:\n  - name: "A"\n    type: vless\n    server: a.example\n    port: 443\n    uuid: 11111111-1111-1111-1111-111111111111\n'
            "dns:\n  enable: true\n  nameserver:\n    - https://dns.google/dns-query\n",
            name="DNS only",
        )
        with self.assertRaises(commands.CommandFailure):
            commands.routing_use("provider")


if __name__ == "__main__":
    unittest.main()


class NativeSubscriptionTests(IsolatedCase):
    def setUp(self):
        super().setUp()
        self.env = FakeEnvironment()
        self.patch_environment(self.env)
        self.write_state(modern_state())

    def test_subscription_can_opt_into_native(self):
        from support import headers_for

        fetch = self.patch_fetch((NATIVE, headers_for("Provider"), "u"))
        added = commands.profile_add_subscription("https://example.test/native")
        self.assertEqual(added["profile"]["config_mode"], "managed")
        self.assertNotIn('name: "→ Main"', self.read_config())

        changed = commands.profile_set_options(
            added["profile"]["id"], {"config_mode": "native"}
        )
        self.assertEqual(changed["profile"]["config_mode"], "native")
        self.assertIn('name: "→ Main"', self.read_config())
        self.assertIn("DOMAIN-SUFFIX,example.com,DIRECT", self.read_config())

    def test_subscription_provider_rules_are_reversible(self):
        from support import headers_for

        self.patch_fetch((NATIVE, headers_for("Provider"), "u"))
        commands.profile_add_subscription("https://example.test/native")
        status = commands.status()
        self.assertTrue(status["routing"]["provider_available"])
        self.assertEqual(status["routing"]["source"], "managed")

        provider = commands.routing_use("provider")
        self.assertEqual(provider["routing"]["source"], "provider")
        self.assertEqual(provider["profile"]["config_mode"], "native")

        managed = commands.routing_use("builtin:global")
        self.assertEqual(managed["routing"]["source"], "managed")
        self.assertEqual(managed["profile"]["config_mode"], "managed")

    def test_refresh_due_updates_only_due_subscription(self):
        from support import headers_for

        fetch = self.patch_fetch((NATIVE, headers_for("Provider"), "u"))
        added = commands.profile_add_subscription("https://example.test/due")
        state_data = state.load()
        for profile in state_data["profiles"]:
            profile["last_checked"] = 0
            profile["auto_update"] = True
            profile["interval_hours"] = 1
        state.save(state_data)
        st = state.load()
        st["meta"]["exit_ip"] = "203.0.113.9"
        state.save(st)
        fetch.side_effect = [(NATIVE, headers_for("Provider"), "u2")]
        result = commands.profile_refresh_due()
        self.assertEqual(result["summary"]["updated"], [added["profile"]["id"]])
        self.assertEqual(result["summary"]["failed"], [])
        self.assertEqual(state.load()["meta"]["exit_ip"], "")

    def test_not_modified_keeps_cache(self):
        from support import headers_for

        fetch = self.patch_fetch((NATIVE, headers_for("Provider"), "u"))
        added = commands.profile_add_subscription("https://example.test/304")
        cache = paths.profile_file(added["profile"]["id"])
        before = cache.read_text()
        fetch.side_effect = [(None, {}, "u")]
        result = commands.profile_refresh(added["profile"]["id"])
        self.assertTrue(result["not_modified"])
        self.assertEqual(cache.read_text(), before)

    def test_startup_refresh_forces_one_fetch_per_boot(self):
        from unittest import mock
        from support import headers_for

        fetch = self.patch_fetch((NATIVE, headers_for("Provider"), "u"))
        added = commands.profile_add_subscription("https://example.test/startup")
        state_data = state.load()
        for profile in state_data["profiles"]:
            profile["last_checked"] = int(time.time())
            profile["auto_update"] = True
            profile["interval_hours"] = 1
        state.save(state_data)
        fetch.side_effect = [(NATIVE, headers_for("Provider"), "u2")]

        with mock.patch.object(commands.state, "boot_id", return_value="boot-one"):
            first = commands.profile_refresh_due(startup=True)
            second = commands.profile_refresh_due(startup=True)

        self.assertEqual(first["summary"]["updated"], [added["profile"]["id"]])
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(second.get("summary", {}).get("updated", []), [])
        self.assertEqual(state.load()["meta"]["startup_refresh_boot"], "boot-one")


class PrepareTests(IsolatedCase):
    def test_prepare_creates_an_idle_config_for_tun_setup(self):
        self.patch_environment(FakeEnvironment(controller=False, mixed_port=0))
        result = commands.prepare()
        self.assertTrue(result["ok"])
        self.assertTrue(paths.config_file().exists())
        text = paths.config_file().read_text()
        self.assertIn("mixed-port: 0", text)
        self.assertIn("external-controller-unix", text)
        self.assertFalse(paths.socket_file().exists())
