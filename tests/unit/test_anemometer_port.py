"""Anemometer serial port resolution, with stubbed ``comports()`` (no pyserial needed)."""

from __future__ import annotations

import logging
from types import SimpleNamespace

import pytest

from beamnode.hardware.serial_ports import (
    DEFAULT_ANEMOMETER_BAUD,
    SerialPortNotFound,
    resolve_anemometer_port,
)

BY_ID = "/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0"


def port(device: str, vid: int | None, pid: int | None, description: str = "") -> SimpleNamespace:
    return SimpleNamespace(device=device, vid=vid, pid=pid, description=description)


def ch340(device: str) -> SimpleNamespace:
    return port(device, 0x1A86, 0x7523, "USB Serial")


def victron(device: str) -> SimpleNamespace:
    return port(device, 0x0403, 0x6015, "VE Direct cable")


def fake(*ports: SimpleNamespace):
    return lambda: list(ports)


def test_anemometer_config_port_overrides_usb_match() -> None:
    choice = resolve_anemometer_port({"serial_port": BY_ID}, fake(victron("/dev/ttyUSB0")))

    assert (choice.device, choice.source) == (BY_ID, "config")


def test_anemometer_config_port_skips_enumeration() -> None:
    def boom():
        raise AssertionError("comports() must not be called when a port is configured")

    assert resolve_anemometer_port({"serial_port": BY_ID}, boom).device == BY_ID


def test_anemometer_single_ch340_selected() -> None:
    choice = resolve_anemometer_port({}, fake(ch340("/dev/ttyUSB0")))

    assert (choice.device, choice.source) == ("/dev/ttyUSB0", "usb-id")


@pytest.mark.parametrize(
    ("ports", "expected"),
    [
        ((ch340("/dev/ttyUSB0"), victron("/dev/ttyUSB1")), "/dev/ttyUSB0"),
        ((victron("/dev/ttyUSB0"), ch340("/dev/ttyUSB1")), "/dev/ttyUSB1"),
    ],
    ids=["anemometer-first", "victron-first"],
)
def test_anemometer_with_victron_resolves_in_both_orders(ports, expected) -> None:
    assert resolve_anemometer_port({}, fake(*ports)).device == expected


def test_anemometer_no_match_raises_and_names_ports() -> None:
    with pytest.raises(SerialPortNotFound) as excinfo:
        resolve_anemometer_port({}, fake(victron("/dev/ttyUSB0"), port("/dev/ttyAMA0", None, None)))

    message = str(excinfo.value)
    assert "/dev/ttyUSB0 0403:6015" in message
    assert "/dev/ttyAMA0" in message
    assert "1a86:7523" in message
    assert len(excinfo.value.candidates) == 2


def test_anemometer_no_ports_at_all() -> None:
    with pytest.raises(SerialPortNotFound, match="Ports seen: none"):
        resolve_anemometer_port({}, fake())


def test_anemometer_multiple_matches_raises() -> None:
    with pytest.raises(SerialPortNotFound, match="ambiguous"):
        resolve_anemometer_port({}, fake(ch340("/dev/ttyUSB0"), ch340("/dev/ttyUSB1")))


@pytest.mark.parametrize("value", ["/dev/ttyUSB1", None, "", "auto", "AUTO"])
def test_anemometer_auto_values_use_usb_match(value) -> None:
    ports = fake(victron("/dev/ttyUSB1"), ch340("/dev/ttyUSB0"))

    choice = resolve_anemometer_port({"serial_port": value}, ports)

    assert (choice.device, choice.source) == ("/dev/ttyUSB0", "usb-id")


def test_anemometer_legacy_ttyusb1_treated_as_auto_with_warning(caplog) -> None:
    with caplog.at_level(logging.WARNING):
        resolve_anemometer_port({"serial_port": "/dev/ttyUSB1"}, fake(ch340("/dev/ttyUSB0")))

    assert "by-id" in caplog.text


def test_anemometer_baud_defaults_to_9600() -> None:
    choice = resolve_anemometer_port({"serial_port": BY_ID})

    assert choice.baud_rate == DEFAULT_ANEMOMETER_BAUD == 9600


def test_anemometer_baud_from_config() -> None:
    assert resolve_anemometer_port({"serial_port": BY_ID, "baud_rate": "19200"}).baud_rate == 19200


def test_anemometer_missing_config_section() -> None:
    assert resolve_anemometer_port(None, fake(ch340("/dev/ttyACM0"))).device == "/dev/ttyACM0"
