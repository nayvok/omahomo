import copy
import fcntl
import os
import secrets
from contextlib import contextmanager

from . import paths
from .util import load_json, save_json, atomic_write, read_text


DEFAULT_STATE = {
    "version": 1,
    "subscription": None,
    "settings": {
        "port": 7890,
        "mode": "socks",
        "connect_on_login": False,
        "routing": "roscomvpn",
        "last_node": "AUTO",
    },
    "runtime": {
        "enabled": False,
        "mode": "socks",
        "selected": "AUTO",
        "manager": "process",
    },
    "sysproxy": None,
    "meta": {
        "last_error": "",
        "last_error_at": 0,
        "exit_ip": "",
        "exit_ip_at": 0,
    },
}


def _merge(base, incoming):
    result = copy.deepcopy(base)
    if not isinstance(incoming, dict):
        return result
    for key, value in incoming.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _merge(result[key], value)
        else:
            result[key] = value
    return result


@contextmanager
def _locked():
    paths.ensure_dirs()
    handle = open(paths.lock_file(), "a+", encoding="utf-8")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()


def load():
    return _merge(DEFAULT_STATE, load_json(paths.state_file(), {}))


def save(state):
    save_json(paths.state_file(), state, 0o600)


def update(mutator):
    with _locked():
        state = load()
        result = mutator(state)
        save(state)
        return result if result is not None else state


def set_error(message):
    import time

    def mutate(state):
        state["meta"]["last_error"] = str(message or "")[:600]
        state["meta"]["last_error_at"] = int(time.time())

    with _locked():
        state = load()
        mutate(state)
        save(state)


def clear_error():
    def mutate(state):
        state["meta"]["last_error"] = ""
        state["meta"]["last_error_at"] = 0

    with _locked():
        state = load()
        mutate(state)
        save(state)


def secret():
    paths.ensure_dirs()
    path = paths.secret_file()
    try:
        value = read_text(path, 128).strip()
        if value:
            return value
    except OSError:
        pass
    value = secrets.token_hex(24)
    atomic_write(path, value + "\n", 0o600)
    return value


def pid():
    try:
        return int(read_text(paths.pid_file(), 32).strip())
    except (OSError, ValueError):
        return 0


def write_pid(value):
    atomic_write(paths.pid_file(), str(int(value)) + "\n", 0o600)


def clear_pid():
    try:
        os.unlink(paths.pid_file())
    except OSError:
        pass
