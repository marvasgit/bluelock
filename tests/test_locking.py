import asyncio
import subprocess
import threading

import pytest

import bluelock
import bluetooth_lock
from bluelock import LockPolicy, load_config, write_starter_config

ADDRESS = "AA:BB:CC:DD:EE:01"


@pytest.fixture
def config(tmp_path):
    path = tmp_path / "config.toml"
    write_starter_config(path)
    cfg = load_config(path)
    cfg.device.address = ADDRESS
    return cfg


@pytest.fixture
def linux(monkeypatch):
    monkeypatch.setattr("platform.system", lambda: "Linux")


# --- lock command result ---


@pytest.mark.parametrize("command, expected", [("exit 0", True), ("exit 3", False)])
def test_lock_pc_reports_command_result(linux, command, expected):
    assert bluetooth_lock.lock_pc(command) is expected


def test_failed_lock_command_is_logged(linux, capsys):
    bluetooth_lock.lock_pc("exit 3")

    assert "exit code 3" in capsys.readouterr().err


def test_windows_default_ignores_meaningless_rundll32_exit_code(monkeypatch):
    monkeypatch.setattr("platform.system", lambda: "Windows")
    monkeypatch.setattr(
        bluetooth_lock.subprocess, "run", lambda cmd, **_: subprocess.CompletedProcess(cmd, 1)
    )

    assert bluetooth_lock.lock_pc(None) is True


# --- retry policy ---


def lock_attempts(policy, start, ticks, succeed):
    """Tick once per second while the device is missing; return the lock times."""
    times = []
    for now in range(start, start + ticks):
        if policy.evaluate(now, 0, None):
            times.append(now)
            if not succeed:
                policy.lock_failed()
    return times


def test_successful_lock_fires_once_per_away_episode(config):
    assert len(lock_attempts(LockPolicy(config.lock), 100, 300, succeed=True)) == 1


def test_failed_lock_is_retried_after_cooldown_up_to_the_limit(config):
    assert lock_attempts(LockPolicy(config.lock), 100, 300, succeed=False) == [100, 120, 140]


def test_device_return_restores_retries(config):
    policy = LockPolicy(config.lock)
    lock_attempts(policy, 100, 300, succeed=False)

    policy.evaluate(400, 400, 1.0)
    times = []
    for now in range(420, 700):
        if policy.evaluate(now, 400, None):
            times.append(now)
            policy.lock_failed()

    assert times == [420, 440, 460]


# --- bluetoothctl robustness ---


@pytest.mark.parametrize(
    "error", [FileNotFoundError("bluetoothctl"), subprocess.TimeoutExpired("bluetoothctl", 1)]
)
def test_bluetoothctl_failure_is_not_fatal(linux, monkeypatch, error):
    timeouts = []

    def run(*_args, timeout=None, **_kwargs):
        timeouts.append(timeout)
        raise error

    monkeypatch.setattr(bluelock.subprocess, "run", run)

    assert bluelock.bluetooth_connected(ADDRESS) is None
    assert bluelock.bluetooth_connect(ADDRESS) is False
    assert all(timeouts)


# --- monitor loop ---


class SilentScanner:
    def __init__(self, **_kwargs):
        pass

    async def start(self):
        pass

    async def stop(self):
        pass


async def run_monitor_until(config, done, timeout=3):
    task = asyncio.create_task(bluetooth_lock.monitor(config))
    try:
        async with asyncio.timeout(timeout):
            while not done() and not task.done():
                await asyncio.sleep(0.01)
    except TimeoutError:
        pass
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@pytest.fixture
def fast_monitor(config, monkeypatch):
    config.lock.check_interval_s = 0.01
    config.lock.missing_timeout_s = 0.05
    config.lock.lock_cooldown_s = 0.02
    states = iter([True])
    monkeypatch.setattr(bluetooth_lock, "BleakScanner", SilentScanner)
    monkeypatch.setattr(bluetooth_lock, "bluetooth_connected", lambda _a: next(states, False))
    monkeypatch.setattr(bluetooth_lock, "bluetooth_link_rssi", lambda _a: None)
    return config


def test_slow_reconnect_does_not_delay_lock(fast_monitor, monkeypatch):
    release = threading.Event()
    connects, locks_during_connect = [], []

    def slow_connect(_address):
        connects.append(1)
        release.wait(5)
        return False

    def lock(_command):
        locks_during_connect.append(not release.is_set())
        return True

    monkeypatch.setattr(bluetooth_lock, "bluetooth_connect", slow_connect)
    monkeypatch.setattr(bluetooth_lock, "lock_pc", lock)

    async def scenario():
        try:
            await run_monitor_until(fast_monitor, lambda: locks_during_connect, timeout=1)
        finally:
            release.set()

    asyncio.run(scenario())

    assert locks_during_connect == [True]
    assert connects == [1]


def test_monitor_retries_failed_lock(fast_monitor, monkeypatch):
    results = []

    def lock(_command):
        results.append(len(results) == 1)  # first attempt fails, second works
        return results[-1]

    monkeypatch.setattr(bluetooth_lock, "bluetooth_connect", lambda _a: False)
    monkeypatch.setattr(bluetooth_lock, "lock_pc", lock)

    asyncio.run(run_monitor_until(fast_monitor, lambda: len(results) >= 2, timeout=1))

    assert results == [False, True]
