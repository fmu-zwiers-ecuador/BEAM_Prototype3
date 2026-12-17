# Network deployment

Temporary network, gateway, and update scripts, kept here until Ansible takes
ownership of them. Scripts refer to this directory on a Pi as
`/home/pi/BEAM_Prototype3/deploy/network/`.

| File | Purpose |
|---|---|
| `repull.sh` | Deletes and re-clones the repository on `main` |
| `wlan0.sh` | Standalone Wi-Fi setup helper |
| `wlan1.sh`, `wpa_supplicant-wlan1.conf` | Supervisor uplink setup and FMU profile template, run by `deploy/setup/supervisor_setup.sh` |
| `NodeInternet_Setup.sh` | Node gateway and mesh boot (`mesh-boot.service`, `mesh-timesync.service`); run once by hand |
| `SupervisorGateway_Setup.sh` | Supervisor gateway |
| `set_internetservice.sh` | Installs the internet restart and monitor services |
| `monitor_internet.sh`, `restart_internet.sh` | Supervisor internet watchdog |
| `batman/` | BATMAN mesh install and start scripts, plus `batctl_translate.py` |

Supervisor setup prompts for the FMU profile values locally or reuses the
installed profile under `/etc/wpa_supplicant/`. The packaged
`wpa_supplicant@wlan1.service` and `beam-supervisor-uplink.service` own Wi-Fi
authentication and DHCP for `wlan1`.

`batman.service` is in `deploy/systemd/`, and the mesh documentation is in
`docs/mesh/`.
