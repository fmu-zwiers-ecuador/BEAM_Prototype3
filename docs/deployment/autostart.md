# Start BEAM automatically

Run the [role installer](initial-node-or-supervisor-setup.md) to configure boot and scheduled jobs.

| Role | Job | Owner and schedule |
|---|---|---|
| Node | Scheduler, motion, power | `beamnode.service` runs the launcher, which starts and monitors the configured children. |
| Node | Network shipping | Launcher, daily at 13:00 Eastern when LoRa is disabled. |
| Node | LoRa send | `lora-node-send.timer` when LoRa is enabled, at the configured send time. |
| Node | USB backup | The supervisor pull requests a node-side copy. The old scheduled drive move is retired. |
| Supervisor | Node reachability | `beam-node-ping.timer` every ten minutes. |
| Supervisor | Retry queue | `retryqueue.timer` at 13:10 Eastern. |
| Supervisor | LoRa receive | `lora-supervisor-receive.service` when LoRa is enabled. |

`deploy/systemd/crontabs.sh` removes recognized BEAM jobs for the selected role from the `pi` and root crontabs and system cron files. It saves changed tables in `/var/backups/beamnode-cron/`. Review custom wrappers and schedules during the upgrade. To recover, inspect the backup and restore individual unrelated jobs as needed, keeping BEAM processes owned by systemd.

After a reboot, check `systemctl list-timers`, `systemctl status beamnode.service` on the node, and `journalctl -u retryqueue.service -b` on the supervisor. The reachability and retry units share a lock so that only one writes node state at a time.
