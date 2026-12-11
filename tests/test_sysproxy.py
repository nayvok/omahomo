import unittest
from unittest import mock

from omahomo import sysproxy


class GSettingsTests(unittest.TestCase):
    def test_single_list_recursively_call_feeds_snapshot(self):
        output = "\n".join(
            [
                "org.gnome.system.proxy mode 'manual'",
                "org.gnome.system.proxy ignore-hosts ['localhost', '10.0.0.0/8']",
                "org.gnome.system.proxy use-same-proxy true",
                "org.gnome.system.proxy.http host '127.0.0.1'",
                "org.gnome.system.proxy.http port 7890",
                "org.gnome.system.proxy.https host '127.0.0.1'",
                "org.gnome.system.proxy.https port 7890",
                "org.gnome.system.proxy.socks host '127.0.0.1'",
                "org.gnome.system.proxy.socks port 7890",
            ]
        )
        proc = mock.Mock(returncode=0, stdout=output)
        with mock.patch.object(sysproxy, "run", return_value=proc) as run:
            state = sysproxy.state(7890)
        self.assertEqual(state["mode"], "manual")
        self.assertEqual(state["host"], "127.0.0.1")
        self.assertEqual(state["port"], 7890)
        self.assertTrue(state["active"])
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args[0][0][:2], ["gsettings", "list-recursively"])

    def test_failed_list_falls_back_to_single_key_reads(self):
        failed = mock.Mock(returncode=1, stdout="")
        values = {
            "mode": mock.Mock(returncode=0, stdout="'none'\n"),
            "host": mock.Mock(returncode=0, stdout="''\n"),
            "port": mock.Mock(returncode=0, stdout="8080\n"),
        }

        def fake_run(argv, timeout=5):
            if argv[1:3] == ["list-recursively", "org.gnome.system.proxy"]:
                return failed
            return values[argv[-1]]

        with mock.patch.object(sysproxy, "run", side_effect=fake_run):
            state = sysproxy.state(7890)
        self.assertEqual(state["mode"], "none")
        self.assertFalse(state["active"])


if __name__ == "__main__":
    unittest.main()
