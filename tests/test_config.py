import os

import pytest

import bluelock
from bluelock import KnownDevice, bind_device, load_config, set_config_value, write_starter_config

ADDRESS = "AA:BB:CC:DD:EE:02"


@pytest.fixture
def config_path(tmp_path):
    path = tmp_path / "config.toml"
    write_starter_config(path)
    bind_device(path, KnownDevice("AA:BB:CC:DD:EE:01", "old", True))
    return path


@pytest.mark.parametrize(
    "name", ["Phone \U0001F4F1", "Телефон", 'a "quoted" \\ name', "del\x7f", "line\u2028sep"]
)
def test_bind_round_trips_device_name(config_path, name):
    bind_device(config_path, KnownDevice(ADDRESS, name, True))

    device = load_config(config_path).device
    assert (device.address, device.name) == (ADDRESS, name)


def test_failed_bind_leaves_config_untouched(config_path):
    before = config_path.read_bytes()

    with pytest.raises(ValueError):
        bind_device(config_path, KnownDevice(ADDRESS, "lone surrogate \ud83d", True))

    assert config_path.read_bytes() == before


def test_interrupted_write_leaves_config_untouched(config_path, monkeypatch):
    before = config_path.read_bytes()

    def fail(*_args):
        raise OSError("disk problem")

    monkeypatch.setattr(bluelock.os, "replace", fail)
    with pytest.raises(OSError):
        set_config_value(config_path, "lock", "distance_m", 9.0)

    assert config_path.read_bytes() == before
    assert os.listdir(config_path.parent) == [config_path.name]


def test_write_keeps_comments_line_endings_and_mode(tmp_path):
    path = tmp_path / "config.toml"
    path.write_bytes(b"# mine\r\n[lock]\r\ndistance_m = 3.0 # near\r\n")
    path.chmod(0o600)

    set_config_value(path, "lock", "distance_m", 5.0)

    assert path.read_bytes() == b"# mine\r\n[lock]\r\ndistance_m = 5.0 # near\r\n"
    if os.name == "posix":
        assert path.stat().st_mode & 0o777 == 0o600


@pytest.mark.skipif(os.name != "posix", reason="symlinks need privileges on Windows")
def test_write_follows_symlinked_config(config_path, tmp_path):
    link = tmp_path / "link.toml"
    link.symlink_to(config_path)

    set_config_value(link, "lock", "distance_m", 5.0)

    assert link.is_symlink()
    assert load_config(config_path).lock.distance_m == 5.0
