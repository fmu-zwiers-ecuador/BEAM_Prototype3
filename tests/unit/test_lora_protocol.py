"""Radio-free regression tests for the LoRa transfer protocol."""

from __future__ import annotations

from collections import defaultdict
import base64
import hashlib
import json
from pathlib import Path
import zlib

import pytest

from beamnode.transport.lora import node_send, node_time_request, supervisor_receive


def test_packet_constants_match_prototype2() -> None:
    assert node_send.MAX_PACKET_BYTES == 200
    assert node_send.ACK_TIMEOUT == 20
    assert node_send.MAX_RETRIES == 5
    assert node_send.TX_RX_TURNAROUND == 0.1
    assert supervisor_receive.ACK_REPEATS == 2


def test_data_chunks_fit_packet_limit_and_round_trip() -> None:
    data = bytes(range(256)) * 5
    chunks = node_send.build_chunks_for_limit(
        data,
        file_id="node7_123456789_example",
        node_id="node7",
        run_id="20261113T120000EST",
    )

    assert b"".join(chunks) == data
    total = len(chunks)
    for index, chunk in enumerate(chunks):
        packet = {
            "type": "DATA",
            "f": "node7_123456789_example",
            "n": "node7",
            "r": "20261113T120000EST",
            "i": index,
            "t": total,
            "d": base64.b64encode(chunk).decode(),
        }
        assert len(json.dumps(packet).encode()) <= node_send.MAX_PACKET_BYTES


def test_send_file_retries_data_and_emits_compressed_checksum(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "fixture.json"
    payload = json.dumps({"readings": list(range(80))}).encode()
    source.write_bytes(payload)

    packets: list[dict[str, object]] = []
    attempts: defaultdict[int, int] = defaultdict(int)

    def fake_ack(file_id: str, chunk_index: int, timeout: float):
        assert file_id == "file-id"
        assert timeout == node_send.ACK_TIMEOUT
        attempts[chunk_index] += 1
        if chunk_index == 0 and attempts[chunk_index] == 1:
            return None
        return {"type": "ACK", "i": chunk_index}

    monkeypatch.setattr(node_send, "NODE_ID", "node7")
    monkeypatch.setattr(node_send, "RUN_ID", "run-id")
    monkeypatch.setattr(node_send, "make_file_id", lambda path: "file-id")
    monkeypatch.setattr(node_send, "wait_for_channel_clear", lambda: True)
    monkeypatch.setattr(node_send, "wait_for_ack", fake_ack)
    monkeypatch.setattr(node_send, "send_packet", lambda packet: packets.append(packet.copy()))
    monkeypatch.setattr(node_send, "log", lambda message: None)
    monkeypatch.setattr(node_send.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(node_send.random, "uniform", lambda start, end: 0.0)

    assert node_send.send_file(source) is True

    data_packets = [packet for packet in packets if packet["type"] == "DATA"]
    end_packets = [packet for packet in packets if packet["type"] == "END"]
    assert [packet["i"] for packet in data_packets].count(0) == 2
    assert len(end_packets) == 1
    assert end_packets[0]["checksum"] == hashlib.md5(zlib.compress(payload)).hexdigest()


def test_send_file_stops_after_max_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    packets: list[dict[str, object]] = []

    monkeypatch.setattr(node_send, "make_file_id", lambda path: "file-id")
    monkeypatch.setattr(node_send, "prepare_file", lambda path: (b"compressed", "checksum"))
    monkeypatch.setattr(node_send, "build_chunks_for_limit", lambda *args, **kwargs: [b"chunk"])
    monkeypatch.setattr(node_send, "wait_for_channel_clear", lambda: True)
    monkeypatch.setattr(node_send, "wait_for_ack", lambda *args: None)
    monkeypatch.setattr(node_send, "send_packet", lambda packet: packets.append(packet.copy()))
    monkeypatch.setattr(node_send, "log", lambda message: None)
    monkeypatch.setattr(node_send.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(node_send.random, "uniform", lambda start, end: 0.0)

    assert node_send.send_file("fixture.json") is False
    assert len(packets) == node_send.MAX_RETRIES
    assert {packet["type"] for packet in packets} == {"DATA"}


EndAck = tuple[str, str, str, str]


@pytest.fixture(autouse=True)
def end_acks(monkeypatch: pytest.MonkeyPatch) -> list[EndAck]:
    """Isolate receiver state and record END_ACKs instead of transmitting them."""
    sent: list[EndAck] = []
    supervisor_receive.files.clear()
    supervisor_receive.completed.clear()
    supervisor_receive.NODE_OUTPUT_DIRS.clear()
    monkeypatch.setattr(
        supervisor_receive,
        "send_end_ack",
        lambda file_id, node_id, run_id, status: sent.append((file_id, node_id, run_id, status)),
    )
    return sent


def test_receiver_acks_and_reassembles_valid_payload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, end_acks: list[EndAck]
) -> None:
    payload = json.dumps({"sensor": "bme280", "value": 42}).encode()
    compressed = zlib.compress(payload)
    split = len(compressed) // 2
    chunks = [compressed[:split], compressed[split:]]
    acknowledgements: list[tuple[str, str, int, set[int]]] = []

    supervisor_receive.files.clear()
    supervisor_receive.NODE_OUTPUT_DIRS.clear()
    monkeypatch.setattr(supervisor_receive, "OUTPUT_DIR", str(tmp_path))
    monkeypatch.setattr(
        supervisor_receive,
        "send_ack",
        lambda file_id, node_id, index, received: acknowledgements.append(
            (file_id, node_id, index, set(received))
        ),
    )
    monkeypatch.setattr(supervisor_receive, "log", lambda message: None)

    for index in (1, 0):
        supervisor_receive.handle_data(
            {
                "type": "DATA",
                "f": "file-id",
                "n": "node7",
                "r": "run-id",
                "i": index,
                "t": 2,
                "d": base64.b64encode(chunks[index]).decode(),
            }
        )

    supervisor_receive.handle_end(
        {
            "type": "END",
            "f": "file-id",
            "n": "node7",
            "r": "run-id",
            "checksum": hashlib.md5(compressed).hexdigest(),
        }
    )

    received = list(tmp_path.rglob("*.json"))
    assert len(received) == 1
    assert received[0].read_bytes() == payload
    assert acknowledgements[-1] == ("file-id", "node7", 0, {0, 1})
    assert ("node7", "file-id") not in supervisor_receive.files
    assert end_acks == [("file-id", "node7", "run-id", "ok")]


@pytest.mark.parametrize(
    ("total", "checksum", "expected_acks"),
    [
        (2, None, []),
        (1, "0" * 32, [("file-id", "node7", "run-id", "err")]),
    ],
    ids=["incomplete", "bad-checksum"],
)
def test_receiver_keeps_incomplete_or_bad_checksum_transfer(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    end_acks: list[EndAck],
    total: int,
    checksum: str | None,
    expected_acks: list[EndAck],
) -> None:
    compressed = zlib.compress(b"payload")
    supervisor_receive.files.clear()
    supervisor_receive.NODE_OUTPUT_DIRS.clear()
    monkeypatch.setattr(supervisor_receive, "OUTPUT_DIR", str(tmp_path))
    monkeypatch.setattr(supervisor_receive, "send_ack", lambda *args: None)
    monkeypatch.setattr(supervisor_receive, "log", lambda message: None)

    supervisor_receive.handle_data(
        {
            "type": "DATA",
            "f": "file-id",
            "n": "node7",
            "r": "run-id",
            "i": 0,
            "t": total,
            "d": base64.b64encode(compressed).decode(),
        }
    )
    supervisor_receive.handle_end(
        {
            "type": "END",
            "f": "file-id",
            "n": "node7",
            "r": "run-id",
            "checksum": checksum or hashlib.md5(compressed).hexdigest(),
        }
    )

    assert not list(tmp_path.rglob("*.json"))
    assert ("node7", "file-id") in supervisor_receive.files
    # Never finalized: an incomplete transfer gets no END_ACK (the sender
    # retries), a bad checksum gets a permanent "err".
    assert end_acks == expected_acks


def _receiver(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Reset receiver state, redirect output and capture log lines."""
    logs: list[str] = []
    monkeypatch.setattr(supervisor_receive, "OUTPUT_DIR", str(tmp_path))
    monkeypatch.setattr(supervisor_receive, "send_ack", lambda *args: None)
    monkeypatch.setattr(supervisor_receive, "log", logs.append)
    return logs


def _deliver(payload: bytes, file_id: str = "file-id", run_id: str = "run-id") -> dict:
    """Feed one DATA packet carrying payload and return the matching END packet."""
    supervisor_receive.handle_data(
        {
            "type": "DATA",
            "f": file_id,
            "n": "node7",
            "r": run_id,
            "i": 0,
            "t": 1,
            "d": base64.b64encode(payload).decode(),
        }
    )
    return {
        "type": "END",
        "f": file_id,
        "n": "node7",
        "r": run_id,
        "checksum": hashlib.md5(payload).hexdigest(),
    }


def test_receiver_rejects_undecompressable_payload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, end_acks: list[EndAck]
) -> None:
    _receiver(tmp_path, monkeypatch)
    end = _deliver(b"not zlib data")

    supervisor_receive.handle_end(end)

    assert not [p for p in tmp_path.rglob("*") if p.is_file()]
    assert ("node7", "file-id") in supervisor_receive.files
    assert end_acks == [("file-id", "node7", "run-id", "err")]


def test_receiver_write_failure_is_not_finalized(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, end_acks: list[EndAck]
) -> None:
    _receiver(tmp_path, monkeypatch)
    end = _deliver(zlib.compress(b'{"ok": true}'))

    def fail_replace(src: str, dst: str) -> None:
        raise OSError("disk full")

    real_replace = supervisor_receive.os.replace
    monkeypatch.setattr(supervisor_receive.os, "replace", fail_replace)
    supervisor_receive.handle_end(end)

    assert not [p for p in tmp_path.rglob("*") if p.is_file()]
    assert ("node7", "file-id") in supervisor_receive.files
    # A write failure may be transient: no END_ACK, so a retried END can recover.
    assert end_acks == []

    monkeypatch.setattr(supervisor_receive.os, "replace", real_replace)
    supervisor_receive.handle_end(end)

    assert len(list(tmp_path.rglob("*.json"))) == 1
    assert end_acks == [("file-id", "node7", "run-id", "ok")]


def test_duplicate_end_reacks_without_second_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, end_acks: list[EndAck]
) -> None:
    _receiver(tmp_path, monkeypatch)
    end = _deliver(zlib.compress(b'{"reading": 1}'))
    writes: list[str] = []
    real_write = supervisor_receive.write_atomic
    monkeypatch.setattr(
        supervisor_receive,
        "write_atomic",
        lambda path, data: (writes.append(path), real_write(path, data)),
    )

    supervisor_receive.handle_end(end)
    supervisor_receive.handle_end(end)

    assert len(writes) == 1
    assert len(list(tmp_path.rglob("*.json"))) == 1
    assert end_acks == [("file-id", "node7", "run-id", "ok")] * 2


@pytest.mark.parametrize(
    "change", [{"checksum": "0" * 32}, {"r": "other-run"}], ids=["checksum", "run"]
)
def test_duplicate_end_with_different_checksum_or_run_not_acked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, end_acks: list[EndAck], change: dict
) -> None:
    _receiver(tmp_path, monkeypatch)
    end = _deliver(zlib.compress(b'{"reading": 2}'))
    supervisor_receive.handle_end(end)

    supervisor_receive.handle_end({**end, **change})

    assert len(end_acks) == 1
    assert len(list(tmp_path.rglob("*.json"))) == 1


def test_end_for_unknown_transfer_not_acked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, end_acks: list[EndAck]
) -> None:
    _receiver(tmp_path, monkeypatch)

    supervisor_receive.handle_end(
        {"type": "END", "f": "never-sent", "n": "node7", "r": "run-id", "checksum": "0" * 32}
    )

    assert end_acks == []


def test_duplicate_data_after_finalize_does_not_recreate_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _receiver(tmp_path, monkeypatch)
    acks: list[tuple] = []
    monkeypatch.setattr(supervisor_receive, "send_ack", lambda *args: acks.append(args))
    payload = zlib.compress(b'{"reading": 3}')
    supervisor_receive.handle_end(_deliver(payload))

    _deliver(payload)

    assert ("node7", "file-id") not in supervisor_receive.files
    assert acks[-1] == ("file-id", "node7", 0, {0})


def test_completed_record_is_bounded_by_count_and_ttl(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(supervisor_receive, "COMPLETED_MAX", 3)
    for index in range(5):
        supervisor_receive.completed[("node7", f"f{index}")] = {"at": 100.0 + index}

    supervisor_receive.prune_completed(now=101.0)
    assert list(supervisor_receive.completed) == [("node7", f"f{i}") for i in (2, 3, 4)]

    supervisor_receive.prune_completed(now=103.5 + supervisor_receive.COMPLETED_TTL_S)
    assert list(supervisor_receive.completed) == [("node7", "f4")]


def test_receiver_survives_malformed_packets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    logs = _receiver(tmp_path, monkeypatch)

    supervisor_receive.handle_message({"no": "type"})
    supervisor_receive.handle_message({"type": "DATA", "f": "file-id"})
    supervisor_receive.handle_message({"type": "END", "n": "node7"})

    assert any("ERROR" in line for line in logs)


def test_time_request_accepts_time_response(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeRadio:
        def __init__(self) -> None:
            self.sent: list[bytes] = []
            self.responses = [
                json.dumps({"type": "STATUS"}).encode(),
                json.dumps(
                    {"type": "TIME_RESPONSE", "timestamp": "2026-11-13 12:00:00"}
                ).encode(),
            ]

        def send(self, packet: bytes) -> None:
            self.sent.append(packet)

        def receive(self, timeout: float):
            return self.responses.pop(0)

    radio = FakeRadio()
    monkeypatch.setattr(node_time_request.time, "sleep", lambda seconds: None)

    timestamp = node_time_request.request_time(radio, "node7", timeout=1)

    assert timestamp == "2026-11-13 12:00:00"
    assert json.loads(radio.sent[0].decode()) == {
        "type": "TIME_REQUEST",
        "node_id": "node7",
    }
