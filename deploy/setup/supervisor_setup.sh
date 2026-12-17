#!/usr/bin/env bash
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/role_setup.sh"
prepare_role supervisor "$@"

if [[ "$lora_enabled" == true ]]; then
  for group in spi gpio; do
    if getent group "$group" >/dev/null; then
      usermod -aG "$group" pi
    fi
  done
  raspi-config nonint do_spi 0
fi

if [[ "$configure_network" == true ]] || ! systemctl cat batman.service >/dev/null 2>&1; then
  echo "Use the supervisor mesh address (10.42.0.30/16 for the default installation)."
  bash "$network_dir/batman/install_batman.sh"
fi
if [[ "$configure_network" == true ]] || ! systemctl cat batman-gateway.service >/dev/null 2>&1; then
  bash "$network_dir/SupervisorGateway_Setup.sh" --skip-packages
fi
systemctl enable --now batman.service batman-gateway.service

uplink_status=0
bash "$network_dir/wlan1.sh" || uplink_status=$?
configure_lora supervisor
"$setup_dir/set_retryservice.sh"
if (( uplink_status != 0 )); then
  echo "The supervisor timers are installed. Supervisor setup stopped with a wlan1 uplink error." >&2
fi
exit "$uplink_status"
