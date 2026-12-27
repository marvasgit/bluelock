import sys
from pathlib import Path

import pytest

import bluetooth_lock
from bluelock import STARTER_CONFIG, load_config, set_config_value

EXAMPLE_CONFIG = Path(__file__).resolve().parent.parent / "config.example.toml"


@pytest.fixture
def load(tmp_path):
    def _load(text):
        path = tmp_path / "config.toml"
        path.write_text(text)
        return load_config(path)

    return _load


@pytest.mark.parametrize(
    "section, line",
    [
        ("lock", "distance_m = -1"),
        ("lock", "distance_m = inf"),
        ("lock", "hysteresis_m = -0.1"),
        ("lock", "check_interval_s = 0"),
        ("lock", "missing_timeout_s = nan"),
        ("lock", "missing_timeout_s = 0"),
        ("lock", "samples = 0"),
        ("lock", "samples = inf"),
        ("lock", "breach_samples = -1"),
        ("lock", "lock_cooldown_s = -1"),
        ("lock", "link_rssi_threshold = true"),
        ("lock", 'rssi_fallback = "strong"'),
        ("lock", 'debug = "false"'),
        ("lock", "command = 5"),
        ("lock", "distance_m = true"),
        ("lock", "distance_m = [3]"),
        ("bluetooth", "path_loss_exponent = 0"),
        ("bluetooth", "tx_power = nan"),
        ("bluetooth", "adapter = 0"),
        ("device", "address = 12"),
        ("device", "name = 12"),
    ],
)
def test_bad_value_is_rejected_naming_the_setting(load, section, line):
    key = line.split(" = ")[0]

    with pytest.raises(ValueError, match=rf"{section}\.{key}"):
        load(f"[{section}]\n{line}\n")


def test_all_bad_values_are_reported_together(load):
    with pytest.raises(ValueError) as exc:
        load("[lock]\nsamples = 0\n[bluetooth]\npath_loss_exponent = 0\n")

    assert "lock.samples" in str(exc.value)
    assert "bluetooth.path_loss_exponent" in str(exc.value)


def test_section_that_is_not_a_table_is_rejected(load):
    with pytest.raises(ValueError, match="lock"):
        load("lock = 3\n")


def test_unknown_settings_are_warned_about_but_accepted(load, capsys):
    config = load("[lock]\ndistnce_m = 1\n[blutooth]\ntx_power = -50\n")

    err = capsys.readouterr().err
    assert "lock.distnce_m" in err
    assert "[blutooth]" in err
    assert config.lock.distance_m == 3.0


@pytest.mark.parametrize("text", [STARTER_CONFIG, EXAMPLE_CONFIG.read_text(encoding="utf-8"), ""])
def test_shipped_configs_load_without_warnings(load, capsys, text):
    load(text)

    assert capsys.readouterr().err == ""


def test_link_threshold_false_disables_link_locking(load):
    assert load("[lock]\nlink_rssi_threshold = false\n").lock.link_rssi_threshold is None


def test_whole_numbers_and_zero_limits_are_still_accepted(load):
    lock = load("[lock]\ndistance_m = 4\nhysteresis_m = 0\nlock_cooldown_s = 0\nrssi_fallback = -70\n").lock

    assert (lock.distance_m, lock.hysteresis_m, lock.lock_cooldown_s, lock.rssi_fallback) == (4.0, 0.0, 0.0, -70)


@pytest.mark.parametrize("value", [float("inf"), float("nan")])
def test_ui_cannot_save_a_non_finite_number(tmp_path, value):
    path = tmp_path / "config.toml"
    path.write_text(STARTER_CONFIG)

    with pytest.raises(ValueError):
        set_config_value(path, "lock", "distance_m", value)

    assert path.read_text() == STARTER_CONFIG


@pytest.mark.parametrize("text", ["[lock]\nsamples = 0\n", "[lock\n"])
def test_daemon_exits_with_a_readable_error_on_bad_config(tmp_path, monkeypatch, capsys, text):
    async def no_monitor(_config):
        pass

    path = tmp_path / "config.toml"
    path.write_text('[device]\nname = "Phone"\n' + text)
    monkeypatch.setattr(bluetooth_lock, "monitor", no_monitor)
    monkeypatch.setattr(sys, "argv", ["bluelock", str(path)])

    assert bluetooth_lock.main() == 1
    assert str(path) in capsys.readouterr().err
