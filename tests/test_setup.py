import contextlib
import importlib.machinery
import importlib.util
import io
import os
import pwd
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


class TunSetupTests(unittest.TestCase):
    def _load_cli(self):
        loader = importlib.machinery.SourceFileLoader(
            "omahomo_cli_setup_test", str(ROOT / "bin" / "omahomo")
        )
        spec = importlib.util.spec_from_loader(loader.name, loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
        return module

    def test_setup_install_core_installs_package_before_service_setup(self):
        proc = mock.Mock(returncode=0)
        cli = self._load_cli()
        out = io.StringIO()
        with mock.patch.object(cli.manager, "tun_core_bin", side_effect=[False, True]) as core, \
                mock.patch.object(cli.subprocess, "run", return_value=proc) as install, \
                mock.patch.object(cli.commands, "prepare") as prepare, \
                mock.patch.object(cli.os, "execv", side_effect=SystemExit(0)) as execv, \
                contextlib.redirect_stdout(out):
            with self.assertRaises(SystemExit):
                cli.main(["setup", "--install-core"])
        self.assertEqual(core.call_count, 2)
        install.assert_called_once_with(["omarchy", "pkg", "aur", "add", "mihomo-bin"], check=False)
        prepare.assert_called_once_with()
        execv.assert_called_once_with(
            str(ROOT / "bin" / "setup-system"),
            [str(ROOT / "bin" / "setup-system")],
        )
        self.assertIn("installing mihomo-bin", out.getvalue())

    def test_setup_install_core_skips_install_when_core_exists(self):
        cli = self._load_cli()
        with mock.patch.object(cli.manager, "tun_core_bin", return_value=True) as core, \
                mock.patch.object(cli.subprocess, "run") as install, \
                mock.patch.object(cli.commands, "prepare") as prepare, \
                mock.patch.object(cli.os, "execv", side_effect=SystemExit(0)) as execv:
            with self.assertRaises(SystemExit):
                cli.main(["setup", "--install-core"])
        core.assert_called_once_with()
        install.assert_not_called()
        prepare.assert_called_once_with()
        execv.assert_called_once()

    def test_setup_install_core_stops_when_install_fails(self):
        cli = self._load_cli()
        err = io.StringIO()
        with mock.patch.object(cli.manager, "tun_core_bin", return_value=False), \
                mock.patch.object(cli.subprocess, "run", return_value=mock.Mock(returncode=1)), \
                mock.patch.object(cli.commands, "prepare") as prepare, \
                mock.patch.object(cli.os, "execv") as execv, \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = cli.main(["setup", "--install-core"])
        self.assertEqual(code, 1)
        prepare.assert_not_called()
        execv.assert_not_called()
        self.assertIn("mihomo-bin was not installed", err.getvalue())

    def test_setup_install_core_stops_when_installed_core_is_not_usable(self):
        cli = self._load_cli()
        err = io.StringIO()
        with mock.patch.object(cli.manager, "tun_core_bin", side_effect=[False, False]), \
                mock.patch.object(cli.subprocess, "run", return_value=mock.Mock(returncode=0)), \
                mock.patch.object(cli.commands, "prepare") as prepare, \
                mock.patch.object(cli.os, "execv") as execv, \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = cli.main(["setup", "--install-core"])
        self.assertEqual(code, 1)
        prepare.assert_not_called()
        execv.assert_not_called()
        self.assertIn("no root-owned mihomo", err.getvalue())

    def test_plain_setup_does_not_install_packages(self):
        cli = self._load_cli()
        with mock.patch.object(cli.manager, "tun_core_bin", return_value=False), \
                mock.patch.object(cli.subprocess, "run") as install, \
                mock.patch.object(cli.commands, "prepare") as prepare, \
                mock.patch.object(cli.os, "execv", side_effect=SystemExit(0)) as execv:
            with self.assertRaises(SystemExit):
                cli.main(["setup"])
        install.assert_not_called()
        prepare.assert_called_once_with()
        execv.assert_called_once()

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
