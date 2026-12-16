# Sensor scheduler

The scheduler waits until the next hour in `America/New_York`, then starts
counting each sensor's configured interval in minutes. It reloads
`config/config.json` on each pass and pauses for five seconds between passes.
Enabled sensors with a `frequency` run when their interval elapses. The
scheduler records the time of each attempt after the script returns or times
out. Sections without a `frequency`, including camera, motion, and power
settings, are outside the scheduler.

The scheduler resolves `script_name` inside `src/beamnode/sensors/<section>/`.
All `atlas_*` sections resolve through the shared `src/beamnode/sensors/atlas_sci/`
directory. The `directory` setting specifies sensor output, independently of
where the scheduler finds the script. See the [configuration guide](../configuration/config-json.md).

## Sensor timeouts

Each scheduled sensor can define an optional positive numeric `timeout_sec` in
its `config.json` section. An explicit value always takes precedence.

- Scheduled sensors other than audio default to 30 seconds.
- Scheduled audio without `timeout_sec` uses `duration_sec + 30` seconds so the
  recorder has time to finish and write its output. Missing or invalid
  `duration_sec` falls back to 10 seconds for this calculation.
- Invalid or non-positive timeout values are logged and replaced by the
  applicable default.

If a sensor exceeds its timeout, the scheduler logs the failure and continues to
the next sensor. The timed-out sensor remains on its normal frequency schedule.

## Bench verification

On a non-deployed Pi, stop any service or cron launcher that could start a
second scheduler. Back up `config/config.json`, enable one attached sensor, and
set its `frequency` to a short interval such as one minute. Run from the
checkout with the node environment active.

```sh
python3 src/beamnode/scheduling/scheduler.py
```

After the next hour and the configured interval have elapsed, confirm that
`/home/pi/logs/scheduler.log` shows a successful run and a reading appears
under `/home/pi/data/<configured-directory>/` with the default base directory.
Use a short `timeout_sec` for a test invocation that exceeds it and verify
that the log records the timeout and later readings continue. Confirm that
only one scheduler process ran, restore the original configuration and
launcher state, and record the Pi name and sensor in the pull request.
