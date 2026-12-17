"""Print raw lines from the anemometer's Arduino.

Usage: python tests/hardware/check_anemometer.py [--port PATH] [--baud N]

--port is opened exactly as given, so either numbered device can be inspected.
Without --port, the port is chosen like the logger does: anemometer.serial_port
from config/config.json, else the single CH340 (1a86:7523) USB serial port.
"""

import argparse
import json
import sys

from beamnode.hardware.serial_ports import (
    DEFAULT_ANEMOMETER_BAUD,
    SerialPortChoice,
    SerialPortNotFound,
    resolve_anemometer_port,
)
from beamnode.paths import CONFIG_JSON


def load_anemometer_config():
    try:
        with open(CONFIG_JSON, "r") as f:
            return json.load(f).get("anemometer", {}) or {}
    except (OSError, json.JSONDecodeError):
        return {}


def choose_port(port, baud, anm_config, comports=None):
    """An explicit --port wins as typed; otherwise resolve like the logger."""
    anm_config = dict(anm_config or {})
    if baud:
        anm_config["baud_rate"] = baud
    if port:
        return SerialPortChoice(
            port, int(anm_config.get("baud_rate") or DEFAULT_ANEMOMETER_BAUD), "--port"
        )
    return resolve_anemometer_port(anm_config, comports)


def main():
    import serial  # pyserial is in the "node" extra

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", help="serial device, e.g. a /dev/serial/by-id/... path")
    parser.add_argument("--baud", type=int, help="baud rate (default: config or 9600)")
    args = parser.parse_args()

    try:
        choice = choose_port(args.port, args.baud, load_anemometer_config())
    except SerialPortNotFound as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1

    print(f"Opening {choice.device} at {choice.baud_rate} baud ({choice.source})")
    try:
        ser = serial.Serial(choice.device, choice.baud_rate, timeout=1)
    except serial.SerialException as e:
        print(f"Serial error: {e}", file=sys.stderr)
        return 1

    try:
        print("Reading anemometer data... (Ctrl+C to stop)")
        while True:
            line = ser.readline().decode("utf-8", errors="replace").strip()
            if line:
                print(line)
    except KeyboardInterrupt:
        print("\nStopped by user.")
    except serial.SerialException as e:
        print(f"\nSerial error: {e}")
    finally:
        ser.close()
        print("Serial port closed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
