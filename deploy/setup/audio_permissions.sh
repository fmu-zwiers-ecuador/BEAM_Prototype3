#!/usr/bin/env bash
set -euo pipefail

if (( EUID != 0 )); then
  echo "Run $0 with sudo." >&2
  exit 1
fi

# The OS assigns ALSA devices to the audio group, including after hotplug.
usermod -aG audio pi

# Read the same output settings as the recorder and create the directory as pi.
runuser -u pi -- /usr/bin/python3 - /home/pi/BEAM_Prototype3/config/config.json <<'PY'
import json
import os
import sys
from pathlib import Path

config = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
output = Path(config["global"]["base_dir"]) / config["audio"].get("directory", "audio")
output.mkdir(parents=True, exist_ok=True)
if not os.access(output, os.W_OK | os.X_OK):
    raise SystemExit(f"The pi service user cannot write to {output}")
PY
