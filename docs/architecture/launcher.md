# Node launcher

`beamnode.service` runs the launcher on the node. For a bench run, install
the package in the Python environment that has access to the node's hardware
dependencies. From the repository root, run
`python3 src/beamnode/cli/launcher.py`. The launcher finds repository files
through `beamnode.paths` and reads `config/config.json` after detection. It
runs Python children with the same interpreter.

| Step or child | When it runs | Where to look |
| --- | --- | --- |
| USB backup permissions | Runs once at startup with `sudo -n`. A missing script, timeout, or nonzero exit is logged and startup continues. | `/home/pi/logs/launcher.log` |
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

Run this check on a non-deployed Pi after the deployment port in [#11]
provides `deploy/setup/set_node_usb_backup_permissions.sh`. Stop
`beamnode.service` and any overlapping cron jobs or standalone motion and
power services before starting the launcher manually.

[#11]: https://github.com/fmu-zwiers-ecuador/BEAM_Prototype3/issues/11

1. Confirm detection runs and record the command and PID of each configured
   child. Confirm the selected low-power backend is the only one running.
2. Terminate the scheduler child. Check the launcher log and confirm one
   replacement PID appears within about 15 seconds under normal polling.
   Repeat the exit check for enabled motion and merge children.
3. Press Ctrl-C during monitoring. The launcher terminates its managed
   children and kills any that exceed the shutdown wait. Confirm the child
   PIDs are gone before restarting the service.
