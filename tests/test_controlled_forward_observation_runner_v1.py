from tests.sequence_registry_fixtures import verified_tabdeal_test_registry
from datetime import datetime, timezone
from pathlib import Path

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
        for seq, price in ((100, "100.0"), (101, "101.0"), (102, "102.0")):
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
    assert not journal.exists()


def test_runner_accepts_non_contiguous_monotonic_sequence(tmp_path: Path):
    class GapTransport:
        def __init__(self, on_record, **kwargs):
            self.on_record = on_record

        def run_once(self):
            for seq in (100, 102):
                self.on_record({"symbol":"BTC_USDT","price":"100","amount":"0.1","side":"buy",
                                "sequence":seq,"timestamp":"2026-10-07T13:00:00Z"})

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
                self.on_record({"symbol":"BTC_USDT","price":"100","amount":"0.1","side":"buy",
                                "sequence":seq,"timestamp":"2026-10-07T13:00:00Z"})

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


def test_runner_blocks_before_network_or_session_without_verified_sequence_contract(tmp_path: Path):
    class MustNotRunTransport:
        def __init__(self, **kwargs):
            raise AssertionError("transport must not be constructed before sequence contract verification")

    journal = tmp_path / "journal.jsonl"
    session = tmp_path / "session.jsonl"
    runner = ControlledForwardObservationRunnerV1(
        journal_path=journal,
        session_path=session,
        transport_factory=MustNotRunTransport,
        ws_factory=FakeWS,
        max_runtime_seconds=1,
    )
    result = runner.run(started_at=datetime(2026, 10, 7, 13, 1, tzinfo=timezone.utc))
    assert result.status == "BLOCKED"
    assert result.reason == "UPSTREAM_SEQUENCE_CONTRACT_UNVERIFIED"
    assert result.run_id == "NOT_STARTED"
    assert result.records_received == 0
    assert result.diagnostics[0]["network_started"] is False
    assert result.diagnostics[0]["session_written"] is False
    assert result.diagnostics[0]["registry_reason"] == "SEQUENCE_SEMANTICS_NOT_VERIFIED"
    assert not session.exists()
    assert not journal.exists()


def test_runner_uses_pinned_default_registry_and_blocks_unknown_tabdeal_contract(tmp_path: Path):
    runner = ControlledForwardObservationRunnerV1(
        journal_path=tmp_path / "journal.jsonl",
        session_path=tmp_path / "session.jsonl",
        ws_factory=FakeWS,
    )
    result = runner.run(started_at=datetime(2026, 10, 7, 13, 1, tzinfo=timezone.utc))
    assert result.status == "BLOCKED"
    assert result.reason == "UPSTREAM_SEQUENCE_CONTRACT_UNVERIFIED"
    assert not (tmp_path / "session.jsonl").exists()



def test_runner_rejects_injected_registry_without_explicit_test_mode(tmp_path: Path):
    class MustNotRunTransport:
        def __init__(self, **kwargs):
            raise AssertionError("injected registry must not authorize transport in production mode")

    journal = tmp_path / "journal.jsonl"
    session = tmp_path / "session.jsonl"
    runner = ControlledForwardObservationRunnerV1(
        journal_path=journal,
        session_path=session,
        transport_factory=MustNotRunTransport,
        sequence_registry=verified_tabdeal_test_registry(),
    )
    result = runner.run(started_at=datetime(2026, 10, 7, 13, 1, tzinfo=timezone.utc))
    assert result.status == "BLOCKED"
    assert result.reason == "TEST_REGISTRY_INJECTION_NOT_ALLOWED"
    assert result.diagnostics[0]["network_started"] is False
    assert result.diagnostics[0]["session_written"] is False
    assert not session.exists()
    assert not journal.exists()



def test_runner_keeps_integer_and_string_sequence_metadata_separate(tmp_path: Path):
    class TypedMetadataTransport:
        def __init__(self, on_record, on_frame_metadata, **kwargs):
            self.on_record = on_record
            self.on_frame_metadata = on_frame_metadata

        def run_once(self):
            self.on_frame_metadata({"normalized_sequence": 7, "marker": "integer-seven"})
            self.on_frame_metadata({"normalized_sequence": "7", "marker": "string-seven"})
            self.on_frame_metadata({"normalized_sequence": "007", "marker": "string-zero-padded-seven"})
            self.on_record({
                "symbol": "BTC_USDT", "price": "100", "amount": "0.1",
                "side": "buy", "sequence": 7,
                "timestamp": "2026-10-07T13:00:00Z",
            })
            self.on_record({
                "symbol": "BTC_USDT", "price": "101", "amount": "0.1",
                "side": "buy", "sequence": 7,
                "timestamp": "2026-10-07T13:00:00Z",
            })

    runner = ControlledForwardObservationRunnerV1(
        journal_path=tmp_path / "journal.jsonl",
        session_path=tmp_path / "session.jsonl",
        transport_factory=TypedMetadataTransport,
        ws_factory=FakeWS,
        max_runtime_seconds=1,
        sequence_registry=verified_tabdeal_test_registry(),
        allow_test_registry=True,
    )
    result = runner.run(
        started_at=datetime(2026, 10, 7, 13, 1, tzinfo=timezone.utc)
    )

    assert result.status == "BLOCKED"
    assert result.reason == "SEQUENCE_UNSAFE"
    conflict = next(
        item for item in result.diagnostics
        if item.get("reason") == "CONFLICTING_DUPLICATE_IDENTITY"
    )
    assert conflict["sequence"] == 7
    assert conflict["transport_frame_fingerprints"] == [
        {"normalized_sequence": 7, "marker": "integer-seven"}
    ]
    assert not (tmp_path / "journal.jsonl").exists()
