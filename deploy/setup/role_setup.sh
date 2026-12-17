# Common functions for the node and supervisor installers.

checkout=/home/pi/BEAM_Prototype3
setup_dir="$checkout/deploy/setup"
unit_dir="$checkout/deploy/systemd"
network_dir="$checkout/deploy/network"
python=/home/pi/.venvs/beamnode/bin/python
usb_helper=/usr/local/sbin/beamnode-usb-backup-permissions

prepare_role() {
  local role=$1
  shift
  local install_packages=true
  configure_network=false

  for option in "$@"; do
    case "$option" in
      --skip-packages) install_packages=false ;;
      --configure-network) configure_network=true ;;
      *) echo "Usage: $0 [--skip-packages] [--configure-network]" >&2; exit 2 ;;
    esac
  done

  if (( EUID != 0 )); then
    echo "Run $0 with sudo." >&2
    exit 1
  fi
  if [[ "$(realpath "$(dirname "$0")")" != "$setup_dir" ]]; then
    echo "Install from the pi-owned checkout at $checkout." >&2
    exit 1
  fi

  "$setup_dir/set_script_permissions.sh"
  lora_enabled=$(runuser -u pi -- /usr/bin/python3 -I - "$checkout/config/config.json" <<'PY'
import json
import sys
from pathlib import Path

config = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
enabled = config["global"]["lora_enabled"]
if not isinstance(enabled, bool):
    raise SystemExit("global.lora_enabled must be true or false")
print("true" if enabled else "false")
PY
  )

  if [[ "$install_packages" == true ]]; then
    local packages=(python3-venv python3-pip rsync openssh-client cron sudo tzdata)
    if [[ "$role" == node ]]; then
      packages+=(python3-pyaudio portaudio19-dev python3-picamera2 python3-spidev
        python3-rpi.gpio python3-gpiozero alsa-utils i2c-tools openssh-server)
    else
      packages+=(wpasupplicant dhcpcd-base)
    fi
    if [[ "$role" == supervisor || "$lora_enabled" == false ]]; then
      packages+=(batctl iw rfkill chrony)
    fi
    apt-get update
    apt-get install -y "${packages[@]}"
    if [[ "$role" == supervisor ]]; then
      # BATMAN setup may drop the uplink used for package downloads.
      bash "$network_dir/SupervisorGateway_Setup.sh" --packages-only
    fi

    runuser -u pi -- /usr/bin/python3 -m venv --system-site-packages "${python%/bin/python}"
    if [[ "$role" == node ]]; then
      runuser -u pi -- "$python" -m pip install -e "$checkout[node]" \
        adafruit-circuitpython-bme280 adafruit-circuitpython-bme680 \
        adafruit-circuitpython-tsl2591 adafruit-circuitpython-ahtx0
    else
      runuser -u pi -- "$python" -m pip install -e "$checkout"
    fi
    if [[ "$lora_enabled" == true ]]; then
      runuser -u pi -- "$python" -m pip install -r "$setup_dir/lora_packages.txt"
    fi
  fi

  local imports='import beamnode.paths, dotenv'
  if [[ "$role" == node ]]; then
    imports+=', picamera2, spidev, pyaudio, serial, RPi.GPIO, gpiozero, smbus2'
  fi
  if [[ "$lora_enabled" == true ]]; then
    imports+=', adafruit_rfm9x, board, busio'
  fi
  if ! runuser -u pi -- "$python" -c "$imports"; then
    echo "Install the $role Python dependencies in ${python%/bin/python} and rerun setup." >&2
    exit 1
  fi
}

configure_lora() {
  local role=$1 unit script
  if [[ "$role" == node ]]; then
    unit=lora-node-send.service
    script=node_send.py
  else
    unit=lora-supervisor-receive.service
    script=supervisor_receive.py
  fi

  # The standalone LoRa installer also supports a system-Python deployment.
  # For a role install, its systemd service uses the same interpreter as BEAM.
  local dropin="/etc/systemd/system/$unit.d"
  install -d -m 0755 "$dropin"
  printf '[Service]\nExecStart=\nExecStart=%s %s/src/beamnode/transport/lora/%s\n' \
    "$python" "$checkout" "$script" > "$dropin/beamnode-python.conf"
  "$setup_dir/install_lora_automation.sh" "$role"
}

install_usb_helper() {
  local staged
  staged=$(mktemp /usr/local/sbin/.beamnode-usb.XXXXXX)
  install -o root -g root -m 0755 "$setup_dir/set_node_usb_backup_permissions.sh" "$staged"
  mv -fT "$staged" "$usb_helper"
}

retire_usb_rule() {
  local name=$1
  local rule="/etc/sudoers.d/$name"
  local backup
  if [[ -f "$rule" ]]; then
    install -d -m 0700 /var/backups/beamnode-sudoers
    backup=$(mktemp "/var/backups/beamnode-sudoers/$name.XXXXXX")
    cat "$rule" > "$backup"
    rm "$rule"
    echo "Saved the superseded sudoers rule to $backup"
  fi
}

disable_existing_unit() {
  local unit=$1
  if [[ "$(systemctl show -p LoadState --value "$unit")" == loaded ]]; then
    systemctl disable --now "$unit"
  fi
}
