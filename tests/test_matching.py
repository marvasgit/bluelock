import pytest

from bluelock import matches_device

MINE = "AA:BB:CC:DD:EE:01"
OTHER = "11:22:33:44:55:66"


def test_other_device_with_same_name_is_not_a_match_when_address_is_set():
    assert not matches_device(OTHER, "Bob's iPhone", MINE, "iPhone")


def test_address_matches_regardless_of_name_and_separator():
    assert matches_device("aa-bb-cc-dd-ee-01", "Renamed", MINE, "iPhone")


def test_name_matches_when_no_address_is_configured():
    assert matches_device(OTHER, "Pixel 7", "", "pixel")


def test_name_matches_when_os_hides_mac_addresses():
    mac_uuid = "8C2F1D3E-0B4A-4C55-9F6E-1234567890AB"
    assert matches_device(mac_uuid, "Pixel 7", MINE, "Pixel")


@pytest.mark.parametrize("placeholder", ["AA:BB:CC:DD:EE:FF", "aa-bb-cc-dd-ee-ff"])
def test_example_config_placeholder_address_does_not_disable_name(placeholder):
    assert matches_device(OTHER, "Pixel 7", placeholder, "Pixel")
