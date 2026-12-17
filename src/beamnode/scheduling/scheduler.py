############## SCHEDULER.PY - BEAM PROJECT - GABRIEL GONZALEZ - Jackson Roberts - OCT 2025 ##################
## This script should schedule times for data collection from all sensors: AHT, Audio,   ##
## BME280, and TSL2591.                                                                  ##
###########################################################################################


import json
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from beamnode.paths import CONFIG_JSON, sensor_script

EASTERN_TZ = ZoneInfo("America/New_York")

LOG_FILE = Path("/home/pi/logs/scheduler.log")

SUDO_SENSORS = {}

DEFAULT_SENSOR_TIMEOUT_SEC = 30
DEFAULT_AUDIO_DURATION_SEC = 10
AUDIO_TIMEOUT_BUFFER_SEC = 30


def log(msg):
    ts = datetime.now(EASTERN_TZ).strftime("%Y-%m-%d %H:%M:%S %Z")
    line = f"[{ts}] {msg}"
    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(line + "\n")
    print(line)


def load_config():
    """Load frequency configuration for all sensors."""
    with CONFIG_JSON.open(encoding="utf-8") as f:
        return json.load(f)


def find_sensor_script(sensor, params):
    """Find the Python script inside each sensor’s directory."""
    if not isinstance(params, dict):
        log(f"[WARN] Invalid config for sensor '{sensor}'")
        return None

    script_name = params.get("script_name")
    if not script_name:
        log(f"[WARN] Missing script_name for sensor '{sensor}'")
        return None

    script_path = sensor_script(sensor, script_name)
    if not script_path.parent.is_dir():
        log(f"[WARN] Directory not found for sensor '{sensor}' ({script_path.parent})")
        return None

    if script_path.is_file():
        return script_path

    log(f"[WARN] No .py script found in '{script_path.parent}'")
    return None


def get_sensor_timeout(sensor, params):
    """Return the maximum runtime for one scheduled sensor invocation."""
    if sensor == "audio":
        duration_sec = params.get("duration_sec", DEFAULT_AUDIO_DURATION_SEC)
        if (
            isinstance(duration_sec, bool)
            or not isinstance(duration_sec, (int, float))
            or duration_sec <= 0
        ):
            log(
                f"[WARN] Invalid duration_sec for sensor '{sensor}': "
                f"{duration_sec!r}; using {DEFAULT_AUDIO_DURATION_SEC} seconds"
            )
            duration_sec = DEFAULT_AUDIO_DURATION_SEC
        default_timeout = duration_sec + AUDIO_TIMEOUT_BUFFER_SEC
    else:
        default_timeout = DEFAULT_SENSOR_TIMEOUT_SEC

    configured_timeout = params.get("timeout_sec")
    if configured_timeout is None:
        return default_timeout

    if (
        isinstance(configured_timeout, bool)
        or not isinstance(configured_timeout, (int, float))
        or configured_timeout <= 0
    ):
        log(
            f"[WARN] Invalid timeout_sec for sensor '{sensor}': "
            f"{configured_timeout!r}; using {default_timeout} seconds"
        )
        return default_timeout

    return configured_timeout


def run_sensor_once(sensor, params=None):
    """Run the sensor’s Python script once."""
    if params is None:
        params = load_config().get(sensor, {})

    script_path = find_sensor_script(sensor, params)
    if not script_path:
        return

    log(f"[INFO] Running {sensor} at {datetime.now(EASTERN_TZ).strftime('%H:%M:%S %Z')}")
    cmd = [sys.executable, str(script_path)]
    if sensor in SUDO_SENSORS:
        cmd.insert(0, "sudo")

    timeout_sec = get_sensor_timeout(sensor, params)
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
    except subprocess.TimeoutExpired:
        log(
            f"[ERROR] {sensor} timed out after {timeout_sec} seconds; "
            "continuing scheduler."
        )
        return

    # You can log result.stdout/result.stderr here if needed
    if result.returncode == 0:
        log(f"[INFO] {sensor} finished successfully.")
    else:
        log(f"[ERROR] {sensor} exited with code {result.returncode}")
        log(result.stderr)


def scheduler_loop():
    log("[INFO] Frequency-based Scheduler started")
    config = load_config()

    # Initialize last run times to "now" so they don't all start instantly
    now = datetime.now(EASTERN_TZ)
    last_run_times = dict.fromkeys(config, now)

    while True:
        now = datetime.now(EASTERN_TZ)
        config = load_config()  # reload in case user updates config.json

        for sensor, params in config.items():
            freq_min = params.get("frequency")
            enabled = params.get("enabled", True)
            if freq_min is None or not enabled:
                continue  # skip if no frequency defined
            last_run = last_run_times.setdefault(sensor, now)
            next_run = last_run + timedelta(minutes=freq_min)

            if now >= next_run:
                run_sensor_once(sensor, params)
                last_run_times[sensor] = datetime.now(EASTERN_TZ)
            time.sleep(1)  # brief sleep to avoid tight loop

        time.sleep(5)  # check every 5 seconds


def main():
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        Path("/home/pi/data").mkdir(parents=True, exist_ok=True)
        Path("/home/pi/shipping").mkdir(parents=True, exist_ok=True)

        now = datetime.now(EASTERN_TZ)
        start_time = (now + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
        log(f"[INFO] Scheduler will start at {start_time.strftime('%H:%M:%S')}")
        while datetime.now(EASTERN_TZ) < start_time:
            time.sleep(1)
        scheduler_loop()
    except KeyboardInterrupt:
        log("\n[INFO] Scheduler shutting down gracefully.")


if __name__ == "__main__":
    main()
