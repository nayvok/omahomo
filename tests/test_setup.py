import os
import pwd
import shutil
import subprocess
import tempfile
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

    def test_refuses_a_group_writable_core(self):
        if os.geteuid() == 0:
            self.skipTest("the source is root-owned in this environment")
        home = pwd.getpwuid(os.geteuid()).pw_dir
        with tempfile.TemporaryDirectory() as tmp:
            core = Path(tmp) / "mihomo"
            shutil.copy("/bin/true", core)
            core.chmod(0o775)
            env = dict(os.environ)
            env["OMAHOMO_SETUP_HOME"] = home
            env["OMAHOMO_SETUP_MIHOMO"] = str(core)
            proc = subprocess.run(
                [str(ROOT / "bin" / "setup-system")],
                env=env,
                capture_output=True,
                text=True,
                timeout=20,
            )
        self.assertEqual(proc.returncode, 1)
        self.assertIn("writable by group", proc.stderr)
        self.assertIn("mihomo-bin", proc.stderr)

    def test_refuses_a_user_owned_core(self):
        if os.geteuid() == 0:
            self.skipTest("the source is root-owned in this environment")
        home = pwd.getpwuid(os.geteuid()).pw_dir
        with tempfile.TemporaryDirectory() as tmp:
            core = Path(tmp) / "mihomo"
            shutil.copy("/bin/true", core)
            core.chmod(0o755)
            env = dict(os.environ)
            env["OMAHOMO_SETUP_HOME"] = home
            env["OMAHOMO_SETUP_MIHOMO"] = str(core)
            proc = subprocess.run(
                [str(ROOT / "bin" / "setup-system")],
                env=env,
                capture_output=True,
                text=True,
                timeout=20,
            )
        self.assertEqual(proc.returncode, 1)
        self.assertIn("not owned by root", proc.stderr)
        self.assertIn("mihomo-bin", proc.stderr)

    def test_uninstall_removes_the_unit_rule_and_core(self):
        text = (ROOT / "bin" / "setup-system").read_text()
        self.assertIn('if [[ "${1:-}" == "--uninstall" ]]', text)
        self.assertIn('sudo systemctl disable --now "$UNIT"', text)
        self.assertIn("/etc/polkit-1/rules.d/50-omarchy-vpn.rules", text)
        self.assertIn('sudo rm -rf -- "$CORE_DIR"', text)
        cli = (ROOT / "bin" / "omahomo").read_text()
        self.assertIn('setup_parser.add_argument("--uninstall"', cli)

    def test_uninstall_refuses_to_remove_a_unit_it_cannot_stop(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fakebin = root / "bin"
            fakebin.mkdir()
            log = root / "sudo.log"

            systemctl = fakebin / "systemctl"
            systemctl.write_text("#!/bin/sh\nexit 0\n")
            systemctl.chmod(0o755)
            sudo = fakebin / "sudo"
            sudo.write_text(
                "#!/bin/sh\n"
                'printf "%s\\n" "$*" >> "$AUDIT_LOG"\n'
                "exit 1\n"
            )
            sudo.chmod(0o755)

            env = dict(os.environ)
            env["PATH"] = str(fakebin) + os.pathsep + env.get("PATH", "/usr/bin:/bin")
            env["AUDIT_LOG"] = str(log)
            proc = subprocess.run(
                [str(ROOT / "bin" / "setup-system"), "--uninstall"],
                env=env,
                capture_output=True,
                text=True,
                timeout=20,
            )
            calls = log.read_text().splitlines() if log.exists() else []

        self.assertEqual(proc.returncode, 1)
        self.assertIn("could not stop and disable", proc.stderr)
        self.assertIn("systemctl disable --now omarchy-vpn.service", calls)
        self.assertFalse(any("rm " in call or "daemon-reload" in call for call in calls))

    def test_running_core_is_stopped_only_after_privileged_files_are_written(self):
        text = (ROOT / "bin" / "setup-system").read_text()
        stop = text.index("# Stop a user-level instance")
        self.assertGreater(stop, text.index("sudo install -d"))
        self.assertLess(stop, text.index("sudo systemctl daemon-reload", stop))


if __name__ == "__main__":
    unittest.main()
