import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

from omahomo import commands, paths, state  # noqa: E402
from omahomo import util  # noqa: E402

STATE_KEYS = ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME", "HOME")

SAMPLE_SUB = """\
mixed-port: 7890
proxies:
  - name: "Alpha"
    type: vless
    server: alpha.example
    port: 443
    uuid: 11111111-1111-1111-1111-111111111111
    tls: true
  - name: "Beta"
    type: vless
    server: beta.example
    port: 443
    uuid: 22222222-2222-2222-2222-222222222222
    tls: true
proxy-groups:
  - name: PROXY
    type: select
    proxies:
      - Alpha
      - Beta
rules:
  - MATCH,PROXY
"""

SECOND_SUB = """\
mixed-port: 7890
proxies:
  - name: "Gamma"
    type: vless
    server: gamma.example
    port: 443
    uuid: 33333333-3333-3333-3333-333333333333
    tls: true
proxy-groups:
  - name: PROXY
    type: select
    proxies:
      - Gamma
rules:
  - MATCH,PROXY
"""


def legacy_state(mode="socks", version=1, subscription=True):
    data = {
        "version": version,
        "settings": {
            "port": 7890,
            "mode": mode,
            "connect_on_login": False,
            "routing": "legacy:provider",
            "last_node": "AUTO",
        },
        "runtime": {"enabled": False, "mode": mode, "selected": "AUTO", "manager": "process"},
        "sysproxy": None,
        "meta": {"last_error": "", "last_error_at": 0, "exit_ip": "", "exit_ip_at": 0},
    }
    if subscription:
        data["subscription"] = {
            "url": "https://example.test/sub",
            "provider": "TestVPN",
            "format": "clash",
            "interval_hours": 3,
            "userinfo": {"upload": 1, "download": 2, "total": 100, "expire": 1893456000},
            "node_count": 2,
            "sha256": "0" * 64,
            "updated_at": 1700000000,
        }
    return data


def modern_state(capture=None, layers=None, enabled=False, profiles_list=None, active="", extra_settings=None):
    capture = dict(capture or {"socks": True, "system": False, "tun": False})
    layers = dict(layers or capture)
    settings = {
        "port": 7890,
        "capture": capture,
        "mode": state.primary_mode(capture),
        "connect_on_login": False,
        "routing": "builtin:global",
        "last_node": "AUTO",
    }
    if extra_settings:
        settings.update(extra_settings)
    return {
        "version": 8,
        "settings": settings,
        "runtime": {
            "enabled": bool(enabled),
            "layers": layers,
            "mode": state.primary_mode(layers),
            "selected": "AUTO",
            "manager": "process",
            "boot_id": state.boot_id(),
        },
        "profiles": list(profiles_list or []),
        "active_profile": active,
        "routing_profiles": [],
        "routing_builtin": {},
        "sysproxy": None,
        "meta": {"last_error": "", "last_error_at": 0, "exit_ip": "", "exit_ip_at": 0},
    }


class FakeEnvironment:
    def __init__(self, mixed_port=7890, tun_iface=False, cap=True, system_active=False, controller=True):
        self.calls = []
        self.sys_state = {"active": bool(system_active)}
        self.manager = mock.Mock(name="manager")
        self.api = mock.Mock(name="api")
        self.api.configs.return_value = {"mixed-port": mixed_port, "mode": "rule"}
        self.api.version.return_value = {"version": "test"}
        self.api.is_up.return_value = True
        self.api.proxies.return_value = {"proxies": {}}
        self.api.node_delay.return_value = {}
        self.api.dns_query.return_value = {}
        self.api.group_delay.return_value = {}
        self.manager.api.return_value = self.api
        self.manager.controller_up.return_value = bool(controller)
        self.manager.mihomo_bin.return_value = "/bin/true"
        self.manager.service_core_bin.return_value = ""
        self.manager.tun_core_bin.return_value = ""
        self.manager.cap_effective.return_value = bool(cap)
        self.manager.tun_iface.return_value = bool(tun_iface)
        self.manager.ensure_running.return_value = "process"
        self.manager.node_names.return_value = ["Alpha", "Beta"]
        self.manager.current_node.return_value = ("AUTO", "")
        self.manager.groups.return_value = []
        self.manager.group.return_value = {}
        self.manager.proxies_map.return_value = {}
        self.manager.node_delays.return_value = {}
        self.manager.unit_active.return_value = False
        self.manager.unit_exists.return_value = True
        self.manager.unit_enabled.return_value = False
        self.manager.unit_outdated.return_value = False
        self.manager.unit_facts.return_value = {"active": False, "enabled": False, "pid": 0}
        self.manager.unit_name.return_value = "omarchy-vpn.service"
        self.manager.exit_ip.return_value = "203.0.113.9"
        self.manager.test_all.return_value = {"Alpha": 12}
        self.manager.set_mixed_port.side_effect = self._mixed
        self.manager.set_tun.side_effect = self._tun
        self.manager.set_rule_mode.side_effect = lambda: self.calls.append(("rule", None))
        self.manager.select_node.side_effect = lambda name, group="PROXY": self.calls.append(
            ("select", name)
        )
        self.manager.reload_config.side_effect = lambda: self.calls.append(("reload", None))
        self.sysproxy = mock.Mock(name="sysproxy")
        self.sysproxy.state.side_effect = self._sys_state
        self.sysproxy.enable.side_effect = self._sys_enable
        self.sysproxy.disable.side_effect = self._sys_disable

    def _mixed(self, port):
        self.calls.append(("mixed", int(port)))

    def _tun(self, enabled):
        self.calls.append(("tun", bool(enabled)))

    def _sys_state(self, port):
        return {
            "mode": "manual" if self.sys_state["active"] else "none",
            "host": "127.0.0.1" if self.sys_state["active"] else "",
            "port": int(port) if self.sys_state["active"] else 0,
            "active": bool(self.sys_state["active"]),
        }

    def _sys_enable(self, port, previous=None):
        self.sys_state["active"] = True
        self.calls.append(("sysproxy", "on"))
        return {"mode": "'none'"}

    def _sys_disable(self, snap):
        self.sys_state["active"] = False
        self.calls.append(("sysproxy", "off"))

    def names(self):
        return [entry[0] for entry in self.calls]


class IsolatedCase(unittest.TestCase):
    """Every test gets a private XDG tree so no real state is touched."""

    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="omahomo-test-")
        self._saved = {key: os.environ.get(key) for key in STATE_KEYS}
        for key, sub in (("XDG_CONFIG_HOME", "config"), ("XDG_STATE_HOME", "state"), ("XDG_CACHE_HOME", "cache")):
            os.environ[key] = os.path.join(self._tmp, sub)
        os.environ["HOME"] = os.path.join(self._tmp, "home")
        os.makedirs(os.environ["HOME"], exist_ok=True)
        paths.ensure_dirs()
        self.addCleanup(self._cleanup)

    def _cleanup(self):
        shutil.rmtree(self._tmp, ignore_errors=True)
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    # -- state helpers -------------------------------------------------
    def write_state(self, data):
        util.save_json(paths.state_file(), data, 0o600)

    def read_state(self):
        return json.loads(paths.state_file().read_text())

    def write_source(self, text):
        util.atomic_write(paths.source_file(), text, 0o600)

    def write_config(self, text):
        util.atomic_write(paths.config_file(), text, 0o600)

    def read_config(self):
        return paths.config_file().read_text()

    def cache_paths(self):
        return sorted(paths.profiles_dir().glob("*.yaml"))

    def backups(self):
        return sorted(path.name for path in paths.state_file().parent.glob("state.json.v*.bak"))

    # -- mocks ---------------------------------------------------------
    def patch_environment(self, env):
        patcher = mock.patch.object(commands, "manager", env.manager)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch.object(commands, "sysproxy", env.sysproxy)
        patcher.start()
        self.addCleanup(patcher.stop)
        return env

    def patch_fetch(self, *results):
        """Patch ``subscription.fetch``; each result is a (body, headers, url) tuple.

        Returns the mock so a test can replace ``side_effect`` for a second
        phase; mutating the original list would not reset its iterator.
        """
        patcher = mock.patch.object(commands.subscription, "fetch", side_effect=list(results))
        patched = patcher.start()
        self.addCleanup(patcher.stop)
        return patched


def headers_for(provider="TestVPN", interval=3, userinfo="upload=1; download=2; total=100; expire=1893456000"):
    return {
        "profile-title": provider,
        "profile-update-interval": str(interval),
        "subscription-userinfo": userinfo,
    }
