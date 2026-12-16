"""Verify launcher paths and supervision without using node hardware."""

import json
import os
import sys
from datetime import datetime, timedelta
from subprocess import CompletedProcess
from types import SimpleNamespace
from unittest.mock import Mock, call, mock_open

import pytest

from beamnode import paths
from beamnode.cli import launcher


@pytest.mark.parametrize(
    "path",
    [
        launcher.DETECT_PATH,
        launcher.SCHEDULER_PATH,
        launcher.SHIPPING_PATH,
        launcher.MOTION_TRIGGER_PATH,
        launcher.MOTION_MERGE_WORKER_PATH,
        launcher.LORA_TIME_REQUEST_PATH,
        launcher.LOW_POWER_BACKENDS["mppt"]["path"],
        launcher.LOW_POWER_BACKENDS["pvpi"]["path"],
    ],
    ids=lambda path: path.name,
)
def test_python_target_exists_in_checkout(path):
    assert path.is_file(), path


@pytest.fixture
def node(monkeypatch):
    config = {
        "global": {"lora_enabled": False},
        "camera": {"enabled": True},
        "motion_capture": {"enabled": True, "merge_worker_enabled": True},
        "low_power_mode": {"enabled": True},
        "lpm_pvpi": {"enabled": False},
    }
    clock = SimpleNamespace(current=datetime(2026, 12, 15, 12))
    mock_datetime = Mock(wraps=datetime)
    mock_datetime.now.side_effect = lambda tz=None: clock.current.replace(tzinfo=tz)
    sleep = Mock(side_effect=KeyboardInterrupt)
    exists = Mock(return_value=True)
    open_file = mock_open()
    open_file.return_value.read.side_effect = lambda: json.dumps(config)
    run = Mock(
        side_effect=lambda args, **kwargs: CompletedProcess(
            args, 3 if args[0] == "systemctl" else 0, "", ""
        )
    )

    children = {}

    def spawn(args, **kwargs):
        child = Mock()
        child.poll.return_value = None
        children.setdefault(args[1], []).append(child)
        return child

    popen = Mock(side_effect=spawn)
    log = Mock()
    monkeypatch.setattr(launcher, "config", config)
    monkeypatch.setattr(launcher, "datetime", mock_datetime)
    monkeypatch.setattr(launcher, "time", SimpleNamespace(sleep=sleep))
    monkeypatch.setattr(
        launcher,
        "os",
        SimpleNamespace(path=SimpleNamespace(exists=exists, join=os.path.join)),
    )
    monkeypatch.setattr(launcher, "open", open_file, raising=False)
    monkeypatch.setattr(launcher, "ensure_log_file", Mock())
    monkeypatch.setattr(launcher, "log", log)
    monkeypatch.setattr(launcher, "log_shipping", Mock())
    monkeypatch.setattr(
        launcher,
        "subprocess",
        SimpleNamespace(
            run=run,
            Popen=popen,
            DEVNULL=launcher.subprocess.DEVNULL,
            TimeoutExpired=launcher.subprocess.TimeoutExpired,
        ),
    )
    return SimpleNamespace(
        config=config,
        clock=clock,
        sleep=sleep,
        exists=exists,
        open_file=open_file,
        run=run,
        popen=popen,
        children=children,
        log=log,
    )


@pytest.mark.parametrize(
    ("config_key", "filename"),
    [("low_power_mode", "low_power_mode.py"), ("lpm_pvpi", "lpm_pvpi.py")],
)
def test_startup_runs_required_scripts_from_shared_paths(node, config_key, filename):
    node.config["global"]["lora_enabled"] = True
    for key in ("low_power_mode", "lpm_pvpi"):
        node.config[key]["enabled"] = key == config_key

    assert launcher.main() == 0

    root = paths.REPO_ROOT
    package = root / "src" / "beamnode"
    node.open_file.assert_any_call(root / "config" / "config.json", "r")
    assert [entry.args[0] for entry in node.run.call_args_list[:3]] == [
        ["sudo", "-n", "bash", root / "deploy" / "setup" / "set_node_usb_backup_permissions.sh"],
        [sys.executable, package / "cli" / "detect.py"],
        [sys.executable, package / "transport" / "lora" / "node_time_request.py"],
    ]
    assert [entry.args[0] for entry in node.popen.call_args_list] == [
        [sys.executable, package / "scheduling" / "scheduler.py"],
        [
            sys.executable,
            package / "motion" / "motion_merge_worker.py",
            "--watch",
            "--queue-dir",
            os.path.join("/home/pi/data", "motion_events"),
            "--poll-sec",
            "5",
        ],
        [sys.executable, package / "motion" / "beam_motion_trigger.py"],
        [sys.executable, package / "power" / filename],
    ]
    for (child,) in node.children.values():
        child.terminate.assert_called_once_with()
        child.wait.assert_called_once_with(timeout=10)


def test_missing_scheduler_logs_its_path_and_exits(node):
    missing = paths.REPO_ROOT / "src/beamnode/scheduling/scheduler.py"
    node.exists.side_effect = lambda path: path != missing

    assert launcher.main() == 1
    node.log.assert_any_call(f"CRITICAL ERROR: Scheduler script missing at {missing}")
    node.popen.assert_not_called()


@pytest.mark.parametrize(
    ("missing", "message"),
    [
        (launcher.DETECT_PATH, "ERROR: File not found at"),
        (launcher.LORA_TIME_REQUEST_PATH, "ERROR: LoRa Time Request script missing at"),
        (launcher.MOTION_TRIGGER_PATH, "ERROR: Motion trigger script missing at"),
        (launcher.MOTION_MERGE_WORKER_PATH, "ERROR: Motion merge worker missing at"),
        (launcher.LOW_POWER_BACKENDS["mppt"]["path"], "ERROR: Low-power script missing for mppt:"),
        (launcher.NODE_USB_BACKUP_PERMISSIONS_PATH, "USB backup permission setup script missing:"),
    ],
    ids=["detection", "lora", "motion-trigger", "merge-worker", "low-power", "usb-setup"],
)
def test_missing_optional_target_is_logged_and_skipped(node, missing, message):
    node.config["global"]["lora_enabled"] = True
    node.exists.side_effect = lambda path: path != missing

    assert launcher.main() == 0

    node.log.assert_any_call(f"{message} {missing}")
    assert all(missing not in entry.args[0] for entry in node.run.call_args_list)
    assert missing not in node.children
    assert len(node.children[launcher.SCHEDULER_PATH]) == 1


@pytest.mark.parametrize("enabled", [False, True])
def test_low_power_requires_exactly_one_enabled_backend(node, enabled):
    node.config["low_power_mode"]["enabled"] = enabled
    node.config["lpm_pvpi"]["enabled"] = enabled

    assert launcher.start_low_power_monitor_async() is None
    node.popen.assert_not_called()
    if enabled:
        assert "Multiple low-power backends enabled" in node.log.call_args.args[0]


@pytest.mark.parametrize(
    "child_path",
    [
        launcher.SCHEDULER_PATH,
        launcher.MOTION_TRIGGER_PATH,
        launcher.MOTION_MERGE_WORKER_PATH,
    ],
    ids=["scheduler", "motion-trigger", "merge-worker"],
)
def test_restarts_only_the_exited_child(node, child_path):
    def sleep(seconds):
        if node.sleep.call_count == 1:
            node.children[child_path][0].poll.return_value = 1
        elif seconds == 10:
            raise KeyboardInterrupt

    node.sleep.side_effect = sleep

    assert launcher.main() == 0

    assert node.sleep.call_args_list == [call(10), call(5), call(10)]
    exited, replacement = node.children[child_path]
    exited.terminate.assert_not_called()
    replacement.terminate.assert_called_once_with()
    assert all(len(children) == 1 for path, children in node.children.items() if path != child_path)


def test_stops_merge_worker_when_its_config_flag_is_disabled(node):
    def sleep(seconds):
        assert seconds == 10
        if node.sleep.call_count == 1:
            node.config["motion_capture"]["merge_worker_enabled"] = False
        else:
            raise KeyboardInterrupt

    node.sleep.side_effect = sleep

    assert launcher.main() == 0

    (worker,) = node.children[launcher.MOTION_MERGE_WORKER_PATH]
    worker.terminate.assert_called_once_with()
    node.log.assert_any_call("Motion merge worker no longer enabled by config; stopping it")


@pytest.mark.parametrize("lora_enabled", [False, True])
def test_shipping_once_at_1300_only_when_lora_is_disabled(node, lora_enabled):
    node.clock.current = datetime(2026, 12, 15, 13)
    node.config["global"]["lora_enabled"] = lora_enabled

    def advance_clock(seconds):
        node.clock.current += timedelta(seconds=seconds)
        if node.clock.current.minute >= 1:
            raise KeyboardInterrupt

    node.sleep.side_effect = advance_clock

    assert launcher.main() == 0

    shipping = paths.REPO_ROOT / "src/beamnode/storage/shipping.py"
    shipping_calls = [
        entry.args[0] for entry in node.run.call_args_list if shipping in entry.args[0]
    ]
    if lora_enabled:
        assert shipping_calls == []
    else:
        assert shipping_calls == [[sys.executable, shipping]]
        assert node.sleep.call_args_list[0] == call(31)
