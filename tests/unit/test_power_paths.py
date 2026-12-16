"""Power monitors and issue #6 sensor scripts must resolve to their ported paths.

These tests never touch GPIO or serial hardware: ``serial`` is replaced with a
stub before the power modules are imported.
"""

from __future__ import annotations

import ast
import importlib
import json
import sys
import types
from pathlib import Path

import pytest

from beamnode import paths

POWER_DIR = paths.PACKAGE_ROOT / "power"

#: Prototype2 source -> Prototype3 destination, from issue #6.
PORTED_FILES = [
    "src/beamnode/power/low_power_mode.py",
    "src/beamnode/power/lpm_pvpi.py",
    "src/beamnode/sensors/air_quality/log_pm_data.py",
    "src/beamnode/sensors/anemometer/log_anm.py",
    "src/beamnode/sensors/audio/record_audio.py",
    "legacy/power/Lpm.sh",
    "legacy/power/pvpi_lpm.sh",
    "docs/power/low-power.md",
    "docs/sensors/air-quality.md",
    "docs/sensors/anemometer.md",
]

SENSOR_SCRIPTS = [
    "sensors/air_quality/log_pm_data.py",
    "sensors/anemometer/log_anm.py",
    "sensors/audio/record_audio.py",
]

#: Prototype2 PV Pi thresholds and serial settings that the port must keep.
PVPI_DEFAULTS = {
    "serial_port": "/dev/serial0",
    "serial_baud": 115200,
    "serial_timeout": 2,
    "poll_interval": 10,
    "voltage_critical": 11.0,
    "voltage_low": 11.8,
    "voltage_ok": 12.4,
    "voltage_good": 12.8,
}


@pytest.fixture
def stub_serial(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = types.ModuleType("serial")
    fake.Serial = type("Serial", (), {})
    monkeypatch.setitem(sys.modules, "serial", fake)


def import_power(name: str) -> types.ModuleType:
    sys.modules.pop(f"beamnode.power.{name}", None)
    return importlib.import_module(f"beamnode.power.{name}")


@pytest.mark.parametrize("relative", PORTED_FILES)
def test_ported_file_is_at_exact_destination(relative: str) -> None:
    assert (paths.REPO_ROOT / relative).is_file()


def test_power_module_names_are_lowercase() -> None:
    names = {path.name for path in POWER_DIR.glob("*.py")} - {"__init__.py"}

    assert {"low_power_mode.py", "lpm_pvpi.py"} <= names
    assert all(name == name.lower() for name in names)
    # Compare listed names: Windows resolves "Lpm_pvpi.py" case-insensitively.
    assert "Lpm_pvpi.py" not in names


def test_retired_installers_only_under_legacy_power() -> None:
    for name in ("Lpm.sh", "pvpi_lpm.sh"):
        found = [
            path.relative_to(paths.REPO_ROOT).as_posix()
            for path in paths.REPO_ROOT.rglob(name)
            if ".git" not in path.parts
        ]
        assert found == [f"legacy/power/{name}"]


@pytest.mark.parametrize(
    ("name", "attribute"),
    [("low_power_mode", "CONFIG_PATH"), ("lpm_pvpi", "SENSOR_CONFIG_PATH")],
)
def test_power_monitor_uses_shared_config(stub_serial: None, name: str, attribute: str) -> None:
    module = import_power(name)

    assert Path(getattr(module, attribute)) == paths.CONFIG_JSON


@pytest.mark.parametrize("script", SENSOR_SCRIPTS)
def test_sensor_script_uses_shared_config(script: str) -> None:
    tree = ast.parse((paths.PACKAGE_ROOT / script).read_text(encoding="utf-8"))

    imported = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module == "beamnode.paths"
        for alias in node.names
    }
    assert "CONFIG_JSON" in imported

    local_configs = [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and node.value.endswith("config.json")
    ]
    assert not local_configs, f"{script} builds its own config path: {local_configs}"


@pytest.mark.parametrize(
    "script", ["sensors/anemometer/log_anm.py", "sensors/audio/record_audio.py"]
)
def test_fallback_data_dir_starts_at_repo_root(script: str) -> None:
    """Without global.base_dir, data must land in <repo>/data, not inside src/."""
    tree = ast.parse((paths.PACKAGE_ROOT / script).read_text(encoding="utf-8"))

    roots = [
        ast.unparse(node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "project_root" for t in node.targets)
    ]
    assert roots == ["str(REPO_ROOT)"]


def test_pvpi_defaults_preserve_thresholds(stub_serial: None, tmp_path: Path) -> None:
    module = import_power("lpm_pvpi")

    cfg = module.load_lpm_config(tmp_path / "missing.json")

    for field, expected in PVPI_DEFAULTS.items():
        assert getattr(cfg, field) == expected, field
    assert module.LOG_DIR.as_posix() == "/home/pi/logs"
    assert module.DATA_DIR.as_posix() == "/home/pi/data"


def test_pvpi_reads_thresholds_from_config(stub_serial: None, tmp_path: Path) -> None:
    module = import_power("lpm_pvpi")
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps({"lpm_pvpi": {"voltage_low": 11.5, "voltage_ok": 12.1, "baud_rate": 9600}}),
        encoding="utf-8",
    )

    cfg = module.load_lpm_config(config)

    assert (cfg.voltage_low, cfg.voltage_ok, cfg.serial_baud) == (11.5, 12.1, 9600)
    assert cfg.voltage_critical == PVPI_DEFAULTS["voltage_critical"]


MALFORMED_CONFIG = b'{"global": {"node_id": "bench"}, "bme280": {"enabled": tru'


@pytest.fixture
def malformed_pvpi_config(
    stub_serial: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[types.ModuleType, Path]:
    module = import_power("lpm_pvpi")
    config = tmp_path / "config.json"
    config.write_bytes(MALFORMED_CONFIG)
    monkeypatch.setattr(module, "SENSOR_CONFIG_PATH", config)
    return module, config


def test_pvpi_startup_aborts_on_malformed_config(
    malformed_pvpi_config: tuple[types.ModuleType, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    module, config = malformed_pvpi_config
    opened = []
    monkeypatch.setattr(module, "open_serial", lambda cfg: opened.append(cfg))
    monkeypatch.setattr(sys, "argv", ["lpm_pvpi", "--status"])

    with pytest.raises(SystemExit) as excinfo:
        module.main()

    assert excinfo.value.code == 1
    assert opened == [], "UART must not be opened with an unusable config"
    assert config.read_bytes() == MALFORMED_CONFIG


@pytest.mark.parametrize("voltage", [11.0, 13.0])
def test_pvpi_cycle_leaves_malformed_config_untouched(
    malformed_pvpi_config: tuple[types.ModuleType, Path],
    monkeypatch: pytest.MonkeyPatch,
    voltage: float,
) -> None:
    """Low-power entry (11.0 V) and restore (13.0 V) must skip, not overwrite."""
    module, config = malformed_pvpi_config
    monkeypatch.setattr(module, "read_battery_voltage", lambda ser: voltage)
    monkeypatch.setattr(module, "log_voltage_sample", lambda *a: None)
    args = types.SimpleNamespace(restore=False, status=False, once=True)

    module.run_once(args, module.LpmConfig(), ser=None)

    assert config.read_bytes() == MALFORMED_CONFIG


def test_pvpi_status_cli_does_not_write_config(
    stub_serial: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``--status`` through main() must leave config.json byte-for-byte unchanged."""
    module = import_power("lpm_pvpi")
    config = tmp_path / "config.json"
    original = b'{"bme280": {"enabled": true}}'
    config.write_bytes(original)
    monkeypatch.setattr(module, "SENSOR_CONFIG_PATH", config)
    fake_uart = types.SimpleNamespace(close=lambda: None)
    monkeypatch.setattr(module, "open_serial", lambda cfg: fake_uart)
    monkeypatch.setattr(module, "read_battery_voltage", lambda ser: 12.5)
    monkeypatch.setattr(module, "log_voltage_sample", lambda *a: None)
    monkeypatch.setattr(sys, "argv", ["lpm_pvpi", "--status"])

    module.main()

    assert config.read_bytes() == original


@pytest.mark.parametrize(
    ("name", "save"), [("lpm_pvpi", "save_sensor_config"), ("low_power_mode", "save_config")]
)
def test_failed_config_write_preserves_original(
    stub_serial: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    save: str,
) -> None:
    """A write that dies part-way (e.g. disk full) must not corrupt config.json."""
    module = import_power(name)
    config = tmp_path / "config.json"
    original = b'{"bme280": {"enabled": true}}'
    config.write_bytes(original)

    def partial_dump(obj, fp, **kwargs):
        fp.write("{")
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(json, "dump", partial_dump)

    with pytest.raises(OSError):
        getattr(module, save)(config if name == "lpm_pvpi" else str(config), {"bme280": {}})

    assert config.read_bytes() == original
    assert [p.name for p in tmp_path.iterdir()] == ["config.json"], "temp file left behind"


@pytest.mark.parametrize(
    ("name", "save"), [("lpm_pvpi", "save_sensor_config"), ("low_power_mode", "save_config")]
)
def test_config_write_replaces_file(
    stub_serial: None, tmp_path: Path, name: str, save: str
) -> None:
    module = import_power(name)
    config = tmp_path / "config.json"
    config.write_text('{"bme280": {"enabled": true}}', encoding="utf-8")

    target = config if name == "lpm_pvpi" else str(config)

    getattr(module, save)(target, {"bme280": {"enabled": False}})

    assert json.loads(config.read_text(encoding="utf-8")) == {"bme280": {"enabled": False}}
    assert [p.name for p in tmp_path.iterdir()] == ["config.json"]


def test_mppt_monitor_reads_thresholds_from_config() -> None:
    source = (POWER_DIR / "low_power_mode.py").read_text(encoding="utf-8")

    assert '_lpm["voltage_off_threshold"]' in source
    assert '_lpm["voltage_on_threshold"]' in source


def test_mppt_low_power_round_trip_keeps_config_valid(stub_serial: None, tmp_path: Path) -> None:
    module = import_power("low_power_mode")
    config = tmp_path / "config.json"
    original = {
        "global": {"node_id": "bench"},
        "low_power_mode": {"voltage_off_threshold": 11.8, "voltage_on_threshold": 12.4},
        "bme280": {"enabled": True},
        "anemometer": {"enabled": False},
    }
    config.write_text(json.dumps(original), encoding="utf-8")

    assert module.ensure_low_power_state(str(config)) is False
    assert module.enter_low_power(str(config)) == ["bme280"]
    low = json.loads(config.read_text(encoding="utf-8"))
    assert low["bme280"]["enabled"] is False
    assert low["low_power_mode"]["low_power_active"] is True

    assert module.restore_low_power_sensors(str(config)) == ["bme280"]
    restored = json.loads(config.read_text(encoding="utf-8"))
    assert restored["bme280"]["enabled"] is True
    assert restored["anemometer"]["enabled"] is False
    assert restored["low_power_mode"]["voltage_off_threshold"] == 11.8
    assert restored["low_power_mode"]["voltage_on_threshold"] == 12.4
