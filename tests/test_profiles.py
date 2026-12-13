import base64
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from support import (
    FakeEnvironment,
    IsolatedCase,
    SECOND_SUB,
    SAMPLE_SUB,
    headers_for,
    legacy_state,
    modern_state,
)

from omahomo import commands, config, paths, profiles, state, subscription

LINK_REALITY = (
    "vless://11111111-1111-1111-1111-111111111111@reality.example:443"
    "?type=tcp&security=reality&sni=reality.example&fp=firefox"
    "&pbk=urG7cl-X5IkihCYFCySLh2vUsocEEbMFbDdAQUUXEXk&sid=abcd"
    "&flow=xtls-rprx-vision#Test%20Reality"
)
LINK_WS = (
    "vless://22222222-2222-2222-2222-222222222222@ws.example:8443"
    "?type=ws&security=tls&sni=ws.example&path=%2Fws&host=cdn.ws.example#Test%20WS"
)
LINK_XHTTP = (
    "vless://33333333-3333-3333-3333-333333333333@xhttp.example:443"
    "?type=xhttp&security=tls&sni=xhttp.example&mode=packet-up"
    "&path=%2Fapi%2Fupdate&host=cdn.xhttp.example#XHTTP"
)


def subscription_profile(name="TestVPN", profile_id="sub-test", node_count=2, last_node="AUTO"):
    return {
        "id": profile_id,
        "kind": "subscription",
        "name": name,
        "url": "https://example.test/%s" % profile_id,
        "provider": name,
        "format": "clash",
        "interval_hours": 3,
        "userinfo": {},
        "node_count": node_count,
        "updated_at": 1700000000,
        "sha256": "0" * 64,
        "last_node": last_node,
    }


class ProfileMigrationTests(IsolatedCase):
    def test_v1_legacy_subscription_becomes_profile(self):
        self.write_state(legacy_state(version=1))
        self.write_source(SAMPLE_SUB)

        result = commands.profile_list()

        self.assertTrue(result["ok"])
        self.assertEqual(len(result["profiles"]), 1)
        profile = result["profiles"][0]
        self.assertEqual(profile["kind"], "subscription")
        self.assertEqual(profile["provider"], "TestVPN")
        self.assertEqual(profile["node_count"], 2)
        self.assertEqual(result["active_profile"], profile["id"])
        self.assertEqual(self.read_state()["version"], 8)
        cache = paths.profile_file(profile["id"]).read_text()
        self.assertIn("Alpha", cache)
        self.assertEqual(self.backups(), ["state.json.v1.bak"])
        # The legacy key survives for a git-revert rollback.
        self.assertIn("subscription", self.read_state())

    def test_migration_is_idempotent(self):
        self.write_state(legacy_state(version=1))
        self.write_source(SAMPLE_SUB)
        commands.profile_list()
        before = paths.state_file().read_bytes()
        commands.profile_list()
        self.assertEqual(before, paths.state_file().read_bytes())

    def test_v2_without_subscription_migrates_to_empty_profiles(self):
        data = legacy_state(version=2, subscription=False)
        data["settings"]["capture"] = {"socks": True, "system": False, "tun": False}
        data["runtime"]["layers"] = {"socks": True, "system": False, "tun": False}
        self.write_state(data)

        result = commands.profile_list()

        self.assertEqual(result["profiles"], [])
        self.assertEqual(self.read_state()["version"], 8)
        self.assertEqual(self.backups(), ["state.json.v2.bak"])

    def test_legacy_source_is_reused_when_cache_is_missing(self):
        self.write_state(legacy_state(version=1))
        self.write_source(SAMPLE_SUB)
        commands.profile_list()
        profile = profiles.active(state.load())
        paths.profile_file(profile["id"]).unlink()
        self.assertIn("Alpha", profiles.source(state.load(), profile))


class ProfileSubscriptionTests(IsolatedCase):
    def test_add_use_and_remove(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        self.write_state(modern_state())
        fetch = self.patch_fetch(
            (SAMPLE_SUB, headers_for("FirstVPN"), "u1"),
            (SECOND_SUB, headers_for("SecondVPN"), "u2"),
        )

        first = commands.profile_add_subscription("https://example.test/one")
        self.assertEqual(len(first["profiles"]), 1)
        first_id = first["profile"]["id"]
        self.assertEqual(first["profile"]["provider"], "FirstVPN")
        self.assertIn("Alpha", self.read_config())
        self.assertTrue(paths.profile_file(first_id).exists())

        second = commands.profile_add_subscription("https://example.test/two")
        second_id = second["profile"]["id"]
        self.assertNotEqual(first_id, second_id)
        self.assertEqual(second["profile"]["provider"], "SecondVPN")
        self.assertIn("Gamma", self.read_config())

        switched = commands.profile_use(first_id)
        self.assertEqual(switched["profile"]["id"], first_id)
        self.assertIn("Alpha", self.read_config())
        self.assertNotIn("Gamma", self.read_config())

        removed = commands.profile_remove(first_id)
        self.assertEqual(removed["profile"]["id"], second_id)
        self.assertIn("Gamma", self.read_config())
        self.assertFalse(paths.profile_file(first_id).exists())

        last = commands.profile_remove(second_id)
        self.assertEqual(last["profiles"], [])
        self.assertEqual(last["profile"], None)
        self.assertFalse(last["connection"]["desired"])
        self.assertIn("MATCH,DIRECT", self.read_config())

    def test_adding_the_same_url_updates_instead_of_duplicating(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        self.write_state(modern_state())
        self.patch_fetch((SAMPLE_SUB, headers_for("One"), "u1"), (SECOND_SUB, headers_for("One"), "u1"))
        first = commands.profile_add_subscription("https://example.test/same")
        second = commands.profile_add_subscription("https://example.test/same")
        self.assertEqual(len(second["profiles"]), 1)
        self.assertEqual(first["profile"]["id"], second["profile"]["id"])
        self.assertEqual(second["profile"]["node_count"], 1)

    def test_link_subscription_keeps_xhttp_servers(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        self.write_state(modern_state())
        body = base64.b64encode((LINK_REALITY + "\n" + LINK_XHTTP).encode()).decode()
        self.patch_fetch(
            (body, headers_for("LinkVPN"), "u1"),
            (body, headers_for("LinkVPN"), "u2"),
        )

        result = commands.profile_add_subscription("https://example.test/links")
        profile = result["profiles"][0]
        self.assertEqual(profile["format"], "links")
        self.assertEqual(profile["node_count"], 2)
        cache = paths.profile_file(profile["id"]).read_text()
        self.assertIn('network: "xhttp"', cache)
        self.assertIn("xhttp-opts:", cache)
        self.assertIn('mode: "packet-up"', cache)
        self.assertIn('network: "xhttp"', self.read_config())

        refreshed = commands.profile_refresh(profile["id"])
        self.assertEqual(refreshed["profiles"][0]["format"], "links")
        self.assertEqual(refreshed["profiles"][0]["node_count"], 2)
        self.assertIn('network: "xhttp"', paths.profile_file(profile["id"]).read_text())

    def test_stdin_keeps_every_line_of_a_multi_link_paste(self):
        helper = Path(__file__).resolve().parents[1] / "bin" / "omahomo"
        proc = subprocess.Popen(
            [sys.executable, str(helper), "profile", "add-auto", "--stdin"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=dict(os.environ),
        )
        try:
            proc.stdin.write(LINK_REALITY + "\n" + LINK_WS + "\n")
            proc.stdin.flush()
            out, err = proc.communicate(timeout=8)
        finally:
            if proc.stdin:
                proc.stdin.close()
        self.assertEqual(proc.returncode, 0, err)
        result = json.loads(out)
        self.assertTrue(result["ok"])
        self.assertEqual(result["profile"]["node_count"], 2)

    def test_custom_profile_name_survives_refresh(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        self.write_state(modern_state())
        self.patch_fetch(
            (SAMPLE_SUB, headers_for("ProviderName"), "u1"),
            (SAMPLE_SUB, headers_for("ProviderName"), "u2"),
        )
        added = commands.profile_add_subscription("https://example.test/name")
        renamed = commands.profile_rename(added["profile"]["id"], "Home VPN")
        self.assertEqual(renamed["profile"]["name"], "Home VPN")
        refreshed = commands.profile_refresh(added["profile"]["id"])
        self.assertEqual(refreshed["profile"]["name"], "Home VPN")

    def test_link_subscription_keeps_supported_nodes_from_a_mixed_list(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        self.write_state(modern_state())
        body = base64.b64encode(
            (LINK_REALITY + "\nssr://unsupported.example:443\n" + LINK_XHTTP).encode()
        ).decode()
        self.patch_fetch((body, headers_for("MixedVPN"), "u1"))
        result = commands.profile_add_subscription("https://example.test/mixed")
        self.assertEqual(result["profile"]["node_count"], 2)
        self.assertTrue(result["summary"]["errors"])
        self.assertIn("unsupported link type", result["summary"]["errors"][0])
        cache = paths.profile_file(result["profile"]["id"]).read_text()
        self.assertIn('network: "xhttp"', cache)

    def test_failed_refresh_keeps_the_last_good_cache(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        self.write_state(modern_state())
        fetch = self.patch_fetch(
            (SAMPLE_SUB, headers_for("One"), "u1"),
            (SECOND_SUB, headers_for("One"), "u2"),
        )
        first = commands.profile_add_subscription("https://example.test/one")
        cache = paths.profile_file(first["profile"]["id"])
        old_body = cache.read_text()
        self.assertIn("Alpha", old_body)

        import unittest.mock as mock

        def reject(*_args, **_kwargs):
            raise ValueError("mihomo rejected the generated config")

        with mock.patch.object(commands.config, "commit_text", side_effect=reject):
            with self.assertRaises(ValueError):
                commands.profile_refresh(first["profile"]["id"])

        self.assertEqual(cache.read_text(), old_body)
        self.assertIn("Alpha", self.read_config())
        self.assertNotIn("Gamma", self.read_config())

    def test_refresh_all_clears_the_cached_exit_ip(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        self.write_state(modern_state())
        fetch = self.patch_fetch(
            (SAMPLE_SUB, headers_for("One"), "u1"),
            (SECOND_SUB, headers_for("One"), "u2"),
        )
        commands.profile_add_subscription("https://example.test/one")
        commands.profile_add_subscription("https://example.test/two")
        data = state.load()
        data["meta"]["exit_ip"] = "203.0.113.9"
        state.save(data)
        fetch.side_effect = [
            (SAMPLE_SUB, headers_for("One"), "u3"),
            (SECOND_SUB, headers_for("One"), "u4"),
        ]
        result = commands.profile_refresh_all()
        self.assertEqual(len(result["summary"]["updated"]), 2)
        self.assertEqual(state.load()["meta"]["exit_ip"], "")

    def test_partial_refresh_all_reports_failures(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        self.write_state(modern_state())
        fetch = self.patch_fetch(
            (SAMPLE_SUB, headers_for("One"), "u1"),
            (SECOND_SUB, headers_for("Two"), "u2"),
        )
        commands.profile_add_subscription("https://example.test/one")
        commands.profile_add_subscription("https://example.test/two")
        fetch.side_effect = [
            (SAMPLE_SUB, headers_for("One"), "u1"),
            subscription.SubscriptionError("boom"),
        ]
        result = commands.profile_refresh_all()
        summary = result["summary"]
        self.assertEqual(len(summary["updated"]), 1)
        self.assertEqual(len(summary["failed"]), 1)
        self.assertIn("boom", summary["failed"][0]["error"])


class ManualProfileTests(IsolatedCase):
    def test_add_nodes_status_and_remove(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        env.manager.node_names.return_value = ["Test Reality", "Test WS"]
        self.write_state(modern_state())

        result = commands.profile_add_links(LINK_REALITY + "\n" + LINK_WS + "\nnot-a-vless-link")
        self.assertEqual(result["summary"]["added"], 2)
        self.assertEqual(len(result["summary"]["errors"]), 1)
        self.assertEqual(result["profile"]["kind"], "manual")
        self.assertEqual(result["profile"]["node_count"], 2)
        self.assertTrue(paths.profile_file("manual").exists())
        self.assertIn("proxies:", self.read_config())
        self.assertIn("Test Reality", self.read_config())
        self.assertEqual(
            [row["name"] for row in result["nodes"]],
            ["AUTO", "Test Reality", "Test WS"],
        )
        self.assertNotIn("section", result["nodes"][1])
        self.assertNotIn(LINK_REALITY, json.dumps(result, ensure_ascii=False))

        one = commands.profile_remove_node("manual", "Test WS")
        self.assertEqual(one["profile"]["node_count"], 1)
        self.assertEqual(one["profile"]["id"], "manual")

        last = commands.profile_remove_node("manual", "Test Reality")
        self.assertEqual(last["profiles"], [])
        self.assertEqual(last["profile"], None)
        self.assertFalse(paths.profile_file("manual").exists())
        self.assertIn("MATCH,DIRECT", self.read_config())

    def test_bad_link_only_is_an_error(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        self.write_state(modern_state())
        with self.assertRaises(commands.CommandFailure):
            commands.profile_add_links("nope")


class SelectionTests(IsolatedCase):
    def test_select_keeps_trailing_space_in_node_name(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        self.write_state(modern_state())
        name = "🇬🇧 Великобритания "
        env.manager.node_names.return_value = [name, "🇵🇱 Польша"]
        env.manager.current_node.return_value = (name, "")

        result = commands.select(name)

        self.assertEqual(result["connection"]["selected"], name)
        self.assertEqual(result["connection"]["selected_kind"], "node")
        self.assertIn(("select", name), env.calls)
        self.assertEqual(state.load()["settings"]["last_node"], name)

    def test_restore_selection_reapplies_saved_node(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        data = modern_state(enabled=True)
        data["settings"]["last_node"] = "Beta"
        data["runtime"]["selected"] = "AUTO"
        self.write_state(data)
        env.manager.node_names.return_value = ["Alpha", "Beta"]
        env.manager.current_node.return_value = ("AUTO", "")

        commands.restore_selection()

        self.assertIn(("select", "Beta"), env.calls)
        saved = state.load()
        self.assertEqual(saved["settings"]["last_node"], "Beta")
        self.assertEqual(saved["runtime"]["selected"], "Beta")

    def test_restore_selection_falls_back_when_node_is_gone(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        data = modern_state(enabled=True)
        data["settings"]["last_node"] = "Gone"
        self.write_state(data)
        env.manager.node_names.return_value = ["Alpha", "Beta"]

        commands.restore_selection()

        self.assertIn(("select", "AUTO"), env.calls)
        self.assertEqual(state.load()["settings"]["last_node"], "AUTO")


class ConfigRenderingTests(IsolatedCase):
    def test_build_from_proxies_and_idle(self):
        text = config.build_from_proxies("proxies:\n  - name: One\n    type: vless\n", "s", "/tmp/sock")
        self.assertIn("name: One", text)
        self.assertIn("MATCH,PROXY", text)
        with self.assertRaises(ValueError):
            config.build_from_proxies("", "s", "/tmp/sock")
        idle = config.idle("s", "/tmp/sock")
        self.assertIn("MATCH,DIRECT", idle)
        self.assertIn("mixed-port: 0", idle)
        self.assertNotIn("proxy-groups", idle)
        self.assertIn("enable: false", config.build_check(SAMPLE_SUB, "s", "/tmp/sock"))

    def test_profile_with_reserved_proxy_name_is_imported(self):
        st = modern_state()
        profile = profiles.add_yaml(
            st,
            """\
proxies:
  - name: DIRECT
    type: socks5
    server: 127.0.0.1
    port: 1080
  - name: Alpha
    type: socks5
    server: 127.0.0.1
    port: 1080
proxy-groups:
  - name: PROXY
    type: select
    proxies: [DIRECT, Alpha]
rules:
  - MATCH,PROXY
""",
            name="Reserved",
        )
        self.assertEqual(profile["node_count"], 2)
        cache = paths.profile_file(profile["id"]).read_text()
        self.assertIn('name: "DIRECT (1)"', cache)
        self.assertIn('name: Alpha', cache)
        rendered = config.build(cache, "secret", "/tmp/ctrl.sock")
        self.assertIn('"DIRECT (1)"', rendered)


class AutoconnectTests(IsolatedCase):
    def test_disabled_skips(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        self.write_state(modern_state())
        result = commands.autoconnect(1)
        self.assertTrue(result["ok"])
        self.assertEqual(result["skipped"], "disabled")

    def test_no_profiles_skips(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        self.write_state(modern_state(extra_settings={"connect_on_login": True}))
        result = commands.autoconnect(1)
        self.assertEqual(result["skipped"], "no-profiles")

    def test_already_connected_skips(self):
        env = FakeEnvironment(mixed_port=7890)
        self.patch_environment(env)
        profile = subscription_profile()
        self.write_state(
            modern_state(
                enabled=True,
                profiles_list=[profile],
                active=profile["id"],
                extra_settings={"connect_on_login": True},
            )
        )
        result = commands.autoconnect(1)
        self.assertEqual(result["skipped"], "connected")

    def test_busy_lock_skips(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        self.write_state(modern_state(extra_settings={"connect_on_login": True}))
        with state.locked():
            result = commands.autoconnect(1)
        self.assertTrue(result["ok"])
        self.assertEqual(result["skipped"], "busy")

    def test_connect_is_called_when_configured(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        profile = subscription_profile()
        self.write_state(
            modern_state(
                profiles_list=[profile],
                active=profile["id"],
                extra_settings={"connect_on_login": True},
            )
        )
        from unittest import mock

        with mock.patch.object(commands, "connect", return_value={"ok": True, "connection": {"enabled": True}}) as connect:
            result = commands.autoconnect(2)
        self.assertTrue(connect.called)
        self.assertTrue(result["ok"])
        self.assertEqual(result["skipped"], "")


if __name__ == "__main__":
    unittest.main()


class SubscriptionIntervalTests(unittest.TestCase):
    def test_interval_falls_back_to_default(self):
        from omahomo import subscription

        for headers, expected in (
            ({}, 6),
            ({"profile-update-interval": "0"}, 6),
            ({"profile-update-interval": "not-a-number"}, 6),
            ({"profile-update-interval": "24"}, 24),
            ({"profile-update-interval": "999"}, 6),
        ):
            with self.subTest(headers=headers):
                meta = subscription.metadata(headers, SAMPLE_SUB)
                self.assertEqual(meta["interval_hours"], expected)


class RefreshNotModifiedTests(IsolatedCase):
    def test_successful_no_change_refresh_clears_a_stale_error(self):
        env = FakeEnvironment()
        self.patch_environment(env)
        data = modern_state(
            profiles_list=[
                {
                    "id": "sub-1",
                    "kind": "subscription",
                    "name": "Test",
                    "provider": "Test",
                    "format": "clash",
                    "url": "https://example.test/sub",
                    "auto_update": False,
                    "interval_hours": 0,
                    "updated_at": 1700000000,
                }
            ],
            active="sub-1",
        )
        data["meta"]["last_error"] = "subscription fetch failed"
        data["meta"]["last_error_at"] = 1700000000
        self.write_state(data)
        self.patch_fetch((None, {}, "https://example.test/sub"))
        result = commands.profile_refresh("sub-1")
        self.assertTrue(result.get("not_modified"))
        self.assertEqual(state.load()["meta"]["last_error"], "")
