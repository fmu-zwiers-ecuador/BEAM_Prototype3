"""Anemometer serial port resolution, with stubbed ``comports()`` (no pyserial needed)."""

from __future__ import annotations

import ast
import importlib.util
import json
import logging
from types import SimpleNamespace

import pytest

from beamnode import paths
from beamnode.hardware import serial_ports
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


# ---- detect.py and the other callers -------------------------------------------------------

DETECT = paths.PACKAGE_ROOT / "cli" / "detect.py"


def load_detect_anemometer(config_path, devices, links=None):
    """Run detect.py's real anemometer functions without importing detect.py.

    detect.py needs spidev, RPi.GPIO and picamera2 and runs every detector on import,
    so only the anemometer functions are compiled, with serial and config writes stubbed.
    ``links`` maps by-id paths to the ``/dev/ttyUSBn`` they point at while plugged in.
    """
    links = links or {}
    source = DETECT.read_text(encoding="utf-8")
    wanted = {"_load_anemometer_cfg", "detect_anemometer"}
    nodes = [
        n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name in wanted
    ]
    assert {n.name for n in nodes} == wanted

    writes: list[tuple[str, str, object]] = []
    list_ports = SimpleNamespace(comports=lambda: list(devices))
    namespace = {
        "json": json,
        "serial": SimpleNamespace(tools=SimpleNamespace(list_ports=list_ports)),
        "CONFIG_PATH": str(config_path),
        "SerialPortNotFound": serial_ports.SerialPortNotFound,
        "resolve_anemometer_port": serial_ports.resolve_anemometer_port,
        "describe_port": serial_ports.describe_port,
        "port_is_present": lambda device, comports: serial_ports.port_is_present(
            device, comports, realpath=lambda d: links.get(d, d)
        ),
        "set_config_flag": lambda path, section, key, value: writes.append((section, key, value)),
    }
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(DETECT), "exec"), namespace)
    return namespace["detect_anemometer"], writes


@pytest.fixture
def legacy_config(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"anemometer": {"serial_port": "/dev/ttyUSB1"}}), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    "devices",
    [
        (ch340("/dev/ttyUSB0"), victron("/dev/ttyUSB1")),
        (victron("/dev/ttyUSB0"), ch340("/dev/ttyUSB1")),
        (ch340("/dev/ttyUSB1"),),
    ],
    ids=["anemometer-first", "victron-first", "anemometer-only"],
)
def test_detect_anemometer_present_with_other_usb_serial(legacy_config, devices) -> None:
    detect_anemometer, writes = load_detect_anemometer(legacy_config, devices)

    assert detect_anemometer() is True
    assert writes == [("anemometer", "enabled", True)]


def test_detect_anemometer_absent_when_only_victron(legacy_config) -> None:
    detect_anemometer, writes = load_detect_anemometer(legacy_config, [victron("/dev/ttyUSB1")])

    assert detect_anemometer() is False
    assert writes == [("anemometer", "enabled", False)]


def test_detect_anemometer_without_config_file(tmp_path) -> None:
    missing = tmp_path / "missing.json"
    detect_anemometer, writes = load_detect_anemometer(missing, [ch340("/dev/ttyUSB0")])

    assert detect_anemometer() is True
    assert writes == [("anemometer", "enabled", True)]


@pytest.mark.parametrize(
    "path",
    [
        paths.PACKAGE_ROOT / "sensors" / "anemometer" / "log_anm.py",
        DETECT,
        paths.REPO_ROOT / "tests" / "hardware" / "check_anemometer.py",
    ],
    ids=lambda p: p.name,
)
def test_anemometer_port_literals_removed(path) -> None:
    text = path.read_text(encoding="utf-8")

    assert "/dev/ttyUSB0" not in text
    assert "/dev/ttyUSB1" not in text


def test_anemometer_port_present_by_device_name() -> None:
    assert serial_ports.port_is_present("/dev/ttyUSB1", fake(ch340("/dev/ttyUSB1")))


def test_anemometer_port_present_follows_by_id_link() -> None:
    present = serial_ports.port_is_present(
        BY_ID, fake(ch340("/dev/ttyUSB1")), realpath={BY_ID: "/dev/ttyUSB1"}.get
    )

    assert present


def test_anemometer_port_absent_when_link_missing() -> None:
    # An unplugged adapter's by-id symlink is gone, so realpath returns the path unchanged.
    assert not serial_ports.port_is_present(BY_ID, fake(victron("/dev/ttyUSB0")), lambda d: d)


def test_detect_anemometer_configured_port_present(tmp_path) -> None:
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"anemometer": {"serial_port": BY_ID}}), encoding="utf-8")
    devices = [victron("/dev/ttyUSB0"), ch340("/dev/ttyUSB1")]

    detect_anemometer, writes = load_detect_anemometer(config, devices, {BY_ID: "/dev/ttyUSB1"})

    assert detect_anemometer() is True
    assert writes == [("anemometer", "enabled", True)]


def test_detect_anemometer_configured_port_missing(tmp_path, capsys) -> None:
    """Review of #50: a configured by-id path alone must not count as present."""
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"anemometer": {"serial_port": BY_ID}}), encoding="utf-8")

    detect_anemometer, writes = load_detect_anemometer(config, [victron("/dev/ttyUSB0")])

    assert detect_anemometer() is False
    assert writes == [("anemometer", "enabled", False)]
    out = capsys.readouterr().out
    assert BY_ID in out and "/dev/ttyUSB0 0403:6015" in out


def load_check_anemometer():
    path = paths.REPO_ROOT / "tests" / "hardware" / "check_anemometer.py"
    spec = importlib.util.spec_from_file_location("check_anemometer", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_check_anemometer_port_argument_is_literal() -> None:
    """Review of #50: --port /dev/ttyUSB1 must not be treated as the legacy auto value."""
    check = load_check_anemometer()
    legacy = {"serial_port": "/dev/ttyUSB1", "baud_rate": 19200}

    choice = check.choose_port("/dev/ttyUSB1", None, legacy, fake(ch340("/dev/ttyUSB0")))

    assert (choice.device, choice.baud_rate, choice.source) == ("/dev/ttyUSB1", 19200, "--port")


def test_check_anemometer_baud_argument_wins() -> None:
    choice = load_check_anemometer().choose_port("/dev/ttyUSB0", 115200, {"baud_rate": 9600})

    assert choice.baud_rate == 115200


def test_check_anemometer_without_port_resolves_like_logger() -> None:
    ports = fake(victron("/dev/ttyUSB1"), ch340("/dev/ttyUSB0"))

    choice = load_check_anemometer().choose_port(None, None, {"serial_port": "/dev/ttyUSB1"}, ports)

    assert (choice.device, choice.source) == ("/dev/ttyUSB0", "usb-id")
