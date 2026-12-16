#!/usr/bin/env bash
set -euo pipefail

if (( EUID != 0 )); then
  echo "Run $0 with sudo." >&2
  exit 1
fi

checkout=/home/pi/BEAM_Prototype3
runuser -u pi -- mkdir -p /home/pi/data /home/pi/shipping /home/pi/logs

for directory in /home/pi/data /home/pi/shipping /home/pi/logs "$checkout/config"; do
  if ! runuser -u pi -- test -w "$directory"; then
    echo "The pi service user needs write access to $directory." >&2
    exit 1
  fi
done

for file in "$checkout/config/config.json" "$checkout/config/node_states.json"; do
  if ! runuser -u pi -- test -w "$file"; then
    echo "The pi service user needs write access to $file." >&2
    exit 1
  fi
done
