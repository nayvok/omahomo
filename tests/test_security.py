import contextlib
import io
import json
import os
import runpy
import shutil
import subprocess
import sys
import time
import unittest
import urllib.request

from support import FakeEnvironment, IsolatedCase, ROOT, modern_state

from omahomo import commands, config, manager, nodes, paths, routing, state, subscription, util


class InputLimitTests(IsolatedCase):
    def test_vless_link_and_parameters_are_bounded(self):
        base = "vless://11111111-1111-1111-1111-111111111111@example.test:443"
        too_long = base + "?type=tcp&sni=" + ("a" * 300)
        with self.assertRaises(nodes.NodeError):
            nodes.parse_link(too_long)
        with self.assertRaises(nodes.NodeError):
            nodes.parse_link(base + "?type=tcp&path=" + ("a" * 3000))
        with self.assertRaises(nodes.NodeError):
            nodes.parse_link(base + "?type=tcp&alpn=" + ",".join(["h2"] * 9))
        with self.assertRaises(nodes.NodeError):
            nodes.parse_link("vless://" + ("a" * 20000) + "@example.test:443")

    def test_vless_link_errors_stay_short_and_do_not_echo_the_link(self):
        link = "vless://11111111-1111-1111-1111-111111111111@example.test:443?type=quic"
        with self.assertRaises(nodes.NodeError) as caught:
            nodes.parse_link(link)
        self.assertNotIn("11111111", str(caught.exception))

    def test_unique_name_stays_within_the_name_limit(self):
        name = "a" * nodes.MAX_NAME
        unique = nodes.unique_name(name, {name})
        self.assertLessEqual(len(unique), nodes.MAX_NAME)
        self.assertTrue(unique.endswith(" 2"))

    def test_proxy_names_reject_bad_sets(self):
        with self.assertRaises(ValueError):
            config.validate_proxy_names(["x"] * (config.MAX_PROXIES + 1))
        with self.assertRaises(ValueError):
            config.validate_proxy_names(["one", "one"])
        with self.assertRaises(ValueError):
            config.validate_proxy_names(["line\nbreak"])
        with self.assertRaises(ValueError):
            config.validate_proxy_names(["x" * (config.MAX_PROXY_NAME + 1)])
        self.assertEqual(config.validate_proxy_names(["Альфа", "Beta 2"]), ["Альфа", "Beta 2"])

    def test_subscription_metadata_rejects_too_many_nodes(self):
        rows = ["proxies:"]
        for index in range(config.MAX_PROXIES + 1):
            rows.append("  - name: node-%d" % index)
            rows.append("    type: vless")
        rows.extend(["rules:", "  - MATCH,DIRECT"])
        body = "\n".join(rows) + "\n"
        with self.assertRaises(subscription.SubscriptionError):
            subscription.metadata({}, body)


class SubscriptionUrlTests(IsolatedCase):
    def test_subscription_url_must_use_https(self):
        with self.assertRaisesRegex(subscription.SubscriptionError, "must be https"):
            subscription.fetch("http://example.test/sub")
        with self.assertRaisesRegex(subscription.SubscriptionError, "must be https"):
            subscription.fetch("ftp://example.test/sub")

    def test_subscription_url_must_not_embed_credentials(self):
        with self.assertRaisesRegex(subscription.SubscriptionError, "credentials"):
            subscription.fetch("https://user:pass@example.test/sub")

    def test_subscription_url_must_not_be_local(self):
        for url in (
            "https://127.0.0.1/sub",
            "https://localhost/sub",
            "https://router.home.arpa/sub",
            "https://x.local/sub",
        ):
            with self.assertRaisesRegex(subscription.SubscriptionError, "local"):
                subscription.fetch(url)


class PrivateReadTests(IsolatedCase):
    def test_private_read_refuses_a_symlink(self):
        paths.ensure_dirs()
        victim = paths.config_root() / "victim.txt"
        victim.write_text("not for the plugin")
        link = paths.config_root() / "state.json"
        link.symlink_to(victim)

        with self.assertRaises(OSError):
            util.read_private_text(link, 1024)
        self.assertEqual(victim.read_text(), "not for the plugin")

    def test_private_read_refuses_a_fifo(self):
        paths.ensure_dirs()
        fifo = paths.config_root() / "fifo.json"
        os.mkfifo(fifo)

        with self.assertRaises(OSError):
            util.read_private_text(fifo, 1024)

    def test_pid_file_refuses_a_symlink_and_a_fifo(self):
        paths.ensure_dirs()
        victim = paths.state_root() / "victim.pid"
        victim.write_text("4242")
        paths.pid_file().symlink_to(victim)
        self.assertEqual(state.pid(), 0)
        self.assertEqual(victim.read_text(), "4242")

        paths.pid_file().unlink()
        os.mkfifo(paths.pid_file())
        self.assertEqual(state.pid(), 0)

    def test_log_tail_refuses_a_symlink_and_a_fifo(self):
        paths.ensure_dirs()
        victim = paths.state_root() / "victim.log"
        victim.write_text("secret\n")
        paths.log_file().symlink_to(victim)
        self.assertEqual(manager.log_tail(), "")
        self.assertEqual(victim.read_text(), "secret\n")

        paths.log_file().unlink()
        os.mkfifo(paths.log_file())
        self.assertEqual(manager.log_tail(), "")


class SubscriptionRedirectTests(IsolatedCase):
    def _redirect(self, newurl):
        handler = subscription._SafeRedirects()
        request = urllib.request.Request("https://example.test/sub")
        return handler.redirect_request(request, None, 302, "Found", {}, newurl)

    def test_redirect_to_https_is_allowed(self):
        request = self._redirect("https://cdn.example.test/profile")
        self.assertEqual(request.full_url, "https://cdn.example.test/profile")

    def test_redirect_to_http_is_rejected_before_the_request(self):
        with self.assertRaisesRegex(subscription.SubscriptionError, "must be https"):
            self._redirect("http://cdn.example.test/profile")

    def test_redirect_to_a_local_address_is_rejected(self):
        for url in ("https://127.0.0.1/x", "https://router.home.arpa/x", "https://x.localhost/x"):
            with self.assertRaisesRegex(subscription.SubscriptionError, "local address"):
                self._redirect(url)

    def test_shell_ipc_does_not_start_or_stop_the_capture(self):
        source = (ROOT / "BarWidget.qml").read_text()
        self.assertNotIn("function connect() { if (root.vpn)", source)
        self.assertNotIn("function disconnect() { if (root.vpn)", source)


class StateModeRepairTests(IsolatedCase):
    def test_older_pervasive_files_are_tightened(self):
        paths.ensure_dirs()
        files = (
            paths.state_file(),
            paths.config_file(),
            paths.check_file(),
            paths.secret_file(),
            paths.profile_file("demo"),
        )
        for path in files:
            path.write_text("x")
            path.chmod(0o644)

        paths.ensure_dirs()

        for path in files:
            self.assertEqual(path.stat().st_mode & 0o777, 0o600, path)

    def test_repair_does_not_follow_a_symlink(self):
        paths.ensure_dirs()
        victim = paths.config_root() / "victim"
        victim.write_text("keep")
        victim.chmod(0o644)
        link = paths.profile_file("linked")
        link.symlink_to(victim)

        paths.ensure_dirs()

        self.assertEqual(victim.stat().st_mode & 0o777, 0o644)
        self.assertTrue(link.is_symlink())

    def test_a_symlinked_state_directory_is_refused(self):
        paths.ensure_dirs()
        victim = paths.config_root() / "victim-dir"
        victim.mkdir()
        victim.chmod(0o755)
        runtime = paths.runtime_dir()
        shutil.rmtree(runtime)
        runtime.symlink_to(victim, target_is_directory=True)

        with self.assertRaises(OSError):
            paths.ensure_dirs()

        self.assertEqual(victim.stat().st_mode & 0o777, 0o755)


class QmlInputBoundTests(unittest.TestCase):
    def test_every_text_field_has_a_length_limit(self):
        source = (ROOT / "BarWidget.qml").read_text()
        inputs = source.count("TextField {") + source.count("TextInput {")
        self.assertGreater(inputs, 0)
        self.assertGreaterEqual(source.count("maximumLength:"), inputs)

    def test_every_text_area_truncates_at_a_limit(self):
        source = (ROOT / "BarWidget.qml").read_text()
        self.assertGreaterEqual(source.count("TextArea {"), 1)
        self.assertGreaterEqual(source.count("if (text.length > "), source.count("TextArea {"))

    def test_homepage_button_opens_only_http_urls(self):
        source = (ROOT / "BarWidget.qml").read_text()
        self.assertIn(r"^https?:\/\//i.test(homepage)", source)
        self.assertIn("Qt.openUrlExternally(homepage)", source)


class OutdatedTunUnitQmlTests(unittest.TestCase):
    def setUp(self):
        self.service = (ROOT / "Service.qml").read_text()

    def test_tun_ready_requires_a_current_service_unit(self):
        self.assertIn(
            "readonly property bool tunReady: !root.tunOutdated && (!!core.tun_caps || !!core.unit_enabled)",
            self.service,
        )

    def test_outdated_service_error_offers_setup_again(self):
        localized = self.service.split("function localizedError(", 1)[1].split(
            "// A persisted error", 1
        )[0]
        describe = self.service.split("function describeError(", 1)[1]
        self.assertIn('value.indexOf("service is outdated")', localized)
        self.assertIn('"vpn.tunOutdated"', localized)
        self.assertIn('value.indexOf("service is outdated")', describe)
        self.assertIn('info("setup", "vpn.setupTun"', describe)
        self.assertIn('"vpn.tunOutdatedHint"', describe)

    def test_setup_offers_package_core_and_applies_requested_tun(self):
        widget = (ROOT / "BarWidget.qml").read_text()
        self.assertIn("readonly property bool tunCoreReady: !!core.tun_core", self.service)
        self.assertIn("pendingTunEnable = true", self.service)
        self.assertIn("root.enablePendingTun()", self.service)
        self.assertIn('["capture", "set", names.join(",")]', self.service)
        self.assertIn('root.t("vpn.setupTunWithCore", "Install mihomo-bin and set up TUN")', widget)
        self.assertIn('root.t("vpn.tunCoreMissingHint"', widget)
        self.assertIn("&& !vpn.tunReady && root.tunRequested", widget)
        self.assertIn('Commons.Util.shellQuote(helper) + " setup --install-core"', self.service)

    def test_setup_card_uses_one_action_and_shows_progress(self):
        widget = (ROOT / "BarWidget.qml").read_text()
        card = widget.split("visible: root.showTunSetup", 1)[1].split(
            "// ---------- Statistics ----------", 1
        )[0]
        self.assertIn("onClicked: if (root.vpn) root.vpn.openSetup()", card)
        self.assertIn('root.t("vpn.settingUpTun", "Setting up TUN…")', card)
        self.assertIn('root.t("vpn.tunSetupRunningHint"', card)
        self.assertNotIn("installCore", card)
        self.assertNotIn("installingCore", card)
        setup_action = widget.split('} else if (key === "main-setup") {', 1)[1].split(
            "}", 1
        )[0]
        self.assertIn("root.vpn.openSetup()", setup_action)
        self.assertNotIn("installCore", setup_action)

    def test_tun_auto_enable_waits_for_caps_and_keeps_intent(self):
        self.assertIn("readonly property bool tunCaps: !!core.tun_caps", self.service)
        self.assertIn("onTunCapsChanged: root.settleTunSetupIfReady()", self.service)
        self.assertIn("if (desired && !tunCaps) return", self.service)
        self.assertIn("if (captureLayers && captureLayers.tun === true)", self.service)
        self.assertIn("pendingTunAction = true", self.service)
        self.assertIn("root.settlePendingTunAction(", self.service)
        self.assertIn("if (setupLaunching) setupWatchdog.restart()", self.service)

    def test_setup_expiry_survives_an_enabled_unit_until_capabilities_arrive(self):
        ready = self.service.split("onTunReadyChanged:", 1)[1].split("readonly property bool running", 1)[0]
        settle = self.service.split("function settleTunSetupIfReady(", 1)[1].split(
            "function settlePendingTunAction", 1
        )[0]
        self.assertIn("if (root.settleTunSetupIfReady()) return", ready)
        self.assertIn("if (tunSetupPrompt || pendingTunEnable) tunSetupPromptTimer.restart()", ready)
        self.assertIn("if (!tunReady || (desired && !tunCaps)) return false", settle)
        self.assertIn("tunSetupPromptTimer.stop()", settle)

    def test_runtime_tun_errors_are_not_hidden_as_resolved(self):
        localized = self.service.split("function localizedError(", 1)[1].split(
            "// A persisted error", 1
        )[0]
        resolved = self.service.split("function errorIsResolved(", 1)[1].split(
            "// Describe an error", 1
        )[0]
        describe = self.service.split("function describeError(", 1)[1]
        self.assertIn('value.indexOf("TUN could not be enabled")', localized)
        self.assertIn('"vpn.tunEnableFailed"', localized)
        self.assertNotIn('value.indexOf("TUN") !== -1', resolved)
        self.assertIn('value.indexOf("TUN needs CAP_NET_ADMIN")', resolved)
        self.assertIn('info("diagnostics", "vpn.doctor"', describe)
        self.assertIn('"vpn.errorTunRuntimeHint"', describe)

    def test_outdated_unit_alone_does_not_show_the_setup_card(self):
        widget = (ROOT / "BarWidget.qml").read_text()
        card = widget.split("readonly property bool showTunSetup:", 1)[1].split(
            "readonly property bool showServers", 1
        )[0]
        self.assertIn("root.tunRequested", card)
        self.assertNotIn("tunOutdated", card)

    def test_diagnostics_render_and_count_warnings(self):
        widget = (ROOT / "BarWidget.qml").read_text()
        self.assertIn('"tun_setup": root.t("vpn.checkTunSetup", "TUN service")', widget)
        self.assertIn('hint === "tun-outdated"', widget)
        self.assertIn("function doctorWarnCount()", widget)
        self.assertIn('root.t("vpn.doctorWarnings", "Warnings: %1")', widget)


class QmlOutputBoundTests(unittest.TestCase):
    def test_no_unbounded_stdio_collector_remains(self):
        for name in ("Service.qml", "BarWidget.qml"):
            source = (ROOT / name).read_text()
            self.assertNotIn("StdioCollector", source, name)
            self.assertIn("component BoundedOutput: SplitParser", source, name)

    def test_bounded_output_resets_and_caps(self):
        for name in ("Service.qml", "BarWidget.qml"):
            source = (ROOT / name).read_text()
            self.assertIn("parser.text = \"\"", source, name)
            self.assertIn("parser.process.signal(9)", source, name)


class BoundedRunTests(unittest.TestCase):
    def test_normal_output_is_returned(self):
        result = util.run([sys.executable, "-c", "print('hello')"], timeout=10)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), "hello")

    def test_oversized_stdout_fails_closed(self):
        with self.assertRaises(util.CommandError) as caught:
            util.run(
                [sys.executable, "-c", "import sys; sys.stdout.write('x' * 2000000)"],
                timeout=15,
            )
        self.assertIn("output exceeded limit", caught.exception.stderr)

    def test_timeout_is_reported(self):
        with self.assertRaises(util.CommandError) as caught:
            util.run([sys.executable, "-c", "import time; time.sleep(5)"], timeout=0.3)
        self.assertIn("timed out", caught.exception.stderr)


class RoutingDecodeTests(IsolatedCase):
    def test_base64_and_share_links_are_rejected(self):
        for value in ("eyJOYW1lIjogIlVSTCBzYWZlIn0=", "incy://routing/add/abc", "happ://routing/add/abc"):
            with self.assertRaises(routing.RoutingError):
                routing.parse_yaml(value)


class ProcessIdentityTests(IsolatedCase):
    def test_only_our_mihomo_process_is_recognised(self):
        runtime = str(paths.runtime_dir())
        binary = "/bin/true"
        old = manager.mihomo_bin
        manager.mihomo_bin = lambda: binary
        self.addCleanup(setattr, manager, "mihomo_bin", old)
        self.assertTrue(manager._looks_like_mihomo([binary, "-d", runtime]))
        self.assertFalse(manager._looks_like_mihomo(["/bin/false", "-d", runtime]))
        self.assertFalse(manager._looks_like_mihomo([binary, "-d", "/tmp/elsewhere"]))
        self.assertFalse(manager._looks_like_mihomo([binary, "--version"]))
        self.assertFalse(manager._looks_like_mihomo([]))


class FailureHandlingTests(IsolatedCase):
    def test_reconcile_error_path_does_not_self_deadlock(self):
        data = modern_state()
        data["runtime"]["enabled"] = True
        self.write_state(data)
        proc = subprocess.run(
            [sys.executable, str(ROOT / "bin" / "omahomo"), "reconcile"],
            env=os.environ.copy(),
            capture_output=True,
            text=True,
            timeout=5,
        )
        self.assertIn("no profiles configured", proc.stdout)
        self.assertNotIn("another omahomo command is running", proc.stdout)

    def test_error_reporting_does_not_wait_for_the_state_lock(self):
        self.write_state(modern_state())
        child = subprocess.Popen(
            [
                sys.executable,
                "-c",
                "import fcntl,sys,time; "
                "f=open(sys.argv[1],'a+'); fcntl.flock(f, fcntl.LOCK_EX); "
                "print('locked', flush=True); time.sleep(5)",
                str(paths.lock_file()),
            ],
            stdout=subprocess.PIPE,
            text=True,
        )
        try:
            self.assertEqual(child.stdout.readline().strip(), "locked")
            started = time.monotonic()
            proc = subprocess.run(
                [sys.executable, str(ROOT / "bin" / "omahomo"), "routing", "show", "route-missing"],
                env=os.environ.copy(),
                capture_output=True,
                text=True,
                timeout=5,
            )
            elapsed = time.monotonic() - started
        finally:
            child.kill()
            child.wait(timeout=5)
            if child.stdout:
                child.stdout.close()
        self.assertLess(elapsed, 3.0)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("unknown routing profile", proc.stdout)

    def test_disconnect_does_not_claim_success_when_proxy_teardown_fails(self):
        env = FakeEnvironment(system_active=True)
        self.patch_environment(env)
        data = modern_state(enabled=True)
        data["sysproxy"] = {"mode": "'none'", "env": {}}
        env.sysproxy.disable.side_effect = RuntimeError("gsettings failed")
        self.write_state(data)
        with self.assertRaises(commands.CommandFailure) as caught:
            commands.disconnect()
        self.assertIn("could not turn off", str(caught.exception))
        self.assertTrue(state.load()["runtime"]["enabled"])
        self.assertIn("gsettings failed", state.load()["meta"]["last_error"])

    def test_reserved_server_names_are_rejected(self):
        with self.assertRaises(ValueError):
            config.validate_proxy_names(["PROXY"])
        with self.assertRaises(ValueError):
            config.validate_proxy_names(["AUTO"])
        with self.assertRaises(ValueError):
            config.validate_proxy_names(["DIRECT"])

    def test_bom_is_not_a_format_error(self):
        body = "\ufeff" + "proxies:\n  - name: One\n    type: vless\nrules:\n  - MATCH,DIRECT\n"
        self.assertEqual(config.detect_format(body), "clash")
        self.assertEqual(config.proxy_names(body), ["One"])

class OutputBoundTests(unittest.TestCase):
    def _emit(self, value):
        module = runpy.run_path(str(ROOT / "bin" / "omahomo"), run_name="omahomo_cli")
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            module["emit"](value)
        return json.loads(buffer.getvalue())

    def test_oversized_helper_response_is_replaced_by_an_error(self):
        payload = self._emit({"ok": True, "yaml": "x" * (5 * 1024 * 1024)})
        self.assertFalse(payload["ok"])
        self.assertIn("too large", payload["error"])

    def test_normal_helper_response_is_unchanged(self):
        payload = self._emit({"ok": True, "port": 7890})
        self.assertEqual(payload, {"ok": True, "port": 7890})
