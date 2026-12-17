"""The anemometer logger, with a fake serial port and temporary config and data dirs."""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

MODULE = "beamnode.sensors.anemometer.log_anm"
VALID = b"raw=85 V=0.415 wind_mph=1.25 avg_mph=0.50 over 192 readings\r\n"


class FakeSerial:
    """Returns scripted lines, then stops the logger like Ctrl+C would."""

    def __init__(self, lines: list[bytes]) -> None:
        self.lines = list(lines)
        self.closed = False

    def readline(self) -> bytes:
        if not self.lines:
            raise KeyboardInterrupt
        return self.lines.pop(0)

    def close(self) -> None:
        self.closed = True


@pytest.fixture
def log_anm():
    sys.modules.pop(MODULE, None)
    return importlib.import_module(MODULE)


@pytest.fixture
def config_path(tmp_path: Path) -> Path:
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {
                "global": {"node_id": "bench", "base_dir": str(tmp_path / "data")},
                "anemometer": {"frequency_sec": None, "file_name": "wind_data.json"},
            }
        ),
        encoding="utf-8",
    )
    return path


def data_file(config_path: Path) -> Path:
    return config_path.parent / "data" / "anemometer" / "wind_data.json"


def ch340(device: str) -> SimpleNamespace:
    return SimpleNamespace(device=device, vid=0x1A86, pid=0x7523, description="USB Serial")


def victron(device: str) -> SimpleNamespace:
    return SimpleNamespace(device=device, vid=0x0403, pid=0x6015, description="VE Direct cable")


def use_fake_serial(monkeypatch, log_anm, lines: list[bytes]) -> list[tuple[str, int]]:
    opened: list[tuple[str, int]] = []

    def fake_open(device: str, baud: int) -> FakeSerial:
        opened.append((device, baud))
        return FakeSerial(lines)

    monkeypatch.setattr(log_anm, "open_serial", fake_open)
    return opened


def test_anemometer_logger_import_has_no_side_effects(log_anm) -> None:
    assert callable(log_anm.main)
    assert not hasattr(log_anm, "ser")


def test_anemometer_logger_records_valid_lines(monkeypatch, log_anm, config_path) -> None:
    opened = use_fake_serial(monkeypatch, log_anm, [VALID, b"\r\n", VALID])
    ports = lambda: [victron("/dev/ttyUSB0"), ch340("/dev/ttyUSB1")]  # noqa: E731

    assert log_anm.main(config_path, ports) == log_anm.EXIT_OK

    assert opened == [("/dev/ttyUSB1", 9600)]
    entries = json.loads(data_file(config_path).read_text(encoding="utf-8"))
    assert [e["wind_mph"] for e in entries] == [1.25, 1.25]
    assert entries[0]["voltage"] == 0.415


def test_anemometer_logger_wrong_device_exits_nonzero(
    monkeypatch, log_anm, config_path, capsys
) -> None:
    use_fake_serial(monkeypatch, log_anm, [b"\xa5\x00\x1b[2J\x07garbage" * 20, b"PID\t0xA053\r\n"])

    assert log_anm.main(config_path, lambda: [ch340("/dev/ttyUSB0")]) == 2

    captured = capsys.readouterr()
    assert "no valid anemometer lines" in captured.err
    assert "\x1b" not in captured.out  # binary is shown escaped, not raw
    assert json.loads(data_file(config_path).read_text(encoding="utf-8")) == []


def test_anemometer_logger_no_port_exits_nonzero(monkeypatch, log_anm, config_path, capsys) -> None:
    opened = use_fake_serial(monkeypatch, log_anm, [VALID])

    assert log_anm.main(config_path, lambda: [victron("/dev/ttyUSB0")]) == 1

    assert opened == []
    assert "/dev/ttyUSB0 0403:6015" in capsys.readouterr().err


def test_anemometer_logger_uses_config_port_and_baud(monkeypatch, log_anm, config_path) -> None:
    config = json.loads(config_path.read_text(encoding="utf-8"))
    config["anemometer"].update(serial_port="/dev/serial/by-id/usb-anm", baud_rate=19200)
    config_path.write_text(json.dumps(config), encoding="utf-8")
    opened = use_fake_serial(monkeypatch, log_anm, [VALID])

    assert log_anm.main(config_path, lambda: [ch340("/dev/ttyUSB0")]) == 0

    assert opened == [("/dev/serial/by-id/usb-anm", 19200)]


def test_anemometer_logger_appends_to_existing_data(monkeypatch, log_anm, config_path) -> None:
    path = data_file(config_path)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps([{"wind_mph": 9.0}]), encoding="utf-8")
    use_fake_serial(monkeypatch, log_anm, [VALID])

    assert log_anm.main(config_path, lambda: [ch340("/dev/ttyUSB0")]) == 0

    assert len(json.loads(path.read_text(encoding="utf-8"))) == 2


def test_anemometer_logger_missing_config_exits_nonzero(log_anm, tmp_path, capsys) -> None:
    assert log_anm.main(tmp_path / "missing.json", lambda: []) == 1
    assert "Cannot read anemometer config" in capsys.readouterr().err


def test_anemometer_logger_whitespace_only_exits_nonzero(
    monkeypatch, log_anm, config_path, capsys
) -> None:
    """Review of #50: bytes that strip to nothing still count as received."""
    use_fake_serial(monkeypatch, log_anm, [b"\r\n", b"   \n", b"\t\r\n"])

    assert log_anm.main(config_path, lambda: [ch340("/dev/ttyUSB0")]) == 2

    err = capsys.readouterr().err
    assert "Received 3 lines" in err
    assert "no data received" not in err


def test_anemometer_logger_timeouts_only_is_not_an_error(
    monkeypatch, log_anm, config_path, capsys
) -> None:
    use_fake_serial(monkeypatch, log_anm, [b"", b""])

    assert log_anm.main(config_path, lambda: [ch340("/dev/ttyUSB0")]) == 0

    assert "no data received" in capsys.readouterr().err
