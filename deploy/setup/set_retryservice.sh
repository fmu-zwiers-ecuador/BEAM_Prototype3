#!/usr/bin/env bash
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/role_setup.sh"
if (( EUID != 0 )); then
  echo "Run $0 with sudo." >&2
  exit 1
fi

"$setup_dir/set_script_permissions.sh"
install_usb_helper

units=(retryqueue.service retryqueue.timer beam-node-ping.service beam-node-ping.timer)
unit_files=()
for unit in "${units[@]}"; do
  unit_files+=("$unit_dir/$unit")
done
systemd-analyze verify "${unit_files[@]}"
"$unit_dir/crontabs.sh" supervisor
retire_usb_rule beamnode-usbmnt
retire_usb_rule beamdrive-mount
visudo -c

install -m 0644 "${unit_files[@]}" /etc/systemd/system/
systemctl daemon-reload
for timer in retryqueue.timer beam-node-ping.timer; do
  systemctl enable "$timer"
  systemctl restart "$timer"
done
systemctl list-timers retryqueue.timer beam-node-ping.timer --no-pager
