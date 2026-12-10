import os
import re
import signal
import subprocess
import time
from pathlib import Path

from . import paths, state
from .api import Api, ApiError
from .util import run, run_ok, tail, which

CAP_NET_ADMIN = 12
CAP_NET_RAW = 13


def mihomo_bin():
    override = os.environ.get("OMAHOMO_MIHOMO", os.environ.get("OMARCHY_VPN_MIHOMO", "")).strip()
    if override and os.access(override, os.X_OK):
        return override
    found = which("mihomo")
    if found:
        return found
    for candidate in ("/usr/bin/mihomo", str(Path.home() / ".local/bin/mihomo")):
        if os.access(candidate, os.X_OK):
            return candidate
    return ""


def username():
    return os.environ.get("USER") or os.environ.get("LOGNAME") or ""


def unit_name():
    return "omarchy-vpn.service"


def unit_exists():
    proc = run(["systemctl", "cat", unit_name()], timeout=5)
    return proc.returncode == 0


def unit_active():
    proc = run(["systemctl", "is-active", unit_name()], timeout=5)
    return (proc.stdout or "").strip() == "active"


def unit_enabled():
    proc = run(["systemctl", "is-enabled", unit_name()], timeout=5)
    return (proc.stdout or "").strip() in ("enabled", "static", "indirect", "alias")


def unit_pid():
    proc = run(["systemctl", "show", "-p", "MainPID", "--value", unit_name()], timeout=5)
    try:
        value = int((proc.stdout or "").strip())
        return value if value > 0 else 0
    except ValueError:
        return 0


def api():
    return Api(paths.socket_file(), state.secret())


def controller_up():
    return api().is_up()


def controller_ready():
    try:
        return bool(api().configs())
    except Exception:
        return False


def _process_alive(pid):
    if not pid:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _kill_process(pid, sig=signal.SIGTERM):
    if not pid:
        return
    try:
        os.kill(pid, sig)
    except OSError:
        pass


def _wait_for(predicate, timeout=8.0, interval=0.15):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return False


def start_process():
    binary = mihomo_bin()
    if not binary:
        raise RuntimeError("mihomo is not installed")
    paths.ensure_dirs()
    state.secret()
    old = state.pid()
    if old and _process_alive(old):
        return old
    log = open(paths.log_file(), "ab", buffering=0)
    try:
        proc = subprocess.Popen(
            [binary, "-d", str(paths.runtime_dir())],
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            close_fds=True,
        )
    finally:
        try:
            log.close()
        except Exception:
            pass
    state.write_pid(proc.pid)
    if not _wait_for(controller_up, timeout=10) or not _wait_for(controller_ready, timeout=10):
        raise RuntimeError("mihomo started but the controller did not answer")
    return proc.pid


def start_systemd():
    if not unit_exists():
        raise RuntimeError("mihomo system service is not configured")
    proc = run(["systemctl", "start", "--no-ask-password", unit_name()], timeout=15)
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout or "systemctl start failed").strip())
    if not _wait_for(controller_up, timeout=10) or not _wait_for(controller_ready, timeout=10):
        raise RuntimeError("mihomo service started but the controller did not answer")
    return unit_pid()


def ensure_running():
    if controller_up():
        if controller_ready():
            return "systemd" if unit_active() else "process"
        _wait_for(controller_ready, timeout=5)
        return "systemd" if unit_active() else "process"
    if unit_exists():
        try:
            start_systemd()
            return "systemd"
        except Exception:
            pass
    start_process()
    return "process"


def stop_process():
    pid = state.pid()
    if pid and _process_alive(pid):
        _kill_process(pid, signal.SIGTERM)
        _wait_for(lambda: not _process_alive(pid), timeout=5)
        if _process_alive(pid):
            _kill_process(pid, signal.SIGKILL)
    state.clear_pid()


def reload_config():
    api_obj = api()
    try:
        api_obj.reload(paths.config_file())
    except ApiError:
        pid = unit_pid() if unit_active() else state.pid()
        if pid:
            _kill_process(pid, signal.SIGHUP)
        else:
            raise
    if not _wait_for(controller_up, timeout=8):
        raise RuntimeError("mihomo did not reload the configuration")


def process_pid():
    pid = unit_pid()
    if pid and _process_alive(pid):
        return pid
    pid = state.pid()
    return pid if _process_alive(pid) else 0


def cap_effective(pid=None):
    pid = pid or process_pid()
    if not pid:
        return False
    try:
        for line in Path("/proc/%d/status" % pid).read_text().splitlines():
            if line.startswith("CapEff:"):
                value = int(line.split(":", 1)[1].strip(), 16)
                return bool(value & (1 << CAP_NET_ADMIN)) and bool(value & (1 << CAP_NET_RAW))
    except (OSError, ValueError):
        return False
    return False


def tun_iface():
    return Path("/sys/class/net/Meta").exists()


def set_mixed_port(port):
    api().patch_configs({"mixed-port": int(port)})


def set_tun(enabled):
    api_obj = api()
    api_obj.patch_configs({"tun": {"enable": bool(enabled)}})
    if enabled:
        if not _wait_for(tun_iface, timeout=8):
            raise RuntimeError("TUN interface did not appear; check capabilities")
    else:
        _wait_for(lambda: not tun_iface(), timeout=8)


def set_rule_mode():
    api().patch_configs({"mode": "rule"})


def select_node(name):
    api().select("PROXY", name)


def group(name):
    proxies = api().proxies().get("proxies", {})
    return proxies.get(name) or {}


def current_node():
    proxy = group("PROXY")
    now = proxy.get("now") or ""
    if now == "AUTO":
        auto = group("AUTO")
        return "AUTO", auto.get("now") or ""
    return now, now


def node_names():
    proxy = group("PROXY")
    names = []
    for name in proxy.get("all", []):
        if name in ("AUTO", "DIRECT", "REJECT", "PASS", "COMPATIBLE"):
            continue
        names.append(name)
    return names


def node_delays():
    proxies = api().proxies().get("proxies", {})
    result = {}
    for name, value in proxies.items():
        if not isinstance(value, dict) or value.get("type") in ("Selector", "URLTest", "Fallback", "LoadBalance"):
            continue
        history = value.get("history") or []
        delay = 0
        for sample in reversed(history):
            try:
                if int(sample.get("delay", 0)) > 0:
                    delay = int(sample["delay"])
                    break
            except (TypeError, ValueError):
                continue
        if delay:
            result[name] = delay
    return result


def test_all():
    api().group_delay("PROXY")
    return node_delays()


def flush_dns():
    run(["resolvectl", "flush-caches"], timeout=5)
    run(["systemd-resolve", "--flush-caches"], timeout=5)


def exit_ip(port, use_proxy=True):
    argv = ["curl", "-fsS", "--max-time", "8"]
    if use_proxy:
        argv += ["--proxy", "socks5h://127.0.0.1:%d" % int(port)]
    argv.append("https://ipinfo.io/ip")
    proc = run(argv, timeout=10)
    value = (proc.stdout or "").strip()
    if proc.returncode == 0 and re.match(r"^[0-9a-fA-F:.]+$", value):
        return value[:64]
    return ""


def log_tail(lines=10):
    try:
        return tail(paths.log_file().read_text(errors="replace"), lines=lines)
    except OSError:
        return ""


def doctor():
    checks = []
    binary = mihomo_bin()
    checks.append({"id": "mihomo", "ok": bool(binary), "detail": binary or "not found"})
    if binary:
        ok, out, err = run_ok([binary, "-v"], timeout=5)
        checks.append({"id": "version", "ok": ok, "detail": (out or err).splitlines()[0] if (out or err) else ""})
    checks.append({"id": "unit", "ok": unit_exists(), "detail": unit_name() if unit_exists() else "not configured"})
    checks.append({"id": "unit_active", "ok": unit_active(), "detail": "active" if unit_active() else "inactive"})
    checks.append({"id": "controller", "ok": controller_up(), "detail": str(paths.socket_file())})
    checks.append({"id": "caps", "ok": cap_effective(), "detail": "CAP_NET_ADMIN/CAP_NET_RAW" if cap_effective() else "missing"})
    checks.append({"id": "tun", "ok": tun_iface(), "detail": "Meta" if tun_iface() else "absent"})
    checks.append({"id": "config", "ok": paths.config_file().exists(), "detail": str(paths.config_file())})
    return {"ok": all(item["ok"] for item in checks if item["id"] in ("mihomo", "controller")), "checks": checks}
