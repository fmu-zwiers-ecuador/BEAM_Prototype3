# Configuration examples

During the port, node scripts read the checked-in defaults in
[`config.json`](config.json). Apply node-specific settings on the Pi and keep
those changes local. See the [configuration guide](../docs/configuration/config-json.md)
for scheduler fields.

Runtime node settings will move to `/etc/beamnode/`, with detected inventory
and live state under `/var/lib/beamnode/`.

The example files remain intentionally empty until the typed configuration
schema is implemented.
