import json
import subprocess
import sys
import unittest
from datetime import datetime, timedelta
from unittest.mock import call, patch

from beamnode import paths
from beamnode.scheduling import scheduler


class SchedulerTimeoutTests(unittest.TestCase):
    def test_scheduler_uses_prototype3_paths(self):
        self.assertEqual(scheduler.CONFIG_JSON, paths.CONFIG_JSON)
        self.assertEqual(
            scheduler.load_config(),
            json.loads(paths.CONFIG_JSON.read_text(encoding="utf-8")),
        )

    def test_atlas_script_uses_shared_directory_override(self):
        params = {"script_name": "log_atlas_ph.py"}
        expected = paths.SENSORS_DIR / "atlas_sci" / "log_atlas_ph.py"

        self.assertEqual(scheduler.find_sensor_script("atlas_ph", params), expected)

    def test_lpm_script_name_is_lowercase(self):
        config = scheduler.load_config()
        self.assertEqual(config["lpm_pvpi"]["script_name"], "lpm_pvpi.py")
        self.assertNotIn("frequency", config["lpm_pvpi"])

    def test_polling_skips_disabled_sensors_and_motion_settings(self):
        config = scheduler.load_config()
        self.assertFalse(config["motion_audio"]["enabled"])
        self.assertFalse(config["motion_capture"]["enabled"])
        self.assertFalse(config["camera"]["enabled"])
        config["motion_audio"]["enabled"] = True
        config["motion_capture"]["enabled"] = True
        config["camera"]["enabled"] = True
        config["bme280"].update(enabled=True, frequency=1)
        start = datetime(2026, 1, 1, 12, tzinfo=scheduler.EASTERN_TZ)
        due = start + timedelta(hours=1)

        def stop_after_first_poll(seconds):
            if seconds == 5:
                raise KeyboardInterrupt

        with (
            patch.object(scheduler, "load_config", return_value=config),
            patch.object(scheduler, "datetime") as clock,
            patch.object(scheduler.time, "sleep", side_effect=stop_after_first_poll),
            patch.object(scheduler, "run_sensor_once") as run,
            patch.object(scheduler, "log"),
        ):
            clock.now.side_effect = [start, due, due]
            with self.assertRaises(KeyboardInterrupt):
                scheduler.scheduler_loop()

        run.assert_called_once_with("bme280", config["bme280"])

    def test_non_audio_defaults_to_30_seconds(self):
        self.assertEqual(scheduler.get_sensor_timeout("bme280", {}), 30)

    def test_audio_timeout_is_duration_plus_30(self):
        self.assertEqual(
            scheduler.get_sensor_timeout("audio", {"duration_sec": 300}),
            330,
        )

    def test_explicit_timeout_overrides_audio_duration(self):
        self.assertEqual(
            scheduler.get_sensor_timeout(
                "audio",
                {"duration_sec": 300, "timeout_sec": 45},
            ),
            45,
        )

    def test_invalid_timeout_logs_warning_and_uses_default(self):
        with patch.object(scheduler, "log") as log_mock:
            timeout_sec = scheduler.get_sensor_timeout(
                "audio",
                {"duration_sec": 300, "timeout_sec": 0},
            )

        self.assertEqual(timeout_sec, 330)
        log_mock.assert_called_once()
        self.assertIn("Invalid timeout_sec", log_mock.call_args.args[0])

    def test_timed_out_sensor_is_logged_and_later_sensor_runs(self):
        timeout = subprocess.TimeoutExpired([sys.executable, "/tmp/slow.py"], 1)
        completed = subprocess.CompletedProcess(
            [sys.executable, "/tmp/fast.py"],
            returncode=0,
            stdout="",
            stderr="",
        )

        with (
            patch.object(
                scheduler,
                "find_sensor_script",
                side_effect=["/tmp/slow.py", "/tmp/fast.py"],
            ),
            patch.object(
                scheduler.subprocess,
                "run",
                side_effect=[timeout, completed],
            ) as run_mock,
            patch.object(scheduler, "log") as log_mock,
        ):
            scheduler.run_sensor_once("slow", {"timeout_sec": 1})
            scheduler.run_sensor_once("fast", {})

        self.assertEqual(run_mock.call_count, 2)
        self.assertEqual(
            run_mock.call_args_list,
            [
                call(
                    [sys.executable, "/tmp/slow.py"],
                    capture_output=True,
                    text=True,
                    timeout=1,
                ),
                call(
                    [sys.executable, "/tmp/fast.py"],
                    capture_output=True,
                    text=True,
                    timeout=30,
                ),
            ],
        )
        self.assertTrue(
            any(
                "slow timed out after 1 seconds" in logged.args[0]
                for logged in log_mock.call_args_list
            )
        )
        self.assertTrue(
            any(
                "fast finished successfully" in logged.args[0]
                for logged in log_mock.call_args_list
            )
        )


if __name__ == "__main__":
    unittest.main()
