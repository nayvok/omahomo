import io
import os
import pwd
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from support import FakeEnvironment, IsolatedCase, ROOT, modern_state

from omahomo import commands, manager, paths, state, subscription, sysproxy, util


class ProcessIdentityAuditTests(IsolatedCase):
    def test_root_installed_service_core_is_recognised(self):
        runtime = str(paths.runtime_dir())
        with mock.patch.object(manager, "mihomo_bin", return_value="/bin/true"):
            self.assertTrue(manager._looks_like_mihomo([manager.UNIT_CORE, "-d", runtime]))

    def test_pid_identity_uses_the_real_executable_not_argv0(self):
        runtime = str(paths.runtime_dir())
        args = [manager.UNIT_CORE, "-d", runtime]
        with mock.patch.object(manager, "mihomo_bin", return_value="/bin/true"):
            self.assertTrue(manager._looks_like_mihomo(args))
            # This test process can forge argv[0] in a command line, but its
            # /proc/<pid>/exe is Python, not mihomo.
            self.assertFalse(manager._looks_like_mihomo(args, pid=os.getpid()))

    def test_service_pid_is_resolved_when_proc_exe_is_unreadable(self):
        runtime = str(paths.runtime_dir())
        args = [manager.UNIT_CORE, "-d", runtime]
        facts = {"active": True, "enabled": True, "pid": 4321}
        with mock.patch.object(manager, "unit_facts", return_value=facts), \
                mock.patch.object(manager, "_process_alive", return_value=True), \
                mock.patch.object(manager, "_cmdline", return_value=args), \
                mock.patch.object(manager, "_pid_is_mihomo", return_value=False):
            self.assertEqual(manager.process_pid(), 4321)

    def test_capability_check_accepts_a_non_dumpable_service_pid(self):
        runtime = str(paths.runtime_dir())
        args = [manager.UNIT_CORE, "-d", runtime]
        facts = {"active": True, "enabled": True, "pid": 4321}
        with mock.patch.object(manager, "unit_facts", return_value=facts), \
                mock.patch.object(manager, "_process_alive", return_value=True), \
                mock.patch.object(manager, "_cmdline", return_value=args), \
                mock.patch.object(manager, "_pid_is_mihomo", return_value=False), \
                mock.patch.object(Path, "read_text", return_value="CapEff:\t0000000000003000\n"):
            self.assertTrue(manager.cap_effective())

    def test_inactive_or_foreign_service_pid_is_not_the_core(self):
        runtime = str(paths.runtime_dir())
        args = [manager.UNIT_CORE, "-d", runtime]
        with mock.patch.object(manager, "unit_facts", return_value={
            "active": False, "enabled": True, "pid": 4321,
        }), mock.patch.object(manager, "_process_alive", return_value=True), \
                mock.patch.object(manager, "_cmdline", return_value=args):
            self.assertEqual(manager.process_pid(), 0)
        with mock.patch.object(manager, "unit_facts", return_value={
            "active": True, "enabled": True, "pid": 4321,
        }), mock.patch.object(manager, "_process_alive", return_value=True), \
                mock.patch.object(manager, "_cmdline", return_value=[
                    "/tmp/not-mihomo", "-d", runtime,
                ]):
            self.assertEqual(manager.process_pid(), 0)

    def test_reload_signals_the_non_dumpable_service_pid(self):
        api_obj = mock.Mock()
        api_obj.reload.side_effect = manager.ApiError("controller unavailable")
        with mock.patch.object(manager, "api", return_value=api_obj), \
                mock.patch.object(manager, "process_pid", return_value=4321), \
                mock.patch.object(manager, "_kill_process") as kill, \
                mock.patch.object(manager, "_wait_for", return_value=True):
            manager.reload_config()
        kill.assert_called_once_with(4321, signal.SIGHUP)

    def test_start_systemd_refuses_an_outdated_unit(self):
        with mock.patch.object(manager, "unit_exists", return_value=True), \
                mock.patch.object(manager, "unit_outdated", return_value=True), \
                mock.patch.object(manager, "run") as run:
            with self.assertRaisesRegex(RuntimeError, "outdated"):
                manager.start_systemd()
        run.assert_not_called()

    def test_ensure_running_refuses_an_active_outdated_unit(self):
        with mock.patch.object(manager, "controller_up", return_value=True), \
                mock.patch.object(manager, "unit_active", return_value=True), \
                mock.patch.object(manager, "unit_outdated", return_value=True):
            with self.assertRaisesRegex(RuntimeError, "outdated"):
                manager.ensure_running()


class ExitIpProxyAuditTests(IsolatedCase):
    def test_proxy_probe_clears_an_inherited_no_proxy(self):
        proc = mock.Mock(returncode=0, stdout="203.0.113.8\n")
        with mock.patch.object(manager, "run", return_value=proc) as run:
            self.assertEqual(manager.exit_ip(7890, use_proxy=True), "203.0.113.8")
        argv = run.call_args.args[0]
        self.assertIn("--proxy", argv)
        self.assertEqual(argv[argv.index("--noproxy") + 1], "")


class StateLimitAuditTests(IsolatedCase):
    def test_large_state_is_loaded_instead_of_reset(self):
        data = modern_state()
        data["settings"]["port"] = 8123
        data["routing_profiles"] = [
            {
                "id": "route-0123456789ab",
                "name": "Large one",
                "source": "manual",
                "yaml": "x" * (600 * 1024),
            },
            {
                "id": "route-ba9876543210",
                "name": "Large two",
                "source": "manual",
                "yaml": "y" * (600 * 1024),
            },
        ]
        self.write_state(data)
        self.assertGreater(paths.state_file().stat().st_size, 1024 * 1024)

        loaded = state.load()

        self.assertEqual(loaded["settings"]["port"], 8123)
        self.assertEqual(len(loaded["routing_profiles"]), 2)
        self.assertEqual(state.disk_version(), 8)


class SecretFifoAuditTests(IsolatedCase):
    def test_secret_fifo_is_replaced_without_blocking(self):
        paths.ensure_dirs()
        os.mkfifo(paths.secret_file())
        code = (
            "import sys; sys.path.insert(0, %r); "
            "from omahomo import state; print(len(state.secret()))"
        ) % str(ROOT / "lib")
        env = dict(os.environ)
        try:
            proc = subprocess.run(
                [sys.executable, "-B", "-c", code],
                env=env,
                capture_output=True,
                text=True,
                timeout=5,
            )
        except subprocess.TimeoutExpired:
            self.fail("state.secret() blocked on a FIFO at the secret path")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "48")
        self.assertFalse(stat.S_ISFIFO(paths.secret_file().lstat().st_mode))
        self.assertEqual(paths.secret_file().stat().st_mode & 0o777, 0o600)


class RotatedLogRepairTests(IsolatedCase):
    def test_rotated_log_is_tightened(self):
        paths.ensure_dirs()
        rotated = paths.log_file().with_name(paths.log_file().name + ".1")
        rotated.write_text("old log\n")
        rotated.chmod(0o644)

        paths.ensure_dirs()

        self.assertEqual(rotated.stat().st_mode & 0o777, 0o600)


class SubscriptionHardeningTests(IsolatedCase):
    class FakeProxySocket:
        def __init__(self):
            self.sent = b""
            self.closed = False

        def sendall(self, data):
            self.sent += data

        def makefile(self, *args, **kwargs):
            return io.BytesIO(b"HTTP/1.1 200 Connection established\r\n\r\n")

        def settimeout(self, timeout):
            pass

        def setsockopt(self, *args):
            pass

        def close(self):
            self.closed = True

    def test_proxy_connect_sends_a_validated_ip_and_keeps_tls_hostname(self):
        proxy_sock = self.FakeProxySocket()
        tls_sock = object()
        context = mock.Mock()
        context.wrap_socket.return_value = tls_sock
        conn = subscription._CheckedHTTPSConnection("127.0.0.1", 8080, context=context)
        conn.set_tunnel("rebind.example.test", 443)
        addresses = [(socket.AF_INET, socket.SOCK_STREAM, 6, ("93.184.216.34", 443))]
        with mock.patch.object(
            subscription, "_remote_addresses", return_value=addresses
        ) as resolve, mock.patch.object(
            subscription.socket, "create_connection", return_value=proxy_sock
        ) as create:
            conn.connect()

        resolve.assert_called_once_with("rebind.example.test", 443)
        create.assert_called_once()
        self.assertEqual(
            proxy_sock.sent,
            b"CONNECT 93.184.216.34:443 HTTP/1.1\r\nHost: 93.184.216.34:443\r\n\r\n",
        )
        context.wrap_socket.assert_called_once_with(
            proxy_sock, server_hostname="rebind.example.test"
        )
        self.assertIs(conn.sock, tls_sock)
        self.assertEqual(conn._tunnel_host, "rebind.example.test")

    def test_proxy_connect_refuses_a_target_resolving_to_a_local_address(self):
        local = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))]
        conn = subscription._CheckedHTTPSConnection("127.0.0.1", 8080, context=mock.Mock())
        conn.set_tunnel("rebind.example.test", 443)
        with mock.patch.object(
            subscription.socket, "getaddrinfo", return_value=local
        ), mock.patch.object(subscription.socket, "create_connection") as create:
            with self.assertRaisesRegex(subscription.SubscriptionError, "resolves to a local address"):
                conn.connect()
        create.assert_not_called()

    def test_malformed_url_does_not_echo_the_token(self):
        with self.assertRaises(subscription.SubscriptionError) as caught:
            subscription.fetch(
                "https://example.test/path with space?token=SECRET123",
                attempts=1,
                timeout=1,
            )
        self.assertNotIn("SECRET123", str(caught.exception))

    def test_invalid_port_does_not_echo_the_token(self):
        with self.assertRaises(subscription.SubscriptionError) as caught:
            subscription.fetch(
                "https://example.test:bad/?token=SECRET123",
                attempts=1,
                timeout=1,
            )
        self.assertNotIn("SECRET123", str(caught.exception))

    def test_too_long_url_is_rejected(self):
        with self.assertRaisesRegex(subscription.SubscriptionError, "too long"):
            subscription.fetch(
                "https://example.test/" + ("a" * subscription.MAX_URL_LENGTH),
                attempts=1,
                timeout=1,
            )

    def test_hostname_resolving_to_loopback_is_refused(self):
        local = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))]
        with mock.patch.object(subscription.socket, "getaddrinfo", return_value=local), \
                mock.patch.object(subscription.socket, "socket") as sock:
            with self.assertRaisesRegex(subscription.SubscriptionError, "resolves to a local address"):
                subscription.fetch("https://rebind.example.test/sub", attempts=1, timeout=1)
        sock.assert_not_called()

    def test_inherited_proxy_is_ignored_when_the_profile_does_not_use_one(self):
        captured = {}

        class StopOpener:
            def open(self, request, timeout=None):
                raise subscription.SubscriptionError("stop")

        def fake_build(*handlers):
            captured["handlers"] = handlers
            return StopOpener()

        env = {"https_proxy": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9"}
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(subscription.urllib.request, "build_opener", side_effect=fake_build):
            with self.assertRaises(subscription.SubscriptionError):
                subscription.fetch("https://example.test/sub", attempts=1, timeout=1)
        proxies = [
            handler for handler in captured["handlers"]
            if isinstance(handler, subscription.urllib.request.ProxyHandler)
        ]
        self.assertEqual(len(proxies), 1)
        self.assertEqual(proxies[0].proxies, {})


class SysproxyAuditTests(unittest.TestCase):
    def test_disable_reports_failed_gsettings_restore(self):
        with mock.patch.object(sysproxy, "_set", return_value=False), \
                mock.patch.object(sysproxy, "_systemd_unset"), \
                mock.patch.object(sysproxy, "_systemd_set"), \
                mock.patch.object(sysproxy, "_hypr_set"):
            with self.assertRaisesRegex(RuntimeError, "system proxy"):
                sysproxy.disable({"mode": "'none'", "env": {}})


class LocalHostAuditTests(unittest.TestCase):
    def test_shared_and_special_use_ranges_are_local(self):
        for host in (
            "100.64.0.1",
            "100.127.255.254",
            "192.0.2.1",
            "198.18.0.1",
            "169.254.169.254",
            "::ffff:127.0.0.1",
        ):
            self.assertTrue(util.is_local_host(host), host)
        self.assertFalse(util.is_local_host("1.1.1.1"))
        self.assertFalse(util.is_local_host("2606:4700:4700::1111"))


class SetupCoreDirectoryAuditTests(unittest.TestCase):
    def _run(self, core, home, xdg):
        env = dict(os.environ)
        env["OMAHOMO_SETUP_HOME"] = home
        env["OMAHOMO_SETUP_MIHOMO"] = str(core)
        env["XDG_CONFIG_HOME"] = xdg
        return subprocess.run(
            [str(ROOT / "bin" / "setup-system")],
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
        )

    def test_refuses_root_owned_core_in_a_user_writable_directory(self):
        if os.geteuid() == 0:
            self.skipTest("the temporary parent is root-owned in this environment")
        home = pwd.getpwuid(os.geteuid()).pw_dir
        real_stat = shutil.which("stat")
        if not real_stat:
            self.skipTest("no stat binary")
        with tempfile.TemporaryDirectory() as tmp:
            core = Path(tmp) / "mihomo"
            shutil.copy("/bin/true", core)
            core.chmod(0o755)
            resolved = core.resolve()
            fakebin = Path(tmp) / "fakebin"
            fakebin.mkdir()
            fake_stat = fakebin / "stat"
            fake_stat.write_text(
                "#!/bin/sh\n"
                "target=''\n"
                "for arg in \"$@\"; do target=\"$arg\"; done\n"
                "if [ \"$target\" = \"%s\" ]; then\n"
                "  case \"$*\" in\n"
                "    *%%u*) echo 0; exit 0 ;;\n"
                "    *%%a*) echo 755; exit 0 ;;\n"
                "  esac\n"
                "fi\n"
                "exec \"%s\" \"$@\"\n" % (resolved, real_stat)
            )
            fake_stat.chmod(0o755)
            env = dict(os.environ)
            env["OMAHOMO_SETUP_HOME"] = home
            env["OMAHOMO_SETUP_MIHOMO"] = str(core)
            env["PATH"] = str(fakebin) + os.pathsep + env.get("PATH", "")
            proc = subprocess.run(
                [str(ROOT / "bin" / "setup-system")],
                env=env,
                capture_output=True,
                text=True,
                timeout=20,
            )
        self.assertEqual(proc.returncode, 1)
        self.assertIn("locked down by root", proc.stderr)

    def test_polkit_rule_is_scoped_to_the_start_verb(self):
        text = (ROOT / "bin" / "setup-system").read_text()
        self.assertIn('action.lookup("unit") == "$UNIT"', text)
        self.assertIn('action.lookup("verb") == "start"', text)

    def test_package_core_locations_are_searched_before_path(self):
        text = (ROOT / "bin" / "setup-system").read_text()
        self.assertLess(
            text.index("for candidate in /usr/bin/mihomo /usr/local/bin/mihomo"),
            text.index("command -v mihomo"),
        )

    def test_accepts_a_root_owned_core_in_a_root_owned_directory(self):
        core = Path(shutil.which("true") or "/bin/true").resolve()
        info = core.stat()
        if info.st_uid != 0 or (info.st_mode & 0o022):
            self.skipTest("the system true binary is not root-owned and locked down")
        home = pwd.getpwuid(os.geteuid()).pw_dir
        with tempfile.TemporaryDirectory() as tmp:
            proc = self._run(core, home, str(Path(tmp) / "xdg"))
        # It passed the core directory checks and stopped at the missing
        # config; no privileged step is reached.
        self.assertEqual(proc.returncode, 1)
        self.assertIn("VPN config is missing", proc.stderr)


class OutdatedTunUnitAuditTests(IsolatedCase):
    def _outdated_env(self, **kwargs):
        env = FakeEnvironment(mixed_port=7890, **kwargs)
        env.manager.unit_outdated.return_value = True
        env.manager.cap_effective.return_value = True
        self.patch_environment(env)
        return env

    def test_status_does_not_call_an_outdated_unit_tun_capable(self):
        self._outdated_env()
        self.write_state(modern_state(enabled=True))

        result = commands.status()

        self.assertTrue(result["core"]["unit_outdated"])
        self.assertFalse(result["core"]["tun_caps"])
        self.assertFalse(result["core"]["tun_core"])

    def test_status_reports_a_package_installed_core_for_tun(self):
        env = self._outdated_env()
        env.manager.tun_core_bin.return_value = "/usr/bin/mihomo"
        self.write_state(modern_state())

        self.assertTrue(commands.status()["core"]["tun_core"])

    def test_status_keeps_a_current_service_core_when_package_is_gone(self):
        env = FakeEnvironment(mixed_port=7890)
        env.manager.mihomo_bin.return_value = ""
        env.manager.service_core_bin.return_value = manager.UNIT_CORE
        env.manager.unit_outdated.return_value = False
        self.patch_environment(env)
        self.write_state(modern_state())

        result = commands.status()

        self.assertTrue(result["core"]["installed"])
        self.assertFalse(result["core"]["tun_core"])

    def test_core_falls_back_to_the_current_service_copy(self):
        with mock.patch.object(manager, "mihomo_bin", return_value=""), \
                mock.patch.object(manager, "service_core_bin", return_value=manager.UNIT_CORE):
            self.assertEqual(commands._core_bin(), manager.UNIT_CORE)

    def test_toggle_capture_refuses_tun_while_the_unit_is_outdated(self):
        env = self._outdated_env(tun_iface=False, cap=True)
        self.write_state(modern_state(enabled=True))

        with self.assertRaisesRegex(commands.CommandFailure, "service is outdated"):
            commands.toggle_capture("tun")

        self.assertNotIn(("tun", True), env.calls)

    def test_set_capture_refuses_tun_while_the_unit_is_outdated(self):
        env = self._outdated_env(tun_iface=False, cap=True)
        self.write_state(modern_state(enabled=True))

        with self.assertRaisesRegex(commands.CommandFailure, "service is outdated"):
            commands.set_capture("socks,tun")

        self.assertNotIn(("tun", True), env.calls)
        self.assertFalse(state.load()["settings"]["capture"]["tun"])

    def test_apply_capture_refuses_tun_while_the_unit_is_outdated(self):
        env = self._outdated_env(tun_iface=False, cap=True)
        data = modern_state(enabled=True)

        with self.assertRaisesRegex(commands.CommandFailure, "service is outdated"):
            commands._apply_capture(data, {"socks": True, "system": False, "tun": True})

        self.assertNotIn(("tun", True), env.calls)

    def test_failed_capture_rollback_does_not_reenable_tun_on_an_outdated_unit(self):
        env = self._outdated_env(tun_iface=False, cap=True)
        data = modern_state(enabled=True)

        commands._revert_capture(
            data,
            {"socks": True, "system": False, "tun": True},
            None,
        )

        self.assertNotIn(("tun", True), env.calls)

    def test_turning_tun_off_still_works_with_an_outdated_unit(self):
        env = self._outdated_env(tun_iface=True, cap=True)
        data = modern_state(
            capture={"socks": True, "system": False, "tun": True},
            enabled=True,
        )
        data["runtime"]["layers"] = {"socks": True, "system": False, "tun": True}
        self.write_state(data)

        result = commands.set_capture("socks")

        self.assertTrue(result["ok"])
        self.assertIn(("tun", False), env.calls)
        self.assertFalse(result["connection"]["capture"]["tun"])


if __name__ == "__main__":
    unittest.main()
