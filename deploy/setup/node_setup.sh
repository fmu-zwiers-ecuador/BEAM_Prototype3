#!/usr/bin/env bash
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/role_setup.sh"
prepare_role node "$@"

for group in spi i2c gpio dialout video render; do
  if getent group "$group" >/dev/null; then
    usermod -aG "$group" pi
  fi
done
raspi-config nonint do_i2c 0
raspi-config nonint do_spi 0
"$setup_dir/audio_permissions.sh"

if [[ "$lora_enabled" == false ]]; then
  if [[ "$configure_network" == true ]] || ! systemctl cat batman.service >/dev/null 2>&1; then
    bash "$network_dir/batman/install_batman.sh"
  fi
  if [[ "$configure_network" == true ]] || ! systemctl cat mesh-boot.service >/dev/null 2>&1; then
    bash "$network_dir/NodeInternet_Setup.sh"
  fi
  systemctl enable --now batman.service mesh-boot.service mesh-timesync.service
  systemctl enable --now ssh.service
fi

install_usb_helper
rule=$(mktemp /etc/sudoers.d/.beamnode-usb.XXXXXX)
trap 'rm -f "$rule"' EXIT
printf 'pi ALL=(root) NOPASSWD: %s ""\n' "$usb_helper" > "$rule"
chmod 0440 "$rule"
visudo -cf "$rule"
mv -fT "$rule" /etc/sudoers.d/beamnode-usb-setup
retire_usb_rule beamnode-node-usb-backup
visudo -c

systemd-analyze verify "$unit_dir/beamnode.service"
"$unit_dir/crontabs.sh" node
configure_lora node

for unit in beam-motion-merge.service motio_camera.service low_power_mode.service lpm_pvpi.service; do
  disable_existing_unit "$unit"
done

install -m 0644 "$unit_dir/beamnode.service" /etc/systemd/system/beamnode.service
systemctl daemon-reload
systemctl enable beamnode.service
systemctl restart beamnode.service
systemctl is-active beamnode.service
