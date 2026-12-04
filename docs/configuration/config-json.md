# Node configuration

`config/config.json` holds shared node settings in `global` and individual
settings in top-level sections named for each sensor or feature. The
scheduler reads the following fields from each scheduled sensor section.

| Field | Meaning |
| --- | --- |
| `enabled` | Boolean that controls scheduling. Defaults to `true` when omitted. |
| `frequency` | Interval in minutes between attempts. A section without this field is outside the scheduler. |
| `script_name` | Filename in the sensor's script directory. The `atlas_*` scripts share `atlas_sci`. |
| `timeout_sec` | Optional positive number in seconds. Defaults to 30 for most sensors and `duration_sec + 30` for scheduled audio. |

The example below schedules BME280 every five minutes with a 15-second
timeout. Sensor scripts also read their own settings, such as `directory` and
`file_name` for output under `global.base_dir`.

```json
{
  "bme280": {
    "enabled": true,
    "frequency": 5,
    "script_name": "log_env_data.py",
    "timeout_sec": 15,
    "directory": "bme280",
    "file_name": "bme280.json"
  }
}
```

The ported camera and motion sections default to disabled and have no
`frequency`. The power monitors use their own configuration sections and
also run separately from the scheduler. The PV Pi monitor's script name is
`lpm_pvpi.py`.
