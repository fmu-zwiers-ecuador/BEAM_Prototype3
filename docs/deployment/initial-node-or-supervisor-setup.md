# Set up a BEAM node or supervisor

Use Raspberry Pi OS Bookworm or newer with systemd, Python 3.11 or newer, and a `pi` account. Do the first install from a local console on a non-deployed Pi. The mesh installer may change the interface carrying your SSH session.

1. As `pi`, check out the deployable `main` branch at the service path. For a bench test, check out the commit under review instead.

   ```sh
   git clone --branch main https://github.com/fmu-zwiers-ecuador/BEAM_Prototype3.git /home/pi/BEAM_Prototype3
   cd /home/pi/BEAM_Prototype3
   ```

2. Back up `config/config.json`, `config/node_states.json`, and any queued data outside the checkout before upgrading. Set `global.lora_enabled` and the role-specific settings before setup. Leave local settings owned by `pi`.
3. From `deploy/setup`, run the installer for the role.

   ```sh
   cd /home/pi/BEAM_Prototype3/deploy/setup
   sudo ./node_setup.sh         # On the node
   sudo ./supervisor_setup.sh   # On the supervisor
   ```

   A fresh install needs Internet access for packages. When the packages and `/home/pi/.venvs/beamnode` are already ready, add `--skip-packages`. Setup configures missing mesh services and keeps an existing mesh configuration on rerun. Add `--configure-network` to rerun the network installers deliberately. Use the node's assigned mesh address and the matching SSID and frequency. The default gateway and launcher expect the supervisor at `10.42.0.30`.

   Supervisor setup installs gateway and Wi-Fi packages before starting BATMAN. With the `wlan1` adapter attached, it prompts for local FMU credentials, the campus CA certificate path, and the authentication server name if the profile is missing. It saves the profile as `/etc/wpa_supplicant/wpa_supplicant-wlan1.conf` with mode `0600`. For unattended setup, provide that file in advance. Setup leaves an existing configured profile in place. Once installed, the Wi-Fi and DHCP services start the uplink at boot.
4. On the supervisor, set `NAS_PATH` in the checkout's `.env`, and set up SSH keys for `pi` to reach each node and the NAS. Verify with `ssh -o BatchMode=yes pi@node1.local true` using an assigned node hostname. See the [shipping bench test](../shipping/bench-test.md).

## Hardware access

The node installer enables I²C and SPI, adds `pi` to the hardware groups provided by Raspberry Pi OS, and configures audio access and the recorder's output directory. Raspberry Pi OS assigns the audio group to ALSA devices as they appear. Check access as the service user with `sudo -u pi arecord -l`. The separate recorder invocation cleanup is tracked in [#48](https://github.com/fmu-zwiers-ecuador/BEAM_Prototype3/issues/48).

Give the intended USB volume on each Pi the label `BEAMdrive`. Supported filesystems are ext4, FAT, and exFAT. The USB helper mounts the labeled volume at `/mnt/beamnode-usb`. If a desktop or old mount configuration already mounted that volume elsewhere, inspect it with `findmnt` and unmount it before handing it to the service. Back up the volume first if it contains existing data. The node uses `shipping_archive/` and the supervisor uses `data/` on its own volume.

## Verify and recover

- On the node, run `systemctl cat beamnode.service`, `systemctl status beamnode.service`, and `journalctl -u beamnode.service -b`. Expect the launcher to reach its monitoring loop. Restart it after attaching a drive and confirm the log reports the expected mount. Run `findmnt --mountpoint /mnt/beamnode-usb`, then use `sudo -u pi mktemp /mnt/beamnode-usb/shipping_archive/.bench-XXXXXX` to verify that `pi` can create a file there. Remove the disposable probe after recording the result.
- On the supervisor, run `systemctl list-timers retryqueue.timer beam-node-ping.timer` and `sudo visudo -c`. With disposable data and a mounted backup volume, run `sudo systemctl start retryqueue.service`. Inspect `journalctl -u retryqueue.service -b` and `/home/pi/logs/queue.log`.
- For the supervisor uplink, run `sudo wpa_cli -i wlan1 status` and look for `wpa_state=COMPLETED`. Run `ip -4 route show default dev wlan1` to verify DHCP supplied a route. If either check fails, inspect `sudo journalctl -b -u wpa_supplicant@wlan1.service -u beam-supervisor-uplink.service`.
- Run setup a second time and reboot. Compare the installed units, timers, and crontabs for `pi` and root. Check `/etc/crontab` and `/etc/cron.d` for manually added schedules. Recognized old BEAM jobs are removed and their original tables are saved under `/var/backups/beamnode-cron/`. Other jobs and operator settings are preserved.
- If setup interrupts the network, use the local console and the [mesh guide](../mesh/batman-guide.md) to restore connectivity. Retain the configuration backup and logs until both roles recover on the bench.

For the PR, record the tested commit, Pi model and OS image, attached hardware, both setup runs, and service and timer output after reboot. On the installed Linux checkout, run:

```sh
cd /home/pi/BEAM_Prototype3
find deploy -type f -name '*.sh' -print0 | xargs -0 -n1 bash -n
sudo visudo -c
```

Run `systemd-analyze verify deploy/systemd/*.service deploy/systemd/*.timer` on the Linux supervisor with all deployment dependencies installed. On a node-only image, verify `deploy/systemd/beamnode.service` and its installed mesh or LoRa units.
