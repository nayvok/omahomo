import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

from omarchyvpn import config, subscription  # noqa: E402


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
