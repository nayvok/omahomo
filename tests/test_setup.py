import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TunSetupTests(unittest.TestCase):
    def test_service_runs_a_root_owned_core_only(self):
        text = (ROOT / "bin" / "setup-system").read_text()
        self.assertIn('CORE_BIN="$CORE_DIR/mihomo"', text)
        self.assertIn('ExecStart="$CORE_BIN" -d "$RUNTIME_DIR"', text)
        self.assertNotIn("ExecStartPost", text)
        self.assertNotIn("CAP_NET_BIND_SERVICE", text)
        self.assertIn("NoNewPrivileges=true", text)
        self.assertIn('sudo install -o root -g root -m 0755 "$MIHOMO_BIN" "$CORE_BIN"', text)


if __name__ == "__main__":
    unittest.main()
