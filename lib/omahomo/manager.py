import os
import re
import signal
import stat
import subprocess
import time
from pathlib import Path

from . import paths, state
from .api import Api, ApiError
from .util import CommandError, run, tail, which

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


TUN_CORE_CANDIDATES = ("/usr/bin/mihomo", "/usr/local/bin/mihomo")


def _root_locked_binary(path):
    """Whether setup-system would accept this path as the TUN core.

    Mirrors the checks in ``bin/setup-system``: the resolved file and every
    parent directory must be owned by root and not writable by group or
    others. Kept here only to tell the panel whether to offer the
    package-manager install before setup; setup itself remains authoritative.
    """
    try:
        resolved = os.path.realpath(path)
        info = os.stat(resolved)
        if not stat.S_ISREG(info.st_mode) or not os.access(resolved, os.X_OK):
            return False
        if info.st_uid != 0 or (info.st_mode & 0o022):
            return False
        directory = os.path.dirname(resolved)
        while True:
            parent = os.stat(directory)
            if parent.st_uid != 0 or (parent.st_mode & 0o022):
                return False
            if directory == "/":
                return True
            directory = os.path.dirname(directory)
    except OSError:
        return False


def tun_core_bin():
    """A root-owned mihomo that setup-system could copy for the TUN service.

    Selection mirrors setup-system: the first executable package location (or
    the PATH result) is authoritative; if that file is not root-owned and
    locked down, setup refuses it instead of falling through to another core.
    """
    for candidate in TUN_CORE_CANDIDATES:
        if os.path.exists(candidate) and os.access(candidate, os.X_OK):
            return candidate if _root_locked_binary(candidate) else ""
    found = which("mihomo")
    if found and _root_locked_binary(found):
        return found
    return ""


def service_core_bin():
    """Root-owned core used by an existing, current TUN service.

    Setup copies the package core to ``UNIT_CORE`` so the service keeps
    working if the package is later removed. Trust that copy only while the
    installed unit exists and is current; re-running setup still needs a
    package-owned source binary from ``tun_core_bin()``.
    """
    if not _root_locked_binary(UNIT_CORE):
        return ""
    if not unit_exists() or unit_outdated():
        return ""
    return UNIT_CORE


def username():
    return os.environ.get("USER") or os.environ.get("LOGNAME") or ""


def unit_name():
    return "omarchy-vpn.service"


UNIT_CORE = "/usr/local/lib/omahomo/mihomo"
UNIT_OUTDATED_ERROR = "mihomo system service is outdated; run the TUN setup again"
_unit_cache = (0.0, False)


def unit_text():
    proc = run(["systemctl", "cat", unit_name()], timeout=5)
    return (proc.stdout or "") if proc.returncode == 0 else ""


def unit_outdated(text=None):
    """Whether the installed unit still has the old, wider setup.

    Releases before 1.8.3 ran a user-writable core with an extra capability
    and a post-start script. An upgrade that only replaces the plugin leaves
    that unit in place until the user runs setup again, so surface it.
    """
    global _unit_cache
    if text is None:
        now = time.monotonic()
        if now - _unit_cache[0] < 30:
            return _unit_cache[1]
    body = unit_text() if text is None else str(text)
    lines = [line.strip() for line in body.splitlines()]
    outdated = False
    if lines:
        exec_lines = [line for line in lines if line.startswith("ExecStart=")]
        if not exec_lines or UNIT_CORE not in exec_lines[0]:
            outdated = True
        if any(line.startswith("ExecStartPost=") for line in lines):
            outdated = True
        if not any(line == "NoNewPrivileges=true" for line in lines):
            outdated = True
        if not any(line == "UMask=0077" for line in lines):
            outdated = True
        caps = [line for line in lines if line.startswith("CapabilityBoundingSet=")]
        if not caps or "CAP_NET_BIND_SERVICE" in caps[0]:
            outdated = True
    if text is None:
        _unit_cache = (time.monotonic(), outdated)
    return outdated


def unit_exists():
    proc = run(["systemctl", "cat", unit_name()], timeout=5)
    return proc.returncode == 0


def unit_active():
    proc = run(["systemctl", "is-active", unit_name()], timeout=5)
    return (proc.stdout or "").strip() == "active"


def unit_enabled():
    proc = run(["systemctl", "is-enabled", unit_name()], timeout=5)
    return (proc.stdout or "").strip() in ("enabled", "static", "indirect", "alias")


def unit_facts():
    """Read active state, unit-file state and MainPID in one systemctl call.

    A status poll used to spawn three ``systemctl`` processes for these values
    plus another for the PID. One ``show`` is enough and keeps the five-second
    refresh inexpensive on multi-monitor setups.
    """
    result = {"active": False, "enabled": False, "pid": 0}
    proc = run(
        ["systemctl", "show", "-p", "ActiveState,UnitFileState,MainPID", unit_name()],
        timeout=5,
    )
    if proc.returncode != 0:
        return result
    for line in (proc.stdout or "").splitlines():
        key, _, value = line.partition("=")
        value = value.strip()
        if key == "ActiveState":
            result["active"] = value == "active"
        elif key == "UnitFileState":
            result["enabled"] = value in ("enabled", "static", "indirect", "alias")
        elif key == "MainPID":
            try:
                number = int(value)
            except ValueError:
                number = 0
            result["pid"] = number if number > 0 else 0
    return result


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
        os.kill(int(pid), 0)
        return True
    except (OSError, OverflowError, ValueError):
        return False


def _cmdline(pid):
    try:
        raw = Path("/proc/%d/cmdline" % int(pid)).read_bytes()
    except (OSError, ValueError, TypeError):
        return []
    return [part.decode("utf-8", "replace") for part in raw.split(b"\0") if part]


def _mihomo_executables():
    """Absolute paths this helper may have started mihomo from.

    The user-level core comes from ``mihomo_bin()``; the systemd unit runs the
    root-owned copy at ``UNIT_CORE``. Both are legitimate instances of this
    plugin, and a process check that only knows the first one makes
    ``process_pid()``/``cap_effective()`` fail in TUN mode.
    """
    binaries = {os.path.realpath(UNIT_CORE)}
    binary = mihomo_bin()
    if binary:
        binaries.add(os.path.realpath(binary))
    return binaries


def _looks_like_mihomo(args, pid=None):
    """Whether an argv really is our mihomo instance.

    A stale PID file may point at an unrelated process after a reboot. Never
    signal a PID before checking its executable, arguments and the runtime
    directory this helper uses. When a PID is available, ``/proc/<pid>/exe`` is
    authoritative: argv[0] is caller-controlled and cannot prove identity.
    """
    if not args:
        return False
    try:
        if pid is None:
            executable = os.path.realpath(args[0])
        else:
            executable = os.path.realpath("/proc/%d/exe" % int(pid))
    except (OSError, ValueError, TypeError):
        return False
    if executable not in _mihomo_executables():
        return False
    try:
        index = args.index("-d")
    except ValueError:
        return False
    if index + 1 >= len(args):
        return False
    try:
        same_dir = os.path.realpath(args[index + 1]) == os.path.realpath(str(paths.runtime_dir()))
    except OSError:
        same_dir = False
    return same_dir


def _pid_is_mihomo(pid):
    return _process_alive(pid) and _looks_like_mihomo(_cmdline(pid), pid)


def _kill_process(pid, sig=signal.SIGTERM):
    if not pid:
        return
    try:
        os.kill(int(pid), sig)
    except (OSError, OverflowError, ValueError):
        pass


def _wait_for(predicate, timeout=8.0, interval=0.15):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return False


LOG_LIMIT = 1024 * 1024


def _private_fd(path, flags):
    """Open a plugin-owned file without following a symlink or blocking on a FIFO."""
    flags |= getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    flags |= getattr(os, "O_NONBLOCK", 0)
    fd = os.open(str(path), flags, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid():
            raise OSError("refusing a non-regular or foreign file")
        os.set_blocking(fd, True)
        return fd
    except Exception:
        os.close(fd)
        raise


def _rotate_log():
    """Keep the user-level mihomo log bounded (one previous file)."""
    path = paths.log_file()
    try:
        info = path.lstat()
        if stat.S_ISREG(info.st_mode) and info.st_size > LOG_LIMIT:
            os.replace(path, path.with_name(path.name + ".1"))
    except OSError:
        pass


def start_process():
    binary = mihomo_bin()
    if not binary:
        raise RuntimeError("mihomo is not installed")
    paths.ensure_dirs()
    state.secret()
    old = state.pid()
    if old and _pid_is_mihomo(old):
        if controller_up():
            return old
        # A previous core is alive but its controller never answered. Replace
        # it rather than leaving a half-started process behind.
        _kill_process(old, signal.SIGTERM)
        _wait_for(lambda: not _process_alive(old), timeout=5)
        if _process_alive(old):
            _kill_process(old, signal.SIGKILL)
        state.clear_pid()
    elif old:
        state.clear_pid()
    _rotate_log()
    log_fd = _private_fd(
        paths.log_file(), os.O_WRONLY | os.O_CREAT | os.O_APPEND
    )
    try:
        os.fchmod(log_fd, 0o600)
    except OSError:
        pass
    log = os.fdopen(log_fd, "ab", buffering=0)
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
        _kill_process(proc.pid, signal.SIGTERM)
        _wait_for(lambda: not _process_alive(proc.pid), timeout=3)
        if _process_alive(proc.pid):
            _kill_process(proc.pid, signal.SIGKILL)
        state.clear_pid()
        raise RuntimeError("mihomo started but the controller did not answer")
    return proc.pid


def start_systemd():
    if not unit_exists():
        raise RuntimeError("mihomo system service is not configured")
    if unit_outdated():
        # Diagnose and the panel already treat an old unit as not ready. Do
        # not defeat that by starting it from the helper on connect/reconcile:
        # the pre-1.8.3 unit executes a user-writable core with capabilities.
        raise RuntimeError(UNIT_OUTDATED_ERROR)
    proc = run(["systemctl", "start", "--no-ask-password", unit_name()], timeout=15)
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout or "systemctl start failed").strip())
    if not _wait_for(controller_up, timeout=10) or not _wait_for(controller_ready, timeout=10):
        raise RuntimeError("mihomo service started but the controller did not answer")
    return unit_pid()


def ensure_running():
    if controller_up():
        if unit_active() and unit_outdated():
            raise RuntimeError(UNIT_OUTDATED_ERROR)
        if controller_ready():
            return "systemd" if unit_active() else "process"
        _wait_for(controller_ready, timeout=5)
        return "systemd" if unit_active() else "process"
    if unit_exists():
        try:
            start_systemd()
            return "systemd"
        except Exception:
            # ``systemctl start`` can succeed while the controller needs more
            # than the polling window. Starting a user-level mihomo then would
            # race the service for ctrl.sock and the listener, leaving an
            # orphan process that disconnect never stops.
            if unit_active() or unit_pid():
                raise
    start_process()
    return "process"


def stop_process():
    pid = state.pid()
    if pid and _pid_is_mihomo(pid):
        _kill_process(pid, signal.SIGTERM)
        _wait_for(lambda: not _process_alive(pid), timeout=5)
        if _process_alive(pid):
            _kill_process(pid, signal.SIGKILL)
    state.clear_pid()


def _unit_mihomo_pid():
    """MainPID of the active VPN unit when it runs this plugin's mihomo.

    The service runs as the login user with ambient capabilities, which makes
    it non-dumpable: even its owner gets EACCES reading /proc/<pid>/exe. The
    unit's MainPID comes from systemd and its command line stays readable, so
    verify the command line instead of relying on the executable link.
    """
    facts = unit_facts()
    if not facts.get("active"):
        return 0
    pid = facts.get("pid") or 0
    if not pid or not _process_alive(pid):
        return 0
    if _looks_like_mihomo(_cmdline(pid)):
        return pid
    return 0


def reload_config():
    api_obj = api()
    try:
        api_obj.reload(paths.config_file())
    except ApiError as exc:
        # The Unix controller alone can be temporarily unavailable. An HTTP
        # rejection means mihomo read the config and refused it; signalling it
        # would only reload the same file again and hide the real error.
        if exc.status:
            raise
        pid = process_pid()
        if pid:
            _kill_process(pid, signal.SIGHUP)
        else:
            raise
    if not _wait_for(controller_up, timeout=8):
        raise RuntimeError("mihomo did not reload the configuration")


def process_pid():
    pid = _unit_mihomo_pid()
    if pid:
        return pid
    pid = state.pid()
    return pid if _pid_is_mihomo(pid) else 0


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


GROUP_TYPES = ("Selector", "URLTest", "Fallback", "LoadBalance", "Relay")
RESERVED_NODES = ("DIRECT", "REJECT", "PASS", "COMPATIBLE", "GLOBAL")


def proxies_map():
    return api().proxies().get("proxies", {})


def groups():
    proxies = proxies_map()
    result = []
    for name, value in proxies.items():
        if not isinstance(value, dict) or value.get("type") not in GROUP_TYPES:
            continue
        members = value.get("all") or []
        result.append(
            {
                "name": name,
                "type": value.get("type") or "",
                "now": value.get("now") or "",
                "count": len(members),
                "selectable": value.get("type") == "Selector",
                "hidden": bool(value.get("hidden")),
            }
        )
    return result


def group_names():
    return [item["name"] for item in groups()]


def select_node(name, group_name="PROXY"):
    api().select(group_name, name)


def group(name):
    proxies = proxies_map()
    return proxies.get(name) or {}


def current_node(group_name="PROXY"):
    proxy = group(group_name)
    now = proxy.get("now") or ""
    if now == "AUTO":
        auto = group("AUTO")
        return "AUTO", auto.get("now") or ""
    if now in group_names():
        nested = group(now)
        return now, nested.get("now") or ""
    return now, now


def node_names(group_name="PROXY"):
    proxy = group(group_name)
    proxies = proxies_map()
    names = []
    for name in proxy.get("all", []):
        if name in RESERVED_NODES or name == "AUTO":
            continue
        info = proxies.get(name) or {}
        if info.get("type") in GROUP_TYPES:
            continue
        names.append(name)
    return names


def node_delays():
    proxies = proxies_map()
    result = {}
    for name, value in proxies.items():
        if not isinstance(value, dict) or value.get("type") in GROUP_TYPES:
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


def test_all(group_name="PROXY"):
    try:
        api().group_delay(group_name)
    except Exception:
        for name in node_names(group_name):
            try:
                api().node_delay(name)
            except Exception:
                continue
    return node_delays()


def exit_ip(port, use_proxy=True):
    # -q keeps ~/.curlrc out of the request; the fixed HTTPS origin and
    # response cap keep a hostile proxy from turning the probe into a
    # download.
    argv = [
        "curl", "-q", "-fsS", "--max-time", "8", "--max-filesize", "65536",
        "--proto", "=https", "--proto-redir", "=https",
    ]
    if use_proxy:
        # NO_PROXY/no_proxy from the session would let curl skip the explicit
        # local proxy and report the real address. Clear the bypass list.
        argv += [
            "--proxy", "socks5h://127.0.0.1:%d" % int(port),
            "--noproxy", "",
        ]
    else:
        # TUN captures traffic; an inherited http(s)_proxy would send the probe
        # somewhere else and report the wrong address or a false failure.
        argv += ["--noproxy", "*"]
    argv.append("https://ipinfo.io/ip")
    try:
        proc = run(argv, timeout=10)
    except CommandError:
        return ""
    value = (proc.stdout or "").strip()
    if proc.returncode == 0 and re.match(r"^[0-9a-fA-F:.]+$", value):
        return value[:64]
    return ""


def log_tail(lines=10, limit=64 * 1024):
    try:
        fd = _private_fd(paths.log_file(), os.O_RDONLY)
    except OSError:
        return ""
    try:
        size = os.fstat(fd).st_size
        os.lseek(fd, max(0, size - limit), os.SEEK_SET)
        data = os.read(fd, limit + 1).decode("utf-8", "replace")
    except OSError:
        return ""
    finally:
        os.close(fd)
    return tail(data, lines=lines)
