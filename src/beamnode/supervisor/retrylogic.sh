#!/usr/bin/env bash
set -euo pipefail

# Keep the old installer entry point usable during the switch from cron.
exec sudo -- /home/pi/BEAM_Prototype3/deploy/setup/set_retryservice.sh "$@"
