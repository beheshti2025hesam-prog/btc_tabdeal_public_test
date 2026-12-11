"""Append-only Paper position ledger and deterministic portfolio risk snapshot.

This is an isolated simulation component. It records explicit Paper open/close
events; it never infers fills from strategy candidates or forward observations,
and it never submits orders or changes capital.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Mapping, Any

from core.risk.decimal_math import as_finite_decimal
from .forward_journal_v1 import ForwardJournalV1
from .sealed_jsonl_segments_v1 import read_jsonl_entries

SCHEMA = "hes_paper_position_event_v1"
OPENED = "PAPER_POSITION_OPENED"
CLOSED = "PAPER_POSITION_CLOSED"


class PaperLedgerError(ValueError):
    """Paper ledger input or event history is invalid; risk must fail closed."""


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise PaperLedgerError(f"{field.upper()}_INVALID")
    return value.strip()


def _decimal(value: Any, field: str, *, allow_zero: bool = False) -> Decimal:
    try:
        result = as_finite_decimal(value, allow_string=True)
    except (TypeError, ValueError, ArithmeticError) as exc:
        raise PaperLedgerError(f"{field.upper()}_INVALID") from exc
    if result < 0 if allow_zero else result <= 0:
        raise PaperLedgerError(f"{field.upper()}_OUT_OF_RANGE")
    return result


def _timestamp(value: Any, field: str) -> datetime:
    if not isinstance(value, str):
        raise PaperLedgerError(f"{field.upper()}_INVALID")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise PaperLedgerError(f"{field.upper()}_INVALID") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise PaperLedgerError(f"{field.upper()}_MUST_BE_TIMEZONE_AWARE")
    return parsed


def _money(value: Decimal) -> str:
    return format(value, "f")


@dataclass(frozen=True)
class PaperPosition:
    position_id: str
    symbol: str
    timeframe: str
    side: str
    quantity: Decimal
    entry_price: Decimal
    stop_price: Decimal
    take_profit: Decimal
    opened_at: str
    entry_fee: Decimal
    estimated_exit_cost: Decimal
    source_event_id: str


@dataclass(frozen=True)
class PaperPortfolioSnapshot:
    status: str
    initial_equity: Decimal
    realized_pnl: Decimal
    unrealized_pnl: Decimal
    equity: Decimal
    gross_exposure: Decimal
    open_risk_to_stop: Decimal
    open_positions: tuple[PaperPosition, ...]
    event_count: int
    reason_codes: tuple[str, ...]


class PaperPositionLedgerV1:
    """Append-only explicit Paper lifecycle events with deterministic replay."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.writer = ForwardJournalV1(self.path)

    @staticmethod
    def _validate_geometry(side: str, entry: Decimal, stop: Decimal, target: Decimal) -> None:
        if side == "LONG" and not stop < entry < target:
            raise PaperLedgerError("LONG_GEOMETRY_INVALID")
        if side == "SHORT" and not target < entry < stop:
            raise PaperLedgerError("SHORT_GEOMETRY_INVALID")
        if side not in ("LONG", "SHORT"):
            raise PaperLedgerError("SIDE_INVALID")

    def record_open(
        self, *, event_id: str, position_id: str, opened_at: str, symbol: str,
        timeframe: str, side: str, quantity: Any, entry_price: Any,
        stop_price: Any, take_profit: Any, entry_fee: Any = "0",
        estimated_exit_cost: Any = "0", source_event_id: str,
    ) -> bool:
        event_id = _text(event_id, "event_id")
        position_id = _text(position_id, "position_id")
        source_event_id = _text(source_event_id, "source_event_id")
        _timestamp(opened_at, "opened_at")
        side = _text(side, "side").upper()
        qty = _decimal(quantity, "quantity")
        entry = _decimal(entry_price, "entry_price")
        stop = _decimal(stop_price, "stop_price")
        target = _decimal(take_profit, "take_profit")
        fee = _decimal(entry_fee, "entry_fee", allow_zero=True)
        exit_fee_estimate = _decimal(estimated_exit_cost, "estimated_exit_cost", allow_zero=True)
        self._validate_geometry(side, entry, stop, target)
        return self.writer.append_event({
            "schema": SCHEMA, "event_type": OPENED, "event_id": event_id,
            "position_id": position_id, "opened_at": opened_at,
            "symbol": _text(symbol, "symbol"), "timeframe": _text(timeframe, "timeframe"),
            "side": side, "quantity": _money(qty), "entry_price": _money(entry),
            "stop_price": _money(stop), "take_profit": _money(target),
            "entry_fee": _money(fee), "estimated_exit_cost": _money(exit_fee_estimate),
            "source_event_id": source_event_id,
        })

    def record_close(
        self, *, event_id: str, position_id: str, closed_at: str,
        exit_price: Any, exit_fee: Any = "0", reason: str,
    ) -> bool:
        event_id = _text(event_id, "event_id")
        position_id = _text(position_id, "position_id")
        reason = _text(reason, "reason")
        close_time = _timestamp(closed_at, "closed_at")
        exit_value = _decimal(exit_price, "exit_price")
        fee = _decimal(exit_fee, "exit_fee", allow_zero=True)
        snapshot = self.replay(initial_equity="1", mark_prices={}, require_marks=False)
        opened = {p.position_id: p for p in snapshot.open_positions}
        position = opened.get(position_id)
        if position is None:
            raise PaperLedgerError("POSITION_NOT_OPEN")
        if close_time < _timestamp(position.opened_at, "opened_at"):
            raise PaperLedgerError("CLOSE_BEFORE_OPEN")
        if not self.writer.append_event({
            "schema": SCHEMA, "event_type": CLOSED, "event_id": event_id,
            "position_id": position_id, "closed_at": closed_at,
            "exit_price": _money(exit_value), "exit_fee": _money(fee),
            "reason": reason,
        }):
            return False
        return True

    def replay(
        self, *, initial_equity: Any, mark_prices: Mapping[str, Any],
        require_marks: bool = True,
    ) -> PaperPortfolioSnapshot:
        equity0 = Decimal("0")
        try:
            equity0 = _decimal(initial_equity, "initial_equity")
            rows = [row for row, _raw in read_jsonl_entries(self.path)]
            positions: dict[str, PaperPosition] = {}
            closed: set[str] = set()
            event_ids: set[str] = set()
            realized = Decimal("0")
            for row in rows:
                if row.get("schema") != SCHEMA:
                    raise PaperLedgerError("LEDGER_SCHEMA_MISMATCH")
                event_id = _text(row.get("event_id"), "event_id")
                if event_id in event_ids:
                    raise PaperLedgerError("DUPLICATE_EVENT_ID")
                event_ids.add(event_id)
                kind = row.get("event_type")
                position_id = _text(row.get("position_id"), "position_id")
                if kind == OPENED:
                    if position_id in positions or position_id in closed:
                        raise PaperLedgerError("DUPLICATE_POSITION_ID")
                    opened_at = _text(row.get("opened_at"), "opened_at")
                    _timestamp(opened_at, "opened_at")
                    side = _text(row.get("side"), "side").upper()
                    qty = _decimal(row.get("quantity"), "quantity")
                    entry = _decimal(row.get("entry_price"), "entry_price")
                    stop = _decimal(row.get("stop_price"), "stop_price")
                    target = _decimal(row.get("take_profit"), "take_profit")
                    fee = _decimal(row.get("entry_fee"), "entry_fee", allow_zero=True)
                    exit_fee_estimate = _decimal(row.get("estimated_exit_cost", "0"), "estimated_exit_cost", allow_zero=True)
                    self._validate_geometry(side, entry, stop, target)
                    positions[position_id] = PaperPosition(
                        position_id, _text(row.get("symbol"), "symbol"),
                        _text(row.get("timeframe"), "timeframe"), side, qty, entry,
                        stop, target, opened_at, fee, exit_fee_estimate,
                        _text(row.get("source_event_id"), "source_event_id"),
                    )
                elif kind == CLOSED:
                    position = positions.get(position_id)
                    if position is None or position_id in closed:
                        raise PaperLedgerError("CLOSE_WITHOUT_OPEN_OR_DUPLICATE_CLOSE")
                    closed_at = _timestamp(row.get("closed_at"), "closed_at")
                    if closed_at < _timestamp(position.opened_at, "opened_at"):
                        raise PaperLedgerError("CLOSE_BEFORE_OPEN")
                    exit_price = _decimal(row.get("exit_price"), "exit_price")
                    exit_fee = _decimal(row.get("exit_fee"), "exit_fee", allow_zero=True)
                    _text(row.get("reason"), "reason")
                    gross = position.quantity * (
                        exit_price - position.entry_price
                        if position.side == "LONG"
                        else position.entry_price - exit_price
                    )
                    realized += gross - position.entry_fee - exit_fee
                    del positions[position_id]
                    closed.add(position_id)
                else:
                    raise PaperLedgerError("UNKNOWN_EVENT_TYPE")
            unrealized = Decimal("0")
            gross_exposure = Decimal("0")
            stop_risk = Decimal("0")
            for position in positions.values():
                if position.symbol not in mark_prices:
                    if require_marks:
                        raise PaperLedgerError("MARK_PRICE_MISSING")
                    mark = position.entry_price
                else:
                    mark = _decimal(mark_prices[position.symbol], "mark_price")
                if position.side == "LONG" and mark <= position.stop_price:
                    raise PaperLedgerError("OPEN_POSITION_STOP_BREACHED")
                if position.side == "SHORT" and mark >= position.stop_price:
                    raise PaperLedgerError("OPEN_POSITION_STOP_BREACHED")
                pnl = position.quantity * (
                    mark - position.entry_price
                    if position.side == "LONG"
                    else position.entry_price - mark
                )
                unrealized += pnl - position.entry_fee
                gross_exposure += position.quantity * mark
                stop_risk += position.quantity * abs(position.entry_price - position.stop_price) + position.entry_fee + position.estimated_exit_cost
            equity = equity0 + realized + unrealized
            if require_marks and equity <= 0:
                raise PaperLedgerError("NON_POSITIVE_PORTFOLIO_EQUITY")
            return PaperPortfolioSnapshot(
                "VERIFIED", equity0, realized, unrealized, equity, gross_exposure,
                stop_risk, tuple(positions.values()), len(rows), (),
            )
        except (OSError, ValueError, TypeError, ArithmeticError) as exc:
            reason = str(exc) if isinstance(exc, PaperLedgerError) else "LEDGER_READ_OR_REPLAY_FAILED"
            return PaperPortfolioSnapshot(
                "BLOCKED", equity0, Decimal("0"), Decimal("0"), equity0,
                Decimal("0"), Decimal("0"), (), 0, (reason,),
            )


@dataclass(frozen=True)
class PortfolioCapacityResult:
    approved: bool
    reason_codes: tuple[str, ...]
    snapshot: PaperPortfolioSnapshot
    proposed_risk: Decimal
    proposed_notional: Decimal
    projected_open_risk: Decimal
    projected_gross_exposure: Decimal


class PortfolioRiskAggregatorV1:
    """Fail-closed portfolio capacity checks over a replay-verified Paper ledger."""

    def __init__(
        self, ledger: PaperPositionLedgerV1, *, max_open_positions: int = 1,
        max_total_risk_fraction: Any = "0.005",
        max_gross_exposure_fraction: Any = "1.0",
    ):
        if type(max_open_positions) is not int or max_open_positions < 1:
            raise ValueError("MAX_OPEN_POSITIONS_INVALID")
        self.ledger = ledger
        self.max_open_positions = max_open_positions
        self.max_total_risk_fraction = _decimal(max_total_risk_fraction, "max_total_risk_fraction")
        self.max_gross_exposure_fraction = _decimal(max_gross_exposure_fraction, "max_gross_exposure_fraction")
        if self.max_total_risk_fraction > 1 or self.max_gross_exposure_fraction > 1:
            raise ValueError("PORTFOLIO_LIMIT_FRACTION_OUT_OF_RANGE")

    def assess_new_position(
        self, *, initial_equity: Any, mark_prices: Mapping[str, Any],
        side: str, quantity: Any, entry_price: Any, stop_price: Any,
        entry_fee: Any = "0", estimated_exit_cost: Any = "0",
        proposed_mark_price: Any | None = None,
    ) -> PortfolioCapacityResult:
        snapshot = self.ledger.replay(initial_equity=initial_equity, mark_prices=mark_prices)
        proposed_risk = Decimal("0")
        proposed_notional = Decimal("0")
        reasons: list[str] = []
        try:
            if snapshot.status != "VERIFIED":
                raise PaperLedgerError("PORTFOLIO_SNAPSHOT_NOT_VERIFIED")
            side = _text(side, "side").upper()
            qty = _decimal(quantity, "quantity")
            entry = _decimal(entry_price, "entry_price")
            stop = _decimal(stop_price, "stop_price")
            fee = _decimal(entry_fee, "entry_fee", allow_zero=True)
            exit_fee_estimate = _decimal(estimated_exit_cost, "estimated_exit_cost", allow_zero=True)
            if side == "LONG" and stop >= entry:
                raise PaperLedgerError("LONG_STOP_INVALID")
            if side == "SHORT" and stop <= entry:
                raise PaperLedgerError("SHORT_STOP_INVALID")
            if side not in ("LONG", "SHORT"):
                raise PaperLedgerError("SIDE_INVALID")
            mark = _decimal(proposed_mark_price if proposed_mark_price is not None else entry, "proposed_mark_price")
            proposed_risk = qty * abs(entry - stop) + fee + exit_fee_estimate
            proposed_notional = qty * mark
            projected_risk = snapshot.open_risk_to_stop + proposed_risk
            projected_gross = snapshot.gross_exposure + proposed_notional
            if len(snapshot.open_positions) >= self.max_open_positions:
                reasons.append("MAX_OPEN_POSITIONS_REACHED")
            if projected_risk > snapshot.equity * self.max_total_risk_fraction:
                reasons.append("PORTFOLIO_RISK_LIMIT_EXCEEDED")
            if projected_gross > snapshot.equity * self.max_gross_exposure_fraction:
                reasons.append("GROSS_EXPOSURE_LIMIT_EXCEEDED")
            return PortfolioCapacityResult(
                not reasons, tuple(reasons), snapshot, proposed_risk, proposed_notional,
                projected_risk, projected_gross,
            )
        except (PaperLedgerError, ValueError, TypeError, ArithmeticError) as exc:
            reason = str(exc) if isinstance(exc, PaperLedgerError) else "PROPOSAL_INVALID"
            return PortfolioCapacityResult(
                False, (reason,), snapshot, proposed_risk, proposed_notional,
                snapshot.open_risk_to_stop, snapshot.gross_exposure,
            )
