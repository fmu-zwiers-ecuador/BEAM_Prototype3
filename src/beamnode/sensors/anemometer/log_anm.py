"""Log wind readings from the anemometer's Arduino over USB serial.

The port comes from ``anemometer.serial_port`` in config, or else from the
Arduino's USB id (see :mod:`beamnode.hardware.serial_ports`). Exit codes:

* 0: finished normally
* 1: config could not be read, or no single anemometer port was found
* 2: data was received but none of it was a valid anemometer line
  (usually another device, such as the Victron VE.Direct cable)
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from beamnode.hardware.serial_ports import SerialPortNotFound, resolve_anemometer_port
from beamnode.paths import CONFIG_JSON, REPO_ROOT

EASTERN_TZ = ZoneInfo("America/New_York")
REQUIRED_FIELDS = {"raw", "V", "wind_mph", "avg_mph"}
EXIT_OK, EXIT_NO_PORT, EXIT_NO_VALID_DATA = 0, 1, 2
_SHOWN_CHARS = 80


def parse_data_line(line):
    """Extract key=value pairs from a line using regex. Returns dict or None."""
    matches = re.findall(r'(\w+)=([-\d.]+)', line)
    if not matches:
        return None
    return {k: v for k, v in matches}


def _shown(line: str) -> str:
    """A printable, truncated form of a line, so binary data can't scramble the terminal."""
    text = repr(line[:_SHOWN_CHARS])
    return text + "..." if len(line) > _SHOWN_CHARS else text


def open_serial(device: str, baud_rate: int):
    import serial  # pyserial is in the "node" extra

    return serial.Serial(device, baud_rate, timeout=1)


def _error(message: str) -> None:
    print(f"ERROR: {message}", file=sys.stderr)


def main(config_path=CONFIG_JSON, comports=None) -> int:
    try:
        with open(config_path, "r") as f:
            config = json.load(f)
        anm_config = config["anemometer"]
        global_config = config.get("global", {})
    except (OSError, json.JSONDecodeError, KeyError) as e:
        _error(f"Cannot read anemometer config from {config_path}: {e}")
        return EXIT_NO_PORT

    try:
        choice = resolve_anemometer_port(anm_config, comports)
    except SerialPortNotFound as e:
        _error(str(e))
        return EXIT_NO_PORT

    # Directory and file for logs; without global.base_dir, data goes to <repo>/data
    project_root = str(REPO_ROOT)
    base_dir = global_config.get("base_dir", os.path.join(project_root, "data"))
    directory = os.path.join(base_dir, anm_config.get("directory", "anemometer"))
    os.makedirs(directory, exist_ok=True)
    file_name = anm_config.get("file_name", "wind_data.json")
    file_path = os.path.join(directory, file_name)

    # Auto-stop after this many seconds (None or 0 disables it)
    max_duration_seconds = anm_config.get("frequency_sec", 15)

    try:
        ser = open_serial(choice.device, choice.baud_rate)
    except Exception as e:
        _error(f"Cannot open anemometer port {choice.device}: {e}")
        return EXIT_NO_PORT
    print(f"Anemometer on {choice.device} at {choice.baud_rate} baud ({choice.source})")

    # Load existing data or start fresh
    try:
        with open(file_path, "r") as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        data = []

    received = valid = 0
    start_time = time.time()
    try:
        print("Logging wind data... (Ctrl+C to stop)")
        if max_duration_seconds:
            print(f" Auto-stop after: {max_duration_seconds}s")
        while True:
            if max_duration_seconds and (time.time() - start_time) >= max_duration_seconds:
                print(f"\nDuration limit reached ({max_duration_seconds}s). Stopping.")
                break

            raw_line = ser.readline()
            if not raw_line:  # read timed out with no bytes
                continue
            # Count before stripping: whitespace-only bytes are still data from the device.
            received += 1
            line = raw_line.decode('latin-1').strip().replace('\r', '')
            if not line:
                continue

            parts = parse_data_line(line)

            # skip lines that aren't key=value data
            if not parts:
                print(f"Skipping non-data line: {_shown(line)}")
                continue

            # skip lines missing required fields
            if not REQUIRED_FIELDS.issubset(parts.keys()):
                print(f"Skipping incomplete line (missing fields): {_shown(line)}")
                continue

            try:
                now_local = datetime.now(EASTERN_TZ)
                entry = {
                    "timestamp_eastern": now_local.strftime("%Y-%m-%d %H:%M:%S %Z"),
                    "raw": int(parts["raw"]),
                    "voltage": float(parts["V"]),
                    "wind_mph": float(parts["wind_mph"]),
                    "avg_mph": float(parts["avg_mph"])
                }
            except (ValueError, KeyError) as e:
                print(f"Parse error: {e} | line: {_shown(line)}")
                continue
            data.append(entry)
            valid += 1
            print(entry)
    except KeyboardInterrupt:
        print("\nStopped by user.")
    finally:
        # Only write file once on exit
        with open(file_path, "w") as f:
            json.dump(data, f, indent=2)
        print(f"Saved {len(data)} entries to {file_name}")
        ser.close()
        print("Serial port closed")

    if received and not valid:
        _error(
            f"Received {received} lines from {choice.device} but no valid anemometer lines; "
            "it is probably another device. Check anemometer.serial_port."
        )
        return EXIT_NO_VALID_DATA
    if not received:
        print(f"Warning: no data received from {choice.device}", file=sys.stderr)
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
