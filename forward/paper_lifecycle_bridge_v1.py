"""Restart-safe, single-writer Paper lifecycle coordination.

The active evaluator may reach this bridge only through the opt-in runtime
adapter; the default configuration remains disabled. It composes the existing
next-bar fill engine and append-only position ledger; it does not create a
second journal, infer fills from theoretical outcomes, or authorize execution.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from core.risk.decimal_math import as_finite_decimal
from .paper_next_bar_fill_v1 import PaperNextBarFillEngineV1, paper_candidate_route_error
from .paper_position_ledger_v1 import (
    CLOSED, OPENED, PaperLedgerError, PaperPortfolioSnapshot,
    PaperPosition, PaperPositionLedgerV1,
)
from .risk_gate_v1 import RiskCheck
from .sealed_jsonl_segments_v1 import _locked, read_jsonl_entries


MAX_PAPER_ENTRIES_PER_UTC_DAY = 3
MAX_PAPER_MARKET_DATA_AGE_SECONDS = 900

_HEALTHY_LIFECYCLE_STATES = frozenset({
    "VERIFIED", "PAPER_POSITION_OPENED", "PAPER_POSITION_CLOSED",
    "TRACKING", "ALREADY_RESOLVED",
})


def _positive_int(value: Any, field: str) -> int:
    if type(value) is not int or value <= 0:
        raise PaperLedgerError(field + "_INVALID")
    return value


def _decimal(value: Any, field: str) -> Decimal:
    try:
        result = as_finite_decimal(value, allow_string=True)
    except (TypeError, ValueError, ArithmeticError) as exc:
        raise PaperLedgerError(field + "_INVALID") from exc
    if result <= 0:
        raise PaperLedgerError(field + "_OUT_OF_RANGE")
    return result


def _epoch_from_iso(value: str) -> int:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise PaperLedgerError("LEDGER_OPEN_TIME_INVALID") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise PaperLedgerError("LEDGER_OPEN_TIME_INVALID")
    return int(parsed.timestamp())


@dataclass(frozen=True)
class PaperLifecycleResult:
    status: str
    reason_codes: tuple[str, ...]
    candidate_event_id: str | None
    position_id: str | None
    fill_price: Decimal | None
    exit_price: Decimal | None
    processed_bars: int
    snapshot: PaperPortfolioSnapshot | None
    market_data_observed_at: datetime | None = None


class PaperLifecycleBridgeV1:
    """Coordinate one candidate at a time with cross-process serialization.

    The bridge's dedicated sidecar lock serializes its complete read/validate/
    append lifecycle. Direct ledger writers must not race bridge calls. Replay
    is deterministic because the ledger is the only durable lifecycle state.
    On restart, callers provide the complete contiguous closed-bar suffix
    beginning at the candidate's next bar; no second cursor journal is created.
    """

    def __init__(
        self,
        ledger: PaperPositionLedgerV1,
        engine: PaperNextBarFillEngineV1,
        *,
        initial_equity: Any,
        activation_watermark: int,
        max_hold_seconds: int = 86400,
    ):
        if not isinstance(ledger, PaperPositionLedgerV1) or not isinstance(engine, PaperNextBarFillEngineV1):
            raise ValueError("PAPER_LIFECYCLE_DEPENDENCY_INVALID")
        if engine.ledger is not ledger:
            raise ValueError("PAPER_LIFECYCLE_LEDGER_ENGINE_MISMATCH")
        self.ledger = ledger
        self.engine = engine
        self.initial_equity = _decimal(initial_equity, "INITIAL_EQUITY")
        self.activation_watermark = _positive_int(activation_watermark, "ACTIVATION_WATERMARK")
        self.max_hold_seconds = _positive_int(max_hold_seconds, "MAX_HOLD_SECONDS")

    @staticmethod
    def _validate_candidate(candidate: Any) -> tuple[str, int, str]:
        if not isinstance(candidate, Mapping):
            raise PaperLedgerError("PAPER_CANDIDATE_INVALID")
        candidate_id = candidate.get("candidate_event_id") or candidate.get("event_id")
        if not isinstance(candidate_id, str) or not candidate_id.strip():
            raise PaperLedgerError("CANDIDATE_EVENT_ID_INVALID")
        candidate_time = _positive_int(candidate.get("candidate_time"), "CANDIDATE_TIME")
        if candidate.get("preapproval_paper_eligible") is not True:
            raise PaperLedgerError("CANDIDATE_NOT_PAPER_ELIGIBLE")
        if (
            candidate.get("execution_enabled") is not False
            or candidate.get("orders_placed") is not False
        ):
            raise PaperLedgerError("PAPER_EXECUTION_FLAGS_INVALID")
        if (
            candidate.get("decision_authority") is not False
            or candidate.get("risk_gate_bypass") is not False
        ):
            raise PaperLedgerError("PAPER_AUTHORITY_FLAGS_INVALID")
        route_error = paper_candidate_route_error(candidate)
        if route_error is not None:
            raise PaperLedgerError(route_error)
        symbol = candidate.get("symbol")
        if not isinstance(symbol, str) or not symbol.strip():
            raise PaperLedgerError("SYMBOL_INVALID")
        if candidate.get("timeframe", "15m") != "15m":
            raise PaperLedgerError("PAPER_FILL_TIMEFRAME_UNSUPPORTED")
        return candidate_id.strip(), candidate_time, symbol.strip()

    @staticmethod
    def _validate_bars(bars: Any, *, symbol: str) -> list[Mapping[str, Any]]:
        if not isinstance(bars, Sequence) or isinstance(bars, (str, bytes)):
            raise PaperLedgerError("PAPER_BARS_INVALID")
        normalized: list[Mapping[str, Any]] = []
        previous_open: int | None = None
        for bar in bars:
            if not isinstance(bar, Mapping):
                raise PaperLedgerError("PAPER_BAR_INVALID")
            if bar.get("symbol", symbol) != symbol or bar.get("timeframe", "15m") != "15m":
                raise PaperLedgerError("PAPER_BAR_IDENTITY_MISMATCH")
            if bar.get("closed") is not True:
                raise PaperLedgerError("PAPER_BAR_NOT_CLOSED")
            open_time = _positive_int(bar.get("open_time"), "PAPER_BAR_OPEN_TIME")
            close_time = _positive_int(bar.get("close_time"), "PAPER_BAR_CLOSE_TIME")
            if close_time - open_time not in (899, 900):
                raise PaperLedgerError("PAPER_BAR_DURATION_INVALID")
            if previous_open is not None and open_time <= previous_open:
                raise PaperLedgerError("PAPER_BAR_ORDER_INVALID")
            bar_open = _decimal(bar.get("open"), "PAPER_BAR_OPEN")
            high = _decimal(bar.get("high"), "PAPER_BAR_HIGH")
            low = _decimal(bar.get("low"), "PAPER_BAR_LOW")
            close = _decimal(bar.get("close"), "PAPER_BAR_CLOSE")
            if not (low <= bar_open <= high and low <= close <= high):
                raise PaperLedgerError("PAPER_BAR_OHLC_INVALID")
            normalized.append(bar)
            previous_open = open_time
        return normalized

    def _snapshot(self, bars: Sequence[Mapping[str, Any]], *, symbol: str) -> PaperPortfolioSnapshot:
        marks: dict[str, Any] = {}
        if bars:
            latest = bars[-1]
            marks[symbol] = latest["close"]
        return self.ledger.replay(
            initial_equity=self.initial_equity,
            mark_prices=marks,
            require_marks=True,
        )

    def _result(
        self, status: str, reasons: tuple[str, ...], candidate_id: str | None,
        *, position_id: str | None = None, fill_price: Decimal | None = None,
        exit_price: Decimal | None = None, processed: int = 0,
        snapshot: PaperPortfolioSnapshot | None = None,
        market_data_observed_at: datetime | None = None,
    ) -> PaperLifecycleResult:
        return PaperLifecycleResult(
            status, reasons, candidate_id, position_id, fill_price,
            exit_price, processed, snapshot, market_data_observed_at,
        )

    def process_candidate(
        self,
        candidate: Mapping[str, Any],
        bars: Sequence[Mapping[str, Any]],
    ) -> PaperLifecycleResult:
        """Serialize the entire read/validate/append lifecycle across processes."""
        lifecycle_lock = self.ledger.path.with_name(self.ledger.path.name + ".lifecycle")
        try:
            with _locked(lifecycle_lock, exclusive=True):
                return self._process_candidate_locked(candidate, bars)
        except (OSError, ValueError, TypeError):
            candidate_id = (
                candidate.get("candidate_event_id") or candidate.get("event_id")
                if isinstance(candidate, Mapping) else None
            )
            return self._result(
                "BLOCKED", ("PAPER_LIFECYCLE_LOCK_FAILED",),
                candidate_id if isinstance(candidate_id, str) else None,
            )

    def _process_candidate_locked(
        self,
        candidate: Mapping[str, Any],
        bars: Sequence[Mapping[str, Any]],
    ) -> PaperLifecycleResult:
        """Fill and advance one eligible candidate against a closed 15m bar suffix."""
        candidate_id: str | None = None
        try:
            candidate_id, candidate_time, symbol = self._validate_candidate(candidate)
            scope = self.engine.config.get("scope")
            if scope is not None:
                if not isinstance(scope, Mapping):
                    raise PaperLedgerError("PAPER_CONFIG_SCOPE_INVALID")
                expected_source = scope.get("source")
                expected_symbol = scope.get("symbol")
                expected_timeframe = scope.get("timeframe")
                if (
                    (expected_source is not None and candidate.get("source") != expected_source)
                    or (expected_symbol is not None and symbol != expected_symbol)
                    or (expected_timeframe is not None and candidate.get("timeframe", "15m") != expected_timeframe)
                ):
                    raise PaperLedgerError("PAPER_CANDIDATE_SCOPE_MISMATCH")
            if candidate_time <= self.activation_watermark:
                raise PaperLedgerError("PRE_ACTIVATION_CANDIDATE_REJECTED")
            rows = [row for row, _raw in read_jsonl_entries(self.ledger.path)]
            opened_events = [
                row for row in rows
                if row.get("schema") == "hes_paper_position_event_v1"
                and row.get("event_type") == OPENED
                and row.get("source_event_id") == candidate_id
            ]
            if len(opened_events) > 1:
                raise PaperLedgerError("DUPLICATE_CANDIDATE_OPEN_EVENTS")
            if opened_events:
                original = opened_events[0]
                try:
                    original_open_epoch = _epoch_from_iso(original.get("opened_at"))
                    identity_matches = (
                        original.get("symbol") == symbol
                        and original.get("timeframe") == "15m"
                        and original.get("side") == candidate.get("direction")
                        and candidate_time <= original_open_epoch <= candidate_time + 1
                        and _decimal(original.get("stop_price"), "LEDGER_STOP_PRICE")
                            == _decimal(candidate.get("stop_loss"), "STOP_PRICE")
                        and _decimal(original.get("take_profit"), "LEDGER_TAKE_PROFIT")
                            == _decimal(candidate.get("take_profit"), "TAKE_PROFIT")
                    )
                except (PaperLedgerError, TypeError, ValueError):
                    identity_matches = False
                if not identity_matches:
                    raise PaperLedgerError("CANDIDATE_ID_COLLISION")
            closed_positions = {
                row.get("position_id") for row in rows
                if row.get("schema") == "hes_paper_position_event_v1"
                and row.get("event_type") == CLOSED
            }
            if opened_events and opened_events[0].get("position_id") in closed_positions:
                replay = self.ledger.replay(
                    initial_equity=self.initial_equity,
                    mark_prices={},
                    require_marks=False,
                )
                if replay.status != "VERIFIED":
                    raise PaperLedgerError("PAPER_LEDGER_REPLAY_BLOCKED")
                if not replay.open_positions and not bars:
                    snapshot = self.ledger.replay(
                        initial_equity=self.initial_equity, mark_prices={}, require_marks=True
                    )
                    close_event = next(
                        row for row in reversed(rows)
                        if row.get("event_type") == CLOSED
                        and row.get("position_id") == opened_events[0].get("position_id")
                    )
                    return self._result(
                        "ALREADY_RESOLVED", (), candidate_id,
                        position_id=opened_events[0].get("position_id"),
                        exit_price=_decimal(close_event.get("exit_price"), "LEDGER_EXIT_PRICE"),
                        snapshot=snapshot,
                    )
            if not bars:
                if opened_events:
                    raise PaperLedgerError("OPEN_POSITION_REQUIRES_CURRENT_MARK")
                return self._result("PENDING_NEXT_BAR", (), candidate_id)

            validated_bars = self._validate_bars(bars, symbol=symbol)
            if not validated_bars:
                if opened_events:
                    raise PaperLedgerError("OPEN_POSITION_REQUIRES_CURRENT_MARK")
                return self._result("PENDING_NEXT_BAR", (), candidate_id)

            first_open = _positive_int(validated_bars[0].get("open_time"), "PAPER_BAR_OPEN_TIME")
            if not opened_events and not (candidate_time <= first_open <= candidate_time + 1):
                raise PaperLedgerError("NEXT_BAR_CONTIGUITY_INVALID")

            fill_price: Decimal | None = None
            position: PaperPosition | None = None
            position_id: str | None = None

            if opened_events:
                open_event = opened_events[0]
                position_id = open_event.get("position_id")
                if not isinstance(position_id, str) or not position_id:
                    raise PaperLedgerError("LEDGER_POSITION_ID_INVALID")
                replay = self.ledger.replay(
                    initial_equity=self.initial_equity,
                    mark_prices={},
                    require_marks=False,
                )
                if replay.status != "VERIFIED":
                    raise PaperLedgerError("PAPER_LEDGER_REPLAY_BLOCKED")
                if position_id in closed_positions:
                    snapshot = self._snapshot(validated_bars, symbol=symbol)
                    if snapshot.status != "VERIFIED":
                        raise PaperLedgerError("PAPER_LEDGER_SNAPSHOT_BLOCKED")
                    close_event = next(
                        row for row in reversed(rows)
                        if row.get("event_type") == CLOSED and row.get("position_id") == position_id
                    )
                    market_data_time = datetime.fromtimestamp(
                        int(validated_bars[-1]["close_time"]), timezone.utc
                    )
                    return self._result(
                        "ALREADY_RESOLVED", (), candidate_id,
                        position_id=position_id,
                        exit_price=_decimal(close_event.get("exit_price"), "LEDGER_EXIT_PRICE"),
                        snapshot=snapshot,
                        market_data_observed_at=market_data_time,
                    )
                position = next(
                    (item for item in replay.open_positions if item.position_id == position_id),
                    None,
                )
                if position is None:
                    raise PaperLedgerError("OPEN_POSITION_NOT_IN_REPLAY")
                if (
                    position.symbol != symbol
                    or position.timeframe != "15m"
                    or position.side != candidate.get("direction")
                    or position.stop_price != _decimal(candidate.get("stop_loss"), "STOP_PRICE")
                    or position.take_profit != _decimal(candidate.get("take_profit"), "TAKE_PROFIT")
                ):
                    raise PaperLedgerError("CANDIDATE_ID_COLLISION")
                opened_epoch = _epoch_from_iso(position.opened_at)
                if first_open != opened_epoch:
                    raise PaperLedgerError("PAPER_LIFECYCLE_REPLAY_PREFIX_MISSING")
                fill_price = position.entry_price
            else:
                fill = self.engine.open_from_candidate(
                    candidate=candidate,
                    next_bar=validated_bars[0],
                    mark_prices={},
                )
                if fill.status != "PAPER_POSITION_OPENED":
                    return self._result(
                        "BLOCKED", fill.reason_codes, candidate_id,
                    )
                position_id = fill.position_id
                fill_price = fill.fill_price
                replay = self.ledger.replay(
                    initial_equity=self.initial_equity,
                    mark_prices={},
                    require_marks=False,
                )
                if replay.status != "VERIFIED":
                    raise PaperLedgerError("PAPER_LEDGER_REPLAY_BLOCKED")
                position = next(
                    (item for item in replay.open_positions if item.position_id == position_id),
                    None,
                )
                if position is None:
                    raise PaperLedgerError("NEW_POSITION_NOT_IN_REPLAY")

            assert position is not None
            processed = 0
            previous_open: int | None = None
            close_price: Decimal | None = None
            closed = False
            gap_detected = False
            for bar in validated_bars:
                bar_open = _positive_int(bar.get("open_time"), "PAPER_BAR_OPEN_TIME")
                if bar_open < _epoch_from_iso(position.opened_at):
                    continue
                if previous_open is not None and bar_open != previous_open + 900:
                    gap_detected = True
                    break
                close_result = self.engine.close_on_bar(
                    position=position,
                    bar=bar,
                    max_hold_seconds=self.max_hold_seconds,
                )
                processed += 1
                previous_open = bar_open
                if close_result.status == "BLOCKED":
                    raise PaperLedgerError(close_result.reason or "PAPER_CLOSE_BLOCKED")
                if close_result.status == "PAPER_POSITION_CLOSED":
                    closed = True
                    close_price = close_result.exit_price
                    break

            processed_bars = validated_bars[:processed] or validated_bars[:1]
            snapshot = self._snapshot(processed_bars, symbol=symbol)
            if snapshot.status != "VERIFIED":
                raise PaperLedgerError("PAPER_LEDGER_SNAPSHOT_BLOCKED")
            market_data_time = datetime.fromtimestamp(
                int(processed_bars[-1]["close_time"]), timezone.utc
            )
            if gap_detected:
                return self._result(
                    "BLOCKED", ("PAPER_BAR_SEQUENCE_GAP",), candidate_id,
                    position_id=position_id, fill_price=fill_price,
                    processed=processed, snapshot=snapshot,
                    market_data_observed_at=market_data_time,
                )
            if closed:
                return self._result(
                    "PAPER_POSITION_CLOSED", (), candidate_id,
                    position_id=position_id, fill_price=fill_price,
                    exit_price=close_price, processed=processed, snapshot=snapshot,
                    market_data_observed_at=market_data_time,
                )
            return self._result(
                "TRACKING", (), candidate_id, position_id=position_id,
                fill_price=fill_price, processed=processed, snapshot=snapshot,
                market_data_observed_at=market_data_time,
            )
        except (PaperLedgerError, ValueError, TypeError, ArithmeticError, OSError, KeyError, StopIteration) as exc:
            reason = str(exc) if isinstance(exc, PaperLedgerError) else "PAPER_LIFECYCLE_INPUT_INVALID"
            return self._result("BLOCKED", (reason,), candidate_id)


def build_portfolio_exposure_check(
    snapshot: PaperPortfolioSnapshot | None,
    *,
    observed_at: datetime,
    market_data_observed_at: datetime | None = None,
    freshness_reference_at: datetime | None = None,
    lifecycle_status: str = "VERIFIED",
    max_age_seconds: int = 900,
    max_total_risk_fraction: Any = "0.005",
    max_gross_exposure_fraction: Any = "1",
    max_open_positions: int = 1,
    entries_today: int | None = None,
    max_entries_per_utc_day: int | None = None,
) -> RiskCheck:
    """Adapt a current verified ledger snapshot to RiskPolicyV1's required check.

    Invalid, stale, missing, or gapped lifecycle evidence is UNKNOWN. A verified
    snapshot that exceeds a configured risk/exposure cap is FAIL. Only a fresh,
    verified, within-limit snapshot can be PASS.
    """
    if not isinstance(observed_at, datetime) or observed_at.tzinfo is None or observed_at.utcoffset() is None:
        raise ValueError("PAPER_RISK_OBSERVED_AT_INVALID")
    if (
        type(max_age_seconds) is not int
        or max_age_seconds < 1
        or max_age_seconds > MAX_PAPER_MARKET_DATA_AGE_SECONDS
    ):
        raise ValueError("PAPER_RISK_MAX_AGE_INVALID")
    if type(max_open_positions) is not int or max_open_positions < 1:
        raise ValueError("PAPER_RISK_MAX_OPEN_POSITIONS_INVALID")
    if max_entries_per_utc_day is not None and (
        type(max_entries_per_utc_day) is not int
        or max_entries_per_utc_day < 1
        or max_entries_per_utc_day > MAX_PAPER_ENTRIES_PER_UTC_DAY
    ):
        raise ValueError("PAPER_RISK_MAX_DAILY_ENTRIES_INVALID")
    if entries_today is not None and (
        type(entries_today) is not int or entries_today < 0
    ):
        raise ValueError("PAPER_RISK_ENTRIES_TODAY_INVALID")
    if (max_entries_per_utc_day is None) != (entries_today is None):
        raise ValueError("PAPER_RISK_DAILY_ENTRY_EVIDENCE_INCOMPLETE")
    freshness_reference = freshness_reference_at or observed_at
    if (
        not isinstance(freshness_reference, datetime)
        or freshness_reference.tzinfo is None
        or freshness_reference.utcoffset() is None
    ):
        raise ValueError("PAPER_RISK_FRESHNESS_REFERENCE_INVALID")
    state = "UNKNOWN"
    detail = "SNAPSHOT_UNAVAILABLE"
    try:
        risk_cap = _decimal(max_total_risk_fraction, "MAX_TOTAL_RISK_FRACTION")
        gross_cap = _decimal(max_gross_exposure_fraction, "MAX_GROSS_EXPOSURE_FRACTION")
        if risk_cap > 1 or gross_cap > 1:
            raise PaperLedgerError("PORTFOLIO_LIMIT_FRACTION_OUT_OF_RANGE")
        if lifecycle_status not in _HEALTHY_LIFECYCLE_STATES:
            detail = "LIFECYCLE_NOT_CURRENT:" + str(lifecycle_status)
        elif (
            not isinstance(market_data_observed_at, datetime)
            or market_data_observed_at.tzinfo is None
            or market_data_observed_at.utcoffset() is None
        ):
            detail = "MARKET_DATA_TIMESTAMP_MISSING_OR_INVALID"
        elif (
            market_data_observed_at.astimezone(timezone.utc) > observed_at.astimezone(timezone.utc)
            or market_data_observed_at.astimezone(timezone.utc) > freshness_reference.astimezone(timezone.utc)
            or (
                freshness_reference.astimezone(timezone.utc)
                - market_data_observed_at.astimezone(timezone.utc)
            ).total_seconds() > max_age_seconds
        ):
            detail = "MARKET_DATA_STALE_OR_FUTURE"
        elif not isinstance(snapshot, PaperPortfolioSnapshot) or snapshot.status != "VERIFIED":
            detail = "PAPER_LEDGER_NOT_VERIFIED"
        elif snapshot.equity <= 0:
            detail = "PAPER_EQUITY_INVALID"
        elif (
            max_entries_per_utc_day is not None
            and entries_today is not None
            and entries_today >= max_entries_per_utc_day
        ):
            state = "FAIL"
            detail = "MAX_DAILY_PAPER_ENTRIES_REACHED"
        elif len(snapshot.open_positions) >= max_open_positions:
            state = "FAIL"
            detail = "MAX_OPEN_POSITIONS_REACHED"
        elif (
            snapshot.open_risk_to_stop > snapshot.equity * risk_cap
            or snapshot.gross_exposure > snapshot.equity * gross_cap
        ):
            state = "FAIL"
            detail = "PORTFOLIO_LIMIT_EXCEEDED"
        else:
            state = "PASS"
            detail = "PAPER_LEDGER_VERIFIED_WITHIN_LIMITS"
    except (PaperLedgerError, TypeError, ValueError, ArithmeticError):
        detail = "PAPER_PORTFOLIO_EVIDENCE_INVALID"
    event_count = snapshot.event_count if isinstance(snapshot, PaperPortfolioSnapshot) else 0
    daily_entry_count = str(entries_today) if entries_today is not None else "NA"
    daily_entry_cap = str(max_entries_per_utc_day) if max_entries_per_utc_day is not None else "NA"
    evidence_ref = (
        f"paper-ledger:v1;state={state};events={event_count};"
        f"daily_entries_utc={daily_entry_count};daily_cap_utc={daily_entry_cap};detail={detail}"
    )
    return RiskCheck("portfolio_exposure", state, evidence_ref, observed_at)