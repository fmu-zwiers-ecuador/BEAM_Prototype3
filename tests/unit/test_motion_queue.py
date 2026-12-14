import json
import logging
import runpy
import sys
from types import ModuleType

from beamnode.paths import PACKAGE_ROOT


def test_merge_job_becomes_visible_only_after_write(monkeypatch, tmp_path):
    # The queue writer does not need the Pi's hardware libraries or POSIX locks.
    gpiozero = ModuleType("gpiozero")
    gpiozero.Device = gpiozero.MotionSensor = object
    camera = ModuleType("camera_motion_capture")
    camera.MotionCameraCapture = object
    motion_logging = ModuleType("motion_logging")
    motion_logging.setup_motion_logger = logging.getLogger
    monkeypatch.setitem(sys.modules, "gpiozero", gpiozero)
    monkeypatch.setitem(sys.modules, "camera_motion_capture", camera)
    monkeypatch.setitem(sys.modules, "motion_logging", motion_logging)
    monkeypatch.setitem(sys.modules, "fcntl", ModuleType("fcntl"))
    trigger_path = PACKAGE_ROOT / "motion" / "beam_motion_trigger.py"
    queue_merge = runpy.run_path(str(trigger_path))["queue_video_audio_merge"]
    monkeypatch.setitem(queue_merge.__globals__, "VIDEO_PROCESSING_LOG_PATH", tmp_path / "merge.log")

    job_path = tmp_path / "combined.merge.json"
    output = tmp_path / "combined.mp4"
    original_dump = json.dump
    jobs_seen_during_write = []

    def dump_while_worker_polls(job, file, **kwargs):
        jobs_seen_during_write.extend(tmp_path.glob("*.merge.json"))
        original_dump(job, file, **kwargs)

    monkeypatch.setattr(json, "dump", dump_while_worker_polls)
    queue_merge(tmp_path / "video.mp4", tmp_path / "audio.wav", output, 10, 16, 1)

    assert jobs_seen_during_write == []
    assert json.loads(job_path.read_text(encoding="utf-8"))["final_output"] == str(output)
    assert set(tmp_path.iterdir()) == {job_path, tmp_path / "merge.log"}
