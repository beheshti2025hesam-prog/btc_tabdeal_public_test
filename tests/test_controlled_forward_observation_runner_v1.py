from tests.sequence_registry_fixtures import verified_tabdeal_test_registry
from datetime import datetime, timezone
from pathlib import Path
import hashlib, json

from forward.controlled_forward_observation_runner_v1 import (
    ControlledForwardObservationRunnerV1,
)


class FakeWS:
    def __init__(self, url, on_open, on_message):
        self.url = url
        self.on_open = on_open
        self.on_message = on_message

    def run_forever(self, **kwargs):
        self.on_open(self)
        for seq, price in ((100, "100.0"), (100, "101.0"), (100, "102.0")):
            self.on_message(self, '{"trade": {"symbol":"BTC_USDT","price":"%s","amount":"0.1","side":"buy","sequence":%d,"updated":"2026-10-07T13:00:00Z"}}' % (price, seq))

    def send(self, symbol):
        assert symbol == "BTC_USDT"

    def close(self):
        pass


def test_runner_uses_transport_and_writes_observation(tmp_path: Path):
    journal = tmp_path / "journal.jsonl"
    session = tmp_path / "session.jsonl"
    runner = ControlledForwardObservationRunnerV1(
        journal_path=journal,
        session_path=session,
        ws_factory=FakeWS,
        max_runtime_seconds=1,
        sequence_registry=verified_tabdeal_test_registry(),
        allow_test_registry=True,
    )
    result = runner.run(
        started_at=datetime(2026, 10, 7, 13, 1, tzinfo=timezone.utc)
    )
    assert result.status == "WAITING"
    assert result.reason == "INSUFFICIENT_CLOSED_CANDLES"
    assert session.exists()
    raw_events = (tmp_path / "raw_trade_events_v1.jsonl").read_text().splitlines()
    assert len(raw_events) == 3
    assert not journal.exists()


def test_runner_accepts_sequence_jumps_without_interpreting_gap(tmp_path: Path):
    class GapTransport:
        def __init__(self, on_record, **kwargs):
            self.on_record = on_record

        def run_once(self):
            for seq in (100, 102):
                raw = json.dumps({"trade":{"symbol":"BTC_USDT","price":"100","amount":"0.1","side":"buy",
                                            "sequence":seq,"updated":"2026-10-07T13:00:00Z"}}, separators=(",", ":"))
                self.on_record({"symbol":"BTC_USDT","price":"100","amount":"0.1","side":"buy",
                                "sequence":seq,"timestamp":"2026-10-07T13:00:00Z",
                                "source":"tabdeal_ws_forward_v1","source_updated":"2026-10-07T13:00:00Z",
                                "raw_payload":raw,"raw_payload_sha256":hashlib.sha256(raw.encode()).hexdigest(),
                                "received_at":"2026-10-07T13:00:01Z"})

    runner = ControlledForwardObservationRunnerV1(
        journal_path=tmp_path / "journal.jsonl",
        session_path=tmp_path / "session.jsonl",
        transport_factory=GapTransport,
        ws_factory=FakeWS,
        max_runtime_seconds=1,
        sequence_registry=verified_tabdeal_test_registry(),
        allow_test_registry=True,
    )
    result = runner.run(started_at=datetime(2026, 10, 7, 13, 1, tzinfo=timezone.utc))
    assert result.status == "WAITING"
    assert result.reason == "INSUFFICIENT_CLOSED_CANDLES"
    assert not (tmp_path / "journal.jsonl").exists()


def test_runner_does_not_write_when_transport_has_no_records(tmp_path: Path):
    class EmptyWS(FakeWS):
        def run_forever(self, **kwargs):
            self.on_open(self)

    journal = tmp_path / "journal.jsonl"
    session = tmp_path / "session.jsonl"
    runner = ControlledForwardObservationRunnerV1(
        journal_path=journal,
        session_path=session,
        ws_factory=EmptyWS,
        max_runtime_seconds=1,
        sequence_registry=verified_tabdeal_test_registry(),
        allow_test_registry=True,
    )
    result = runner.run(
        started_at=datetime(2026, 10, 7, 13, 1, tzinfo=timezone.utc)
    )
    assert result.status == "WAITING"
    assert result.reason == "NO_FRESH_RECORDS"
    assert not journal.exists()


def test_runner_fails_closed_on_transport_error(tmp_path: Path):
    class BrokenTransport:
        def __init__(self, **kwargs):
            pass

        def run_once(self):
            raise RuntimeError("simulated transport failure")

    journal = tmp_path / "journal.jsonl"
    session = tmp_path / "session.jsonl"
    runner = ControlledForwardObservationRunnerV1(
        journal_path=journal,
        session_path=session,
        transport_factory=BrokenTransport,
        ws_factory=FakeWS,
        max_runtime_seconds=1,
        sequence_registry=verified_tabdeal_test_registry(),
        allow_test_registry=True,
    )
    result = runner.run(
        started_at=datetime(2026, 10, 7, 13, 1, tzinfo=timezone.utc)
    )
    assert result.status == "BLOCKED"
    assert result.reason == "TRANSPORT_ERROR:RuntimeError"
    assert result.records_received == 0
    assert session.exists()
    assert not journal.exists()


def test_runner_fails_closed_on_transport_construction_error(tmp_path: Path):
    class BrokenTransport:
        def __init__(self, **kwargs):
            raise RuntimeError("simulated construction failure")

    journal = tmp_path / "journal.jsonl"
    session = tmp_path / "session.jsonl"
    runner = ControlledForwardObservationRunnerV1(
        journal_path=journal,
        session_path=session,
        transport_factory=BrokenTransport,
        ws_factory=FakeWS,
        max_runtime_seconds=1,
        sequence_registry=verified_tabdeal_test_registry(),
        allow_test_registry=True,
    )
    result = runner.run(
        started_at=datetime(2026, 10, 7, 13, 1, tzinfo=timezone.utc)
    )
    assert result.status == "BLOCKED"
    assert result.reason == "TRANSPORT_ERROR:RuntimeError"
    assert result.records_received == 0
    assert session.exists()
    assert not journal.exists()


def test_runner_fails_closed_when_record_bound_is_exceeded(tmp_path: Path):
    class OverLimitTransport:
        def __init__(self, on_record, **kwargs):
            self.on_record = on_record

        def run_once(self):
            for seq in range(4):
                raw = json.dumps({"trade":{"symbol":"BTC_USDT","price":"100","amount":"0.1","side":"buy",
                                            "sequence":seq,"updated":"2026-10-07T13:00:00Z"}}, separators=(",", ":"))
                self.on_record({"symbol":"BTC_USDT","price":"100","amount":"0.1","side":"buy",
                                "sequence":seq,"timestamp":"2026-10-07T13:00:00Z",
                                "source":"tabdeal_ws_forward_v1","source_updated":"2026-10-07T13:00:00Z",
                                "raw_payload":raw,"raw_payload_sha256":hashlib.sha256(raw.encode()).hexdigest(),
                                "received_at":"2026-10-07T13:00:01Z"})

    journal = tmp_path / "journal.jsonl"
    runner = ControlledForwardObservationRunnerV1(
        journal_path=journal,
        session_path=tmp_path / "session.jsonl",
        transport_factory=OverLimitTransport,
        ws_factory=FakeWS,
        max_runtime_seconds=1,
        sequence_registry=verified_tabdeal_test_registry(),
        allow_test_registry=True,
        max_records=3,
    )
    result = runner.run(started_at=datetime(2026, 10, 7, 13, 1, tzinfo=timezone.utc))
    assert result.status == "BLOCKED"
    assert result.reason == "FORWARD_RECORD_BOUND_EXCEEDED"
    assert result.records_received == 3
    assert result.diagnostics == ({"max_records": 3},)
    assert not journal.exists()


def test_runner_no_longer_requires_sequence_capability_to_start_observation(tmp_path: Path):
    journal = tmp_path / "journal.jsonl"
    session = tmp_path / "session.jsonl"
    runner = ControlledForwardObservationRunnerV1(
        journal_path=journal,
        session_path=session,
        ws_factory=FakeWS,
        max_runtime_seconds=1,
    )
    result = runner.run(started_at=datetime(2026, 10, 7, 13, 1, tzinfo=timezone.utc))
    assert result.status == "WAITING"
    assert result.reason == "INSUFFICIENT_CLOSED_CANDLES"
    assert result.run_id != "NOT_STARTED"
    assert result.records_received == 3
    assert session.exists()
    assert not journal.exists()


def test_runner_uses_default_read_only_observation_path_without_sequence_registry(tmp_path: Path):
    runner = ControlledForwardObservationRunnerV1(
        journal_path=tmp_path / "journal.jsonl",
        session_path=tmp_path / "session.jsonl",
        ws_factory=FakeWS,
    )
    result = runner.run(started_at=datetime(2026, 10, 7, 13, 1, tzinfo=timezone.utc))
    assert result.status == "WAITING"
    assert result.reason == "INSUFFICIENT_CLOSED_CANDLES"
    assert (tmp_path / "session.jsonl").exists()



def test_sequence_registry_injection_has_no_effect_on_event_ingestion(tmp_path: Path):
    runner = ControlledForwardObservationRunnerV1(
        journal_path=tmp_path / "journal.jsonl",
        session_path=tmp_path / "session.jsonl",
        ws_factory=FakeWS,
        sequence_registry=verified_tabdeal_test_registry(),
    )
    result = runner.run(started_at=datetime(2026, 10, 7, 13, 1, tzinfo=timezone.utc))
    assert result.status == "WAITING"
    assert result.reason == "INSUFFICIENT_CLOSED_CANDLES"
    assert result.records_received == 3
    assert (tmp_path / "raw_trade_events_v1.jsonl").exists()

