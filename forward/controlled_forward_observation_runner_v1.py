"""Bounded live bridge for observation-only forward runs.

Transport -> normalized fresh records -> ForwardObservationPathV1 -> journal.
No execution, no historical inputs, no outcomes, no strategy tuning.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .forward_observation_path_v1 import ForwardObservationPathV1
from .raw_trade_event_journal_v1 import RawTradeEventJournalV1
from .observation_session_manager_v1 import ObservationSessionManagerV1
from .tabdeal_transport_v1 import TabdealReadOnlyTransportV1


@dataclass(frozen=True)
class ControlledObservationRunnerResult:
    run_id: str
    status: str
    records_received: int
    journal_path: str
    reason: str
    snapshot_id: str | None
    diagnostics: tuple[dict[str, Any], ...] = ()


class ControlledForwardObservationRunnerV1:
    """Run one bounded, read-only observation session.

    The transport is injected so tests cannot accidentally require a network.
    A live caller may inject websocket.WebSocketApp as ws_factory.
    """

    def __init__(
        self,
        *,
        journal_path: str | Path,
        session_path: str | Path,
        policy_id: str = "HES_FORWARD_OBSERVATION_POLICY_V1",
        policy_version: str = "1",
        transport_factory: Callable[..., Any] = TabdealReadOnlyTransportV1,
        ws_factory: Callable[..., Any] | None = None,
        max_runtime_seconds: float = 60.0,
        diagnostics_path: str | Path | None = None,
        raw_event_journal_path: str | Path | None = None,
        max_records: int = 100_000,
        sequence_registry: Any | None = None,
        allow_test_registry: bool = False,
    ) -> None:
        if max_runtime_seconds <= 0:
            raise ValueError("max_runtime_seconds must be positive")
        if max_records <= 0:
            raise ValueError("max_records must be positive")
        self.max_records = max_records
        # Legacy arguments retained for caller compatibility; sequence registries
        # do not authorize or block opaque-event ingestion.
        self.sequence_registry = sequence_registry
        self.allow_test_registry = allow_test_registry is True
        self.journal_path = Path(journal_path)
        self.session_path = Path(session_path)
        self.diagnostics_path = (
            Path(diagnostics_path) if diagnostics_path is not None
            else self.session_path.with_name("sequence_integrity_diagnostics_v1.jsonl")
        )
        self.raw_event_journal = RawTradeEventJournalV1(
            raw_event_journal_path or self.session_path.with_name("raw_trade_events_v1.jsonl")
        )
        self.session_manager = ObservationSessionManagerV1(
            policy_id=policy_id,
            policy_version=policy_version,
        )
        self.transport_factory = transport_factory
        self.ws_factory = ws_factory
        self.max_runtime_seconds = float(max_runtime_seconds)

    def run(self, *, started_at: datetime | None = None) -> ControlledObservationRunnerResult:
        now = started_at or datetime.now(timezone.utc)
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("started_at must be timezone-aware")
        now = now.astimezone(timezone.utc)

        session = self.session_manager.start(started_at=now)
        self.session_manager.write_once(session, self.session_path)

        records: list[dict[str, Any]] = []
        record_bound_exceeded = False
        receive_ordinal = 0
        raw_journal_error: str | None = None

        def collect_frame_metadata(metadata: dict[str, Any]) -> None:
            # Sequence metadata is retained for audit only; never keyed or bounded by it.
            return

        def collect(record: dict[str, Any]) -> None:
            nonlocal record_bound_exceeded, receive_ordinal, raw_journal_error
            if len(records) >= self.max_records:
                record_bound_exceeded = True
                return
            receive_ordinal += 1
            event = {"type": "trade", "receive_ordinal": receive_ordinal, **record}
            try:
                self.raw_event_journal.append(event)
            except Exception as exc:
                raw_journal_error = type(exc).__name__
                return
            records.append(event)

        kwargs: dict[str, Any] = {
            "as_of_provider": lambda: datetime.now(timezone.utc),
            "on_record": collect,
            "on_frame_metadata": collect_frame_metadata,
            "max_runtime_seconds": self.max_runtime_seconds,
        }
        if self.ws_factory is None:
            raise ValueError("ws_factory must be supplied explicitly for a live run")
        kwargs["ws_factory"] = self.ws_factory

        try:
            transport = self.transport_factory(**kwargs)
            transport.run_once()
        except Exception as exc:
            return ControlledObservationRunnerResult(
                run_id=session.run_id,
                status="BLOCKED",
                records_received=len(records),
                journal_path=str(self.journal_path),
                reason=f"TRANSPORT_ERROR:{type(exc).__name__}",
                snapshot_id=None,
            )

        if raw_journal_error is not None:
            return ControlledObservationRunnerResult(
                run_id=session.run_id, status="BLOCKED", records_received=len(records),
                journal_path=str(self.journal_path), reason="RAW_EVENT_JOURNAL_WRITE_FAILED",
                snapshot_id=None, diagnostics=({"error_type": raw_journal_error},),
            )

        if record_bound_exceeded:
            return ControlledObservationRunnerResult(
                run_id=session.run_id,
                status="BLOCKED",
                records_received=len(records),
                journal_path=str(self.journal_path),
                reason="FORWARD_RECORD_BOUND_EXCEEDED",
                snapshot_id=None,
                diagnostics=({"max_records": self.max_records},),
            )

        if not records:
            return ControlledObservationRunnerResult(
                run_id=session.run_id,
                status="WAITING",
                records_received=0,
                journal_path=str(self.journal_path),
                reason="NO_FRESH_RECORDS",
                snapshot_id=None,
            )

        observed_at = datetime.now(timezone.utc)
        result = ForwardObservationPathV1(
            self.journal_path, max_records=self.max_records,
        ).observe(
            records,
            as_of=observed_at,
            forward_run_id=session.run_id,
        )
        diagnostics = tuple(result.diagnostics)

        return ControlledObservationRunnerResult(
            run_id=session.run_id,
            status=result.status,
            records_received=len(records),
            journal_path=str(self.journal_path),
            reason=result.reason,
            snapshot_id=result.snapshot_id,
            diagnostics=diagnostics,
        )
