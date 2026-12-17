"""Deterministic next-bar-open Paper fill and close simulation.

This module is deliberately separate from candidate generation and live execution.
It only records a simulated position after a closed next bar proves its opening
price; it revalidates geometry, net RR, sizing, and portfolio capacity first.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, localcontext
import hashlib
from typing import Any, Mapping

from core.risk.decimal_math import as_finite_decimal, ratio_meets_minimum
from core.execution.contract import (
    ExecutionAction, ExecutionMode, ExecutionRequest, ExecutionResult,
)
from core.execution.paper_adapter import PaperExecutionAdapter
from core.risk.position_sizing import PositionSizingInput, size_position
from .paper_position_ledger_v1 import (
    PaperLedgerError, PaperPosition, PaperPositionLedgerV1,
    PortfolioRiskAggregatorV1,
)


def _d(value: Any, name: str, *, zero: bool = False) -> Decimal:
    try:
        result = as_finite_decimal(value, allow_string=True)
    except (TypeError, ValueError, ArithmeticError) as exc:
        raise PaperLedgerError(name + "_INVALID") from exc
    if result < 0 if zero else result <= 0:
        raise PaperLedgerError(name + "_OUT_OF_RANGE")
    return result


def _epoch(value: Any, name: str) -> int:
    if type(value) is not int or value <= 0:
        raise PaperLedgerError(name + "_INVALID")
    return value


def _iso(epoch: int) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()


def _hash_id(prefix: str, value: str) -> str:
    return prefix + hashlib.sha256(value.encode("utf-8")).hexdigest()[:32]


def paper_candidate_route_error(candidate: Any) -> str | None:
    """Require explicit router permission for the non-live Paper-shadow lane."""
    if not isinstance(candidate, Mapping):
        return "PAPER_FAMILY_ROUTE_NOT_AUTHORIZED"
    evidence = candidate.get("gate_evidence")
    route = (
        evidence.get("strategy_family_route")
        if isinstance(evidence, Mapping) else None
    )
    if not isinstance(route, Mapping):
        return "PAPER_FAMILY_ROUTE_NOT_AUTHORIZED"
    if (
        route.get("paper_candidate_generation_authorized") is not True
        or route.get("candidate_generation_authorized") is not False
        or route.get("execution_enabled") is not False
        or route.get("orders_placed") is not False
    ):
        return "PAPER_FAMILY_ROUTE_NOT_AUTHORIZED"
    family_id = candidate.get("strategy_family_id")
    family_version = candidate.get("strategy_family_version")
    if (
        not isinstance(family_id, str) or not family_id.strip()
        or not isinstance(family_version, str) or not family_version.strip()
        or route.get("family_id") != family_id
        or route.get("family_version") != family_version
    ):
        return "PAPER_FAMILY_ROUTE_IDENTITY_MISMATCH"
    return None


@dataclass(frozen=True)
class PaperFillResult:
    status: str
    reason_codes: tuple[str, ...]
    candidate_event_id: str | None
    position_id: str | None
    opened_at: str | None
    side: str | None
    fill_price: Decimal | None
    quantity: Decimal | None
    net_rr: Decimal | None
    risk_budget: Decimal | None
    notional: Decimal | None
    entry_fee: Decimal | None
    estimated_exit_cost: Decimal | None


@dataclass(frozen=True)
class PaperCloseResult:
    status: str
    reason: str | None
    position_id: str
    closed_at: str | None
    exit_price: Decimal | None
    exit_fee: Decimal | None


class PaperNextBarFillEngineV1:
    """Next-bar open fill model; no live execution and no candidate-as-fill shortcut."""

    def __init__(
        self, ledger: PaperPositionLedgerV1, config: Mapping[str, Any],
        *, execution_adapter: PaperExecutionAdapter | None = None,
    ):
        if execution_adapter is not None and not isinstance(
            execution_adapter, PaperExecutionAdapter
        ):
            raise PaperLedgerError("PAPER_EXECUTION_ADAPTER_INVALID")
        self.ledger = ledger
        self.execution_adapter = execution_adapter or PaperExecutionAdapter()
        self.config = dict(config)
        safety = self.config.get("safety", {})
        if (
            self.config.get("status") != "SIMULATION_ONLY_NOT_LIVE_APPROVAL"
            or not isinstance(safety, Mapping)
            or safety.get("live_execution_enabled") is not False
            or safety.get("orders_placed") is not False
        ):
            raise PaperLedgerError("PAPER_EXECUTION_SAFETY_CONFIG_INVALID")
        fill_model = self.config.get("paper_fill_model", {})
        if not isinstance(fill_model, Mapping) or fill_model.get("status") != "ISOLATED_CANDIDATE_NOT_CONNECTED_TO_ACTIVE_EVALUATOR":
            raise PaperLedgerError("PAPER_FILL_MODEL_NOT_ISOLATED")
        portfolio = self.config.get("portfolio_ledger", {})
        if not isinstance(portfolio, Mapping):
            raise PaperLedgerError("PORTFOLIO_CONFIG_INVALID")
        if portfolio.get("status") != "ISOLATED_NOT_CONNECTED_TO_ACTIVE_DECISION_PATH":
            raise PaperLedgerError("PORTFOLIO_LEDGER_NOT_ISOLATED")
        self.equity = _d(self.config.get("initial_simulated_equity_usdt"), "INITIAL_EQUITY")
        self.risk_fraction = _d(self.config.get("risk_fraction_per_trade"), "RISK_FRACTION")
        self.fee = _d(self.config.get("fee_fraction_per_side"), "FEE_FRACTION", zero=True)
        self.slippage = _d(self.config.get("slippage_fraction_per_side"), "SLIPPAGE_FRACTION", zero=True)
        self.rr_minimum = _d(self.config.get("rr_minimum"), "RR_MINIMUM")
        self.max_notional = _d(self.config.get("max_notional_fraction"), "MAX_NOTIONAL_FRACTION")
        if self.fee > Decimal("0.02") or self.slippage > Decimal("0.02"):
            raise PaperLedgerError("PAPER_COST_FRACTION_OUT_OF_RANGE")
        if self.risk_fraction > Decimal("0.01") or self.max_notional > Decimal("1"):
            raise PaperLedgerError("PAPER_SIZING_POLICY_OUT_OF_RANGE")
        self.aggregator = PortfolioRiskAggregatorV1(
            ledger,
            max_open_positions=portfolio.get("max_open_positions", 1),
            max_total_risk_fraction=portfolio.get("max_total_risk_fraction", "0.005"),
            max_gross_exposure_fraction=portfolio.get("max_gross_exposure_fraction", "1.0"),
        )

    def open_from_candidate(
        self, *, candidate: Mapping[str, Any], next_bar: Mapping[str, Any],
        mark_prices: Mapping[str, Any] | None = None,
    ) -> PaperFillResult:
        candidate_id = candidate.get("candidate_event_id") if isinstance(candidate, Mapping) else None
        try:
            if not isinstance(candidate, Mapping) or not isinstance(next_bar, Mapping):
                raise PaperLedgerError("CANDIDATE_OR_NEXT_BAR_INVALID")
            candidate_id = candidate.get("candidate_event_id") or candidate.get("event_id")
            if not isinstance(candidate_id, str) or not candidate_id.strip():
                raise PaperLedgerError("CANDIDATE_EVENT_ID_MISSING")
            if candidate.get("preapproval_paper_eligible") is not True:
                raise PaperLedgerError("CANDIDATE_NOT_PAPER_ELIGIBLE")
            if candidate.get("execution_enabled") is not False or candidate.get("orders_placed") is not False:
                raise PaperLedgerError("PAPER_SAFETY_INVARIANT_NOT_CONFIRMED")
            if (
                candidate.get("decision_authority") is not False
                or candidate.get("risk_gate_bypass") is not False
            ):
                raise PaperLedgerError("PAPER_AUTHORITY_FLAGS_INVALID")
            route_error = paper_candidate_route_error(candidate)
            if route_error is not None:
                raise PaperLedgerError(route_error)
            if candidate.get("timeframe", "15m") != "15m":
                raise PaperLedgerError("PAPER_FILL_TIMEFRAME_UNSUPPORTED")
            symbol = candidate.get("symbol")
            if not isinstance(symbol, str) or not symbol.strip():
                raise PaperLedgerError("SYMBOL_INVALID")
            if (
                next_bar.get("symbol", symbol) != symbol
                or next_bar.get("timeframe", candidate.get("timeframe", "15m"))
                    != candidate.get("timeframe", "15m")
            ):
                raise PaperLedgerError("NEXT_BAR_IDENTITY_MISMATCH")
            evidence = candidate.get("gate_evidence")
            if not isinstance(evidence, Mapping):
                raise PaperLedgerError("GATE_EVIDENCE_MISSING")
            structure = evidence.get("structure")
            if not isinstance(structure, Mapping) or structure.get("status") != "OBSERVED" or structure.get("regime") == "UNKNOWN":
                raise PaperLedgerError("STRUCTURE_EVIDENCE_NOT_VALID")
            risk = evidence.get("risk")
            if not isinstance(risk, Mapping) or risk.get("state") != "RISK_APPROVED":
                raise PaperLedgerError("RISK_GATE_NOT_APPROVED")
            side = candidate.get("direction")
            if side not in ("LONG", "SHORT"):
                raise PaperLedgerError("SIDE_INVALID")
            confirmation = evidence.get("confirmation")
            if not isinstance(confirmation, Mapping) or confirmation.get("state") != "CONFIRMED_" + side:
                raise PaperLedgerError("CONFIRMATION_NOT_VALID")
            candidate_time = _epoch(candidate.get("candidate_time"), "CANDIDATE_TIME")
            open_time = _epoch(next_bar.get("open_time"), "NEXT_BAR_OPEN_TIME")
            close_time = _epoch(next_bar.get("close_time"), "NEXT_BAR_CLOSE_TIME")
            if (
                open_time < candidate_time or open_time - candidate_time > 1
                or close_time - open_time not in (899, 900)
            ):
                raise PaperLedgerError("NEXT_BAR_CONTIGUITY_INVALID")
            if next_bar.get("closed") is not True:
                raise PaperLedgerError("NEXT_BAR_NOT_CLOSED")
            bar_open = _d(next_bar.get("open"), "NEXT_BAR_OPEN")
            bar_high = _d(next_bar.get("high"), "NEXT_BAR_HIGH")
            bar_low = _d(next_bar.get("low"), "NEXT_BAR_LOW")
            bar_close = _d(next_bar.get("close"), "NEXT_BAR_CLOSE")
            if not (bar_low <= bar_open <= bar_high and bar_low <= bar_close <= bar_high):
                raise PaperLedgerError("NEXT_BAR_OHLC_INVALID")
            stop = _d(candidate.get("stop_loss"), "STOP_PRICE")
            target = _d(candidate.get("take_profit"), "TARGET_PRICE")
            reference = _d(candidate.get("entry"), "REFERENCE_PRICE")
            fill = bar_open * (Decimal("1") + self.slippage if side == "LONG" else Decimal("1") - self.slippage)
            if side == "LONG" and not stop < fill < target:
                raise PaperLedgerError("POST_FILL_LONG_GEOMETRY_INVALID")
            if side == "SHORT" and not target < fill < stop:
                raise PaperLedgerError("POST_FILL_SHORT_GEOMETRY_INVALID")
            with localcontext() as ctx:
                ctx.prec = 80
                fee_reward = self.fee * (fill + target)
                slip_reward = self.slippage * target
                fee_risk = self.fee * (fill + stop)
                slip_risk = self.slippage * stop
                gross_reward = target - fill if side == "LONG" else fill - target
                gross_risk = fill - stop if side == "LONG" else stop - fill
                net_reward = gross_reward - fee_reward - slip_reward
                net_risk = gross_risk + fee_risk + slip_risk
                if net_reward <= 0 or not ratio_meets_minimum(net_reward, net_risk, self.rr_minimum):
                    raise PaperLedgerError("POST_FILL_NET_RR_BELOW_POLICY")
            sized = size_position(PositionSizingInput(
                equity=float(self.equity), entry_price=float(fill), stop_price=float(stop),
                side=side, risk_fraction=float(self.risk_fraction),
                fee_fraction_per_side=float(self.fee),
                slippage_fraction_per_side=float(self.slippage / Decimal("2")),
                max_notional_fraction=float(self.max_notional),
            ))
            if not sized.approved:
                raise PaperLedgerError("POSITION_SIZING_REJECTED:" + sized.reason)
            sized_quantity = _d(str(sized.quantity), "SIZED_QUANTITY")
            risk_budget = self.equity * self.risk_fraction
            risk_per_unit = abs(fill - stop) + fill * self.fee + stop * (self.fee + self.slippage)
            if risk_per_unit <= 0:
                raise PaperLedgerError("POST_FILL_RISK_PER_UNIT_INVALID")
            with localcontext() as ctx:
                ctx.prec = 80
                # Tiny safety margin absorbs Decimal context rounding at the separate ledger check.
                risk_quantity_cap = (risk_budget / risk_per_unit) * Decimal("0.999999999999")
                notional_quantity_cap = self.equity * self.max_notional / fill
                quantity = min(sized_quantity, risk_quantity_cap, notional_quantity_cap)
            if quantity <= 0:
                raise PaperLedgerError("POST_FILL_QUANTITY_INVALID")
            entry_fee = quantity * fill * self.fee
            exit_cost = quantity * stop * (self.fee + self.slippage)
            symbol = candidate.get("symbol")
            timeframe = candidate.get("timeframe", "15m")
            if not isinstance(symbol, str) or not symbol.strip():
                raise PaperLedgerError("SYMBOL_INVALID")
            capacity = self.aggregator.assess_new_position(
                initial_equity=self.equity,
                mark_prices=mark_prices or {},
                side=side, quantity=quantity, entry_price=fill, stop_price=stop,
                entry_fee=entry_fee, estimated_exit_cost=exit_cost,
            )
            if not capacity.approved:
                raise PaperLedgerError("PORTFOLIO_CAPACITY_REJECTED:" + "|".join(capacity.reason_codes))
            position_id = _hash_id("paper-pos-", candidate_id)
            opened_at = _iso(open_time)
            event_id = _hash_id("paper-open-", candidate_id)
            action = (
                ExecutionAction.ENTER_LONG if side == "LONG"
                else ExecutionAction.ENTER_SHORT
            )
            core_request = ExecutionRequest(
                request_id=candidate_id,
                action=action,
                symbol=symbol,
                price=float(fill),
                mode=ExecutionMode.PAPER,
            )
            try:
                core_result = self.execution_adapter.submit(core_request)
            except Exception as exc:
                raise PaperLedgerError(
                    "EXECUTION_CORE_ERROR:" + type(exc).__name__
                ) from None
            if (
                not isinstance(core_result, ExecutionResult)
                or core_result.request_id != candidate_id
                or core_result.accepted is not True
            ):
                reason = (
                    core_result.reason if isinstance(core_result, ExecutionResult)
                    else "EXECUTION_CORE_RESULT_INVALID"
                )
                raise PaperLedgerError("EXECUTION_CORE_REJECTED:" + reason)
            appended = self.ledger.record_open(
                event_id=event_id, position_id=position_id, opened_at=opened_at,
                symbol=symbol, timeframe=str(timeframe), side=side, quantity=quantity,
                entry_price=fill, stop_price=stop, take_profit=target,
                entry_fee=entry_fee, estimated_exit_cost=exit_cost,
                source_event_id=candidate_id,
            )
            if not appended:
                raise PaperLedgerError("PAPER_OPEN_EVENT_ALREADY_EXISTS")
            return PaperFillResult(
                "PAPER_POSITION_OPENED", (), candidate_id, position_id, opened_at,
                side, fill, quantity, net_reward / net_risk, risk_budget,
                quantity * fill, entry_fee, exit_cost,
            )
        except (PaperLedgerError, ValueError, TypeError, ArithmeticError, OverflowError) as exc:
            reason = str(exc) if isinstance(exc, PaperLedgerError) else "PAPER_FILL_INPUT_INVALID"
            return PaperFillResult(
                "BLOCKED", (reason,), candidate_id if isinstance(candidate_id, str) else None,
                None, None, None, None, None, None, None, None, None, None,
            )

    def close_on_bar(
        self, *, position: PaperPosition, bar: Mapping[str, Any],
        max_hold_seconds: int = 86400,
    ) -> PaperCloseResult:
        try:
            if not isinstance(position, PaperPosition) or not isinstance(bar, Mapping):
                raise PaperLedgerError("POSITION_OR_BAR_INVALID")
            if (
                bar.get("symbol", position.symbol) != position.symbol
                or bar.get("timeframe", position.timeframe) != position.timeframe
            ):
                raise PaperLedgerError("EXIT_BAR_IDENTITY_MISMATCH")
            if type(max_hold_seconds) is not int or max_hold_seconds < 1:
                raise PaperLedgerError("MAX_HOLD_SECONDS_INVALID")
            open_time = _epoch(bar.get("open_time"), "BAR_OPEN_TIME")
            close_time = _epoch(bar.get("close_time"), "BAR_CLOSE_TIME")
            opened_epoch = int(datetime.fromisoformat(position.opened_at.replace("Z", "+00:00")).timestamp())
            if bar.get("closed") is not True:
                raise PaperLedgerError("EXIT_BAR_NOT_CLOSED")
            if (
                close_time - open_time not in (899, 900)
                or open_time < opened_epoch or close_time <= opened_epoch
            ):
                raise PaperLedgerError("BAR_NOT_AFTER_POSITION_OPEN")
            bar_open = _d(bar.get("open"), "BAR_OPEN")
            high = _d(bar.get("high"), "BAR_HIGH")
            low = _d(bar.get("low"), "BAR_LOW")
            close = _d(bar.get("close"), "BAR_CLOSE")
            if not (low <= bar_open <= high and low <= close <= high):
                raise PaperLedgerError("BAR_OHLC_INVALID")
            is_long = position.side == "LONG"
            stop_hit = low <= position.stop_price if is_long else high >= position.stop_price
            target_hit = high >= position.take_profit if is_long else low <= position.take_profit
            reason = None
            raw_exit = None
            if stop_hit:
                reason = "STOP_AND_TARGET_SAME_CANDLE_CONSERVATIVE_LOSS" if target_hit else "STOP_LOSS"
                # A stop-market Paper fill cannot assume the stop price after an
                # adverse opening gap. Use the worse bar open, then apply exit
                # slippage. Favorable target gaps remain capped at the target.
                if is_long and bar_open < position.stop_price:
                    raw_exit = bar_open
                elif not is_long and bar_open > position.stop_price:
                    raw_exit = bar_open
                else:
                    raw_exit = position.stop_price
            elif target_hit:
                reason = "TAKE_PROFIT"
                raw_exit = position.take_profit
            elif close_time - int(datetime.fromisoformat(position.opened_at.replace("Z", "+00:00")).timestamp()) >= max_hold_seconds:
                reason = "MAX_HOLD_TIMEOUT"
                raw_exit = close
            if reason is None:
                return PaperCloseResult("TRACKING", None, position.position_id, None, None, None)
            exit_price = raw_exit * (
                Decimal("1") - self.slippage if is_long else Decimal("1") + self.slippage
            )
            exit_fee = position.quantity * exit_price * self.fee
            closed_at = _iso(close_time)
            close_id = _hash_id("paper-close-", position.position_id + "|" + str(close_time) + "|" + reason)
            close_action = (
                ExecutionAction.CLOSE_LONG if is_long
                else ExecutionAction.CLOSE_SHORT
            )
            core_request = ExecutionRequest(
                request_id=close_id,
                action=close_action,
                symbol=position.symbol,
                price=float(exit_price),
                mode=ExecutionMode.PAPER,
            )
            try:
                core_result = self.execution_adapter.submit(core_request)
            except Exception as exc:
                raise PaperLedgerError(
                    "EXECUTION_CORE_ERROR:" + type(exc).__name__
                ) from None
            if (
                not isinstance(core_result, ExecutionResult)
                or core_result.request_id != close_id
                or core_result.accepted is not True
            ):
                core_reason = (
                    core_result.reason if isinstance(core_result, ExecutionResult)
                    else "EXECUTION_CORE_RESULT_INVALID"
                )
                raise PaperLedgerError("EXECUTION_CORE_REJECTED:" + core_reason)
            appended = self.ledger.record_close(
                event_id=close_id, position_id=position.position_id,
                closed_at=closed_at, exit_price=exit_price,
                exit_fee=exit_fee, reason=reason,
            )
            if not appended:
                raise PaperLedgerError("PAPER_CLOSE_EVENT_ALREADY_EXISTS")
            return PaperCloseResult("PAPER_POSITION_CLOSED", reason, position.position_id, closed_at, exit_price, exit_fee)
        except (PaperLedgerError, ValueError, TypeError, ArithmeticError, OverflowError) as exc:
            reason = str(exc) if isinstance(exc, PaperLedgerError) else "PAPER_CLOSE_INPUT_INVALID"
            return PaperCloseResult("BLOCKED", reason, getattr(position, "position_id", "UNKNOWN"), None, None, None)