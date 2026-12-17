# BEAM node service

`beamnode.service` starts `src/beamnode/cli/launcher.py` as `pi` from the Prototype3 checkout. It uses `/home/pi/.venvs/beamnode/bin/python`, restarts after ten seconds on exit, and sends service output to journald. The launcher also writes application logs under `/home/pi/logs/`.

Run the [node setup](initial-node-or-supervisor-setup.md) to install and enable it. Setup installs the USB permissions helper under `/usr/local/sbin` and validates a sudoers rule for that exact command with no arguments. If the node is running without a backup drive, the launcher logs the missing volume and continues.

```sh
sudo systemctl cat beamnode.service
systemctl status beamnode.service
journalctl -u beamnode.service -b
sudo systemctl restart beamnode.service
```

The launcher supervises the scheduler and the enabled motion and power processes. See the [launcher architecture guide](../architecture/launcher.md) for child logs and the bench restart check.
