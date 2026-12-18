import unittest
from unittest import mock
from pathlib import Path
import shutil
import tempfile

from support import IsolatedCase

from omahomo import manager, paths


class LogTests(IsolatedCase):
    def test_oversized_log_is_rotated(self):
        paths.log_file().write_text("x" * (manager.LOG_LIMIT + 1))
        manager._rotate_log()
        self.assertFalse(paths.log_file().exists())
        self.assertTrue(paths.log_file().with_name("mihomo.log.1").exists())

    def test_log_tail_reads_only_the_end(self):
        lines = ["line %d" % index for index in range(5000)]
        paths.log_file().write_text("\n".join(lines) + "\n")
        tail = manager.log_tail(lines=2)
        self.assertEqual(tail.strip().splitlines(), ["line 4998", "line 4999"])


class EnsureRunningTests(IsolatedCase):
    def test_slow_systemd_unit_does_not_start_a_second_core(self):
        with mock.patch.object(manager, "controller_up", return_value=False), \
                mock.patch.object(manager, "unit_exists", return_value=True), \
                mock.patch.object(manager, "start_systemd", side_effect=RuntimeError("slow")), \
                mock.patch.object(manager, "unit_active", return_value=True), \
                mock.patch.object(manager, "start_process") as start:
            with self.assertRaises(RuntimeError):
                manager.ensure_running()
        start.assert_not_called()

    def test_inactive_unit_falls_back_to_a_process(self):
        with mock.patch.object(manager, "controller_up", return_value=False), \
                mock.patch.object(manager, "unit_exists", return_value=True), \
                mock.patch.object(manager, "start_systemd", side_effect=RuntimeError("no polkit")), \
                mock.patch.object(manager, "unit_active", return_value=False), \
                mock.patch.object(manager, "unit_pid", return_value=0), \
                mock.patch.object(manager, "start_process", return_value=123) as start:
            self.assertEqual(manager.ensure_running(), "process")
        start.assert_called_once()


class TunCoreTests(unittest.TestCase):
    def test_root_owned_package_binary_is_accepted(self):
        path = Path(shutil.which("true") or "/usr/bin/true").resolve()
        info = path.stat()
        if info.st_uid != 0 or info.st_mode & 0o022:
            self.skipTest("the system true binary is not root-owned and locked down")
        self.assertTrue(manager._root_locked_binary(str(path)))

    def test_user_owned_binary_is_not_a_tun_core(self):
        with tempfile.TemporaryDirectory() as tmp:
            core = Path(tmp) / "mihomo"
            core.write_text("#!/bin/sh\n")
            core.chmod(0o755)
            self.assertFalse(manager._root_locked_binary(str(core)))

    def test_missing_or_non_executable_binary_is_rejected(self):
        self.assertFalse(manager._root_locked_binary("/nonexistent/mihomo"))

    def test_tun_core_prefers_package_locations(self):
        with mock.patch.object(
            manager, "TUN_CORE_CANDIDATES", ("/usr/bin/mihomo", "/usr/local/bin/mihomo")
        ), mock.patch.object(
            manager.os.path, "exists", return_value=True
        ), mock.patch.object(
            manager.os, "access", return_value=True
        ), mock.patch.object(
            manager, "_root_locked_binary", return_value=True
        ), mock.patch.object(
            manager, "which", return_value="/usr/bin/mihomo"
        ):
            self.assertEqual(manager.tun_core_bin(), "/usr/bin/mihomo")

    def test_tun_core_does_not_fall_through_an_unsafe_first_candidate(self):
        with mock.patch.object(
            manager, "TUN_CORE_CANDIDATES", ("/usr/bin/mihomo", "/usr/local/bin/mihomo")
        ), mock.patch.object(
            manager.os.path, "exists", return_value=True
        ), mock.patch.object(
            manager.os, "access", return_value=True
        ), mock.patch.object(
            manager,
            "_root_locked_binary",
            side_effect=lambda path: path == "/usr/local/bin/mihomo",
        ):
            self.assertEqual(manager.tun_core_bin(), "")

    def test_tun_core_falls_back_to_path(self):
        with mock.patch.object(manager, "TUN_CORE_CANDIDATES", ()), mock.patch.object(
            manager, "which", return_value="/opt/mihomo/mihomo"
        ), mock.patch.object(manager, "_root_locked_binary", return_value=True):
            self.assertEqual(manager.tun_core_bin(), "/opt/mihomo/mihomo")


class ServiceCoreTests(unittest.TestCase):
    def test_current_service_core_is_usable_without_a_package_binary(self):
        with mock.patch.object(
            manager, "_root_locked_binary", side_effect=lambda path: path == manager.UNIT_CORE
        ) as locked, mock.patch.object(
            manager, "unit_exists", return_value=True
        ), mock.patch.object(
            manager, "unit_outdated", return_value=False
        ):
            self.assertEqual(manager.service_core_bin(), manager.UNIT_CORE)
        locked.assert_called_once_with(manager.UNIT_CORE)

    def test_outdated_or_missing_service_is_not_a_core(self):
        for exists, outdated in ((False, False), (True, True)):
            with mock.patch.object(
                manager, "_root_locked_binary", return_value=True
            ), mock.patch.object(
                manager, "unit_exists", return_value=exists
            ), mock.patch.object(
                manager, "unit_outdated", return_value=outdated
            ):
                self.assertEqual(manager.service_core_bin(), "")

    def test_unlocked_service_core_is_rejected(self):
        with mock.patch.object(
            manager, "_root_locked_binary", return_value=False
        ), mock.patch.object(
            manager, "unit_exists", return_value=True
        ) as exists:
            self.assertEqual(manager.service_core_bin(), "")
        exists.assert_not_called()


NEW_UNIT = """[Service]
User=nayvok
UMask=0077
CapabilityBoundingSet=CAP_NET_ADMIN CAP_NET_RAW
AmbientCapabilities=CAP_NET_ADMIN CAP_NET_RAW
NoNewPrivileges=true
ExecStart="/usr/local/lib/omahomo/mihomo" -d /home/nayvok/.config/omarchy-vpn/mihomo
"""

OLD_UNIT = """[Service]
User=nayvok
ExecStart=/home/nayvok/.local/bin/mihomo -d /home/nayvok/.config/omarchy-vpn/mihomo
ExecStartPost=-/home/nayvok/.config/omarchy/plugins/x/bin/wait-and-reconcile
CapabilityBoundingSet=CAP_NET_ADMIN CAP_NET_RAW CAP_NET_BIND_SERVICE
"""


class UnitOutdatedTests(unittest.TestCase):
    def test_new_unit_is_current(self):
        self.assertFalse(manager.unit_outdated(NEW_UNIT))

    def test_old_unit_is_flagged(self):
        self.assertTrue(manager.unit_outdated(OLD_UNIT))

    def test_missing_hardening_is_flagged(self):
        for line in ("UMask=0077", "NoNewPrivileges=true"):
            broken = NEW_UNIT.replace(line + "\n", "")
            self.assertTrue(manager.unit_outdated(broken), line)
        self.assertTrue(manager.unit_outdated(NEW_UNIT.replace(
            "CapabilityBoundingSet=CAP_NET_ADMIN CAP_NET_RAW",
            "CapabilityBoundingSet=CAP_NET_ADMIN CAP_NET_RAW CAP_NET_BIND_SERVICE",
        )))

    def test_no_unit_is_not_outdated(self):
        self.assertFalse(manager.unit_outdated(""))


class ExitIpTests(IsolatedCase):
    def test_direct_probe_ignores_proxy_environment(self):
        proc = mock.Mock(returncode=0, stdout="203.0.113.7\n")
        with mock.patch.object(manager, "run", return_value=proc) as run:
            self.assertEqual(manager.exit_ip(7890, use_proxy=False), "203.0.113.7")
        argv = run.call_args.args[0]
        self.assertIn("--noproxy", argv)
        self.assertNotIn("--proxy", argv)
        self.assertEqual(argv[1], "-q")
        self.assertIn("--max-filesize", argv)
        self.assertEqual(argv[argv.index("--proto") + 1], "=https")
        self.assertEqual(argv[-1], "https://ipinfo.io/ip")

    def test_proxy_probe_uses_the_local_listener(self):
        proc = mock.Mock(returncode=0, stdout="203.0.113.8\n")
        with mock.patch.object(manager, "run", return_value=proc) as run:
            manager.exit_ip(7890, use_proxy=True)
        argv = run.call_args.args[0]
        self.assertIn("socks5h://127.0.0.1:7890", argv)


if __name__ == "__main__":
    unittest.main()
