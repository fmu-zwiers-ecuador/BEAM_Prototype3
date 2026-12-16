# Node launcher

`beamnode.service` runs the launcher on the node. For a bench run, install
the package in the Python environment that has access to the node's hardware
dependencies. From the repository root, run
`python3 src/beamnode/cli/launcher.py`. The launcher finds repository files
through `beamnode.paths` and reads `config/config.json` after detection. It
runs Python children with the same interpreter.

| Step or child | When it runs | Where to look |
| --- | --- | --- |
| USB backup permissions | Runs the installed `/usr/local/sbin/beamnode-usb-backup-permissions` helper once at startup with `sudo -n`. A missing helper, timeout, or nonzero exit is logged and startup continues. | `/home/pi/logs/launcher.log` |
| Detection | Runs once before loading configuration. An unreadable config stops startup. | `/home/pi/logs/detect.log` and `/home/pi/logs/launcher.log` |
| Time sync and network readiness | With `global.lora_enabled`, sends the LoRa time request once. Otherwise it waits up to six minutes for a ping to the supervisor at `10.42.0.30`. | `/home/pi/logs/launcher.log` and `/home/pi/logs/time_request.log` for LoRa |
| Scheduler | Required at startup. The launcher checks for exits and attempts to restart it after five seconds. | `/home/pi/logs/scheduler.log` and `/home/pi/logs/launcher.log` |
| Motion trigger | Runs when `motion_capture.enabled` and `camera.enabled` are set and the node is out of low-power mode. | `/home/pi/logs/motion_output.log` |
| Motion merge worker | Runs when `motion_capture.enabled` and `motion_capture.merge_worker_enabled` are set and the node is out of low-power mode. It watches the configured motion event directory. | `/home/pi/logs/motion_video_processing.log` for stdout/stderr |
| Low-power monitor | Starts one backend when exactly one of `low_power_mode.enabled` or `lpm_pvpi.enabled` is set. Both enabled is a configuration error and neither backend starts. | `/home/pi/logs/low_power_mode_output.log` or `/home/pi/logs/lpm_pvpi_output.log` |
| Shipping | Runs synchronously if the launcher reaches the first 30 seconds of 13:00 Eastern with LoRa disabled. The launcher pauses for 31 seconds after the attempt to avoid a second launch in the same window. | `/home/pi/logs/shipping.log`, launcher log and inherited stdout/stderr |

The monitor normally polls every ten seconds. It reloads config to decide
whether to start or stop the motion children. A child exit triggers a restart
attempt while it is enabled. The monitor also retries a low-power backend
that exits after starting. Restart the launcher after changing the low-power
backend selection.

A missing child path is logged with the expected location. The launcher
requires the scheduler at startup. If a child repeatedly exits, check its
configured enable flags, the launcher and child logs, and whether the ported
script and its dependencies are installed.

## Bench recovery check

Use a non-deployed Pi with the sensors and power hardware for the cases you
want to verify. If the installed USB helper is absent, expect a warning in
`/home/pi/logs/launcher.log` and continued startup. The
[Pi setup guide](../deployment/initial-node-or-supervisor-setup.md) covers
installation and the writable USB mount check.

1. In a bench checkout, check out the PR commit and record its ID, the Pi model,
   and the attached hardware. Back up `config/config.json` outside the checkout
   because detection updates it. Use the bench supervisor at `10.42.0.30` for
   network-mode startup. Enable LoRa only for a bench run with the matching
   radio hardware and supervisor.
2. Record which launcher-related services, timers, and cron entries are active.
   Temporarily stop `beamnode.service` if present and pause anything else that
   starts a second copy of a launcher-managed process, including standalone
   motion and power services. Check for leftover processes before starting.
3. Use the node's Python 3.11+ environment with the hardware modules installed.
   For motion verification, attach the camera and PIR and set
   `motion_capture.merge_worker_enabled` to `true`. Detection sets the camera and
   motion enable flags. Keep low-power mode inactive for motion testing, and
   enable only the matching power backend if the bench Pi has power hardware.
   A fresh venv can inherit system-installed modules such as Picamera2. Install
   PortAudio development headers before building PyAudio if needed.

   ```sh
   python3 -m venv --system-site-packages .venv
   . .venv/bin/activate
   python -m pip install -e '.[node]'
   python -c 'import beamnode.paths, spidev, RPi.GPIO, serial, picamera2'
   python -u src/beamnode/cli/launcher.py
   ```
4. In a second terminal, confirm `detect.log` reports detection complete and
   `launcher.log` reaches the monitoring loop. Find the launcher PID with
   `pgrep -af 'cli/launcher[.]py'`. Use
   `ps --ppid "$launcher_pid" -o pid,ppid,stat,args` after setting
   `launcher_pid` to the PID you found. Record each child's command and PID.
   Expect one scheduler, one of each enabled motion child, and one power
   process if a backend is enabled.
5. Set `scheduler_pid` to the recorded scheduler PID and run
   `kill -TERM "$scheduler_pid"`. Check for exactly one replacement
   within about 15 seconds under normal polling, with the other PIDs stable.
   Repeat for the motion trigger and merge worker one at a time if enabled.
6. Press Ctrl-C in the launcher's terminal and check that the launcher and all
   recorded child PIDs have exited. Search by script name to check for
   duplicates or orphans. Restore the config backup and the original service,
   timer, and cron state.

Record the tested commit, hardware, before and after PIDs, and relevant log
lines in the PR. Shipping at 13:00 Eastern is covered by the mocked launcher
test. Schedule the supervision run outside that window unless the node is set
up to ship disposable bench data.
