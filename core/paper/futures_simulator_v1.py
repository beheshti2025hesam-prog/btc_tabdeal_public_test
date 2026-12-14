"""Fail-closed, execution-free leveraged futures accounting simulator.

This composes the existing Tabdeal contract gate and portfolio-aware sizing.
It is not an exchange adapter, does not fetch data, and cannot place orders.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from math import ceil
from typing import Iterable

from core.paper.derivatives_contract_gate_v1 import ContractEvidence, SimulationRequest
from core.risk.adaptive_position_sizing_v2 import SizingV2Input
from core.risk.portfolio_risk_aggregator_v1 import PortfolioSnapshot
from scripts.tabdeal_paper_entry_gate_v1 import evaluate_tabdeal_paper_entry

D = Decimal
_REQUIRED_HASHES = (
    "max_leverage", "maintenance_margin_tiers", "liquidation_formula",
    "mark_price_rules", "funding_schedule_and_history", "fee_schedule",
    "quantity_step_and_minimum", "price_tick", "position_mode",
    "margin_mode", "stop_trigger_semantics",
)


def _dec(value) -> Decimal:
    return value if isinstance(value, Decimal) else D(str(value))


@dataclass(frozen=True)
class FuturesBar:
    timestamp: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    mark_high: Decimal | None = None
    mark_low: Decimal | None = None


@dataclass(frozen=True)
class FuturesCandidate:
    candidate_id: str
    signal_time: datetime
    side: str
    stop_price: Decimal
    target_price: Decimal
    liquidation_price: Decimal | None
    leverage: int = 15
    max_hold_bars: int = 1440


@dataclass(frozen=True)
class FuturesSimulatorConfig:
    initial_equity: Decimal = D("100")
    base_leverage: int = 10
    max_leverage: int = 20
    risk_fraction: Decimal = D("0.0025")
    max_trades_per_utc_day: int = 3
    max_drawdown_fraction: Decimal = D("0.08")
    daily_loss_stop_fraction: Decimal = D("0.01")
    max_position_margin_fraction: Decimal = D("0.02")
    max_portfolio_margin_fraction: Decimal = D("0.25")
    fee_per_side: Decimal = D("0.0011")
    slippage_per_side: Decimal = D("0.0005")
    funding_rate_per_interval: Decimal | None = None
    funding_interval_hours: int = 8
    funding_stress_source: str | None = None
    gap_buffer_fraction: Decimal | None = None
    gap_buffer_source: str | None = None
    mark_price_source: str | None = None
    liquidation_buffer_fraction: Decimal | None = None
    minimum_notional: Decimal | None = None
    bar_interval_seconds: int = 60
    fees_verified: bool = False
    funding_bounded: bool = False
    liquidation_model_verified: bool = False
    venue_rules_verified: bool = False
    mark_price_verified: bool = False
    execution_enabled: bool = False
    orders_placed: bool = False


@dataclass(frozen=True)
class SimulatedTrade:
    candidate_id: str
    side: str
    leverage: int
    entry_time: str
    exit_time: str
    entry_price: str
    exit_price: str
    quantity: str
    notional: str
    initial_margin: str
    gross_pnl: str
    fees: str
    slippage_cost: str
    funding_cost: str
    net_pnl: str
    exit_reason: str
    equity_after_close: str


@dataclass(frozen=True)
class FuturesSimulationResult:
    status: str
    initial_equity: str
    final_realized_equity: str
    net_return_fraction: str
    closed_trades: int
    wins: int
    losses: int
    win_rate: str
    profit_factor: str | None
    net_expectancy_per_trade: str | None
    max_drawdown_fraction: str
    total_gross_pnl: str
    total_fees: str
    total_slippage_cost: str
    total_funding_cost: str
    liquidation_count: int
    trades: tuple[SimulatedTrade, ...] = ()
    rejected_candidates: tuple[tuple[str, tuple[str, ...]], ...] = ()
    unresolved_candidates: tuple[str, ...] = ()
    blocked_reasons: tuple[str, ...] = ()
    execution_enabled: bool = False
    orders_placed: bool = False


def _aware(ts: datetime) -> bool:
    return ts.tzinfo is not None and ts.utcoffset() is not None


def _config_missing(c: FuturesSimulatorConfig) -> tuple[str, ...]:
    missing = []
    if c.initial_equity != D("100"): missing.append("INITIAL_EQUITY_MUST_BE_100_USDT")
    if not 10 <= c.base_leverage <= 20 or c.max_leverage != 20: missing.append("LEVERAGE_PROFILE_MUST_BE_WITHIN_10X_TO_20X")
    if c.risk_fraction != D("0.0025"): missing.append("RISK_FRACTION_MUST_REMAIN_0_25_PERCENT")
    if c.max_drawdown_fraction != D("0.08"): missing.append("DRAWDOWN_HALT_MUST_REMAIN_8_PERCENT")
    if c.daily_loss_stop_fraction != D("0.01"): missing.append("DAILY_LOSS_STOP_MUST_REMAIN_1_PERCENT")
    if c.max_position_margin_fraction != D("0.02"): missing.append("POSITION_MARGIN_CAP_MUST_REMAIN_2_PERCENT")
    if c.max_portfolio_margin_fraction != D("0.25"): missing.append("PORTFOLIO_MARGIN_CAP_MUST_REMAIN_25_PERCENT")
    if c.max_trades_per_utc_day > 3 or c.max_trades_per_utc_day < 1: missing.append("DAILY_TRADE_CAP_MUST_BE_1_TO_3")
    if c.fee_per_side < D("0.0011"): missing.append("FEE_STRESS_BELOW_0_11_PERCENT_PER_SIDE")
    if c.slippage_per_side < D("0.0005"): missing.append("SLIPPAGE_STRESS_BELOW_0_05_PERCENT_PER_SIDE")
    if c.funding_rate_per_interval is None or not c.funding_rate_per_interval.is_finite() or c.funding_rate_per_interval < 0: missing.append("FUNDING_STRESS_RATE_MISSING_OR_INVALID")
    if not c.funding_stress_source: missing.append("FUNDING_STRESS_PROVENANCE_MISSING")
    if not c.funding_bounded: missing.append("FUNDING_NOT_VERIFIED_OR_CONSERVATIVELY_BOUNDED")
    if c.funding_interval_hours <= 0 or c.bar_interval_seconds <= 0: missing.append("TIME_INTERVAL_INVALID")
    if c.gap_buffer_fraction is None or not c.gap_buffer_fraction.is_finite() or c.gap_buffer_fraction <= 0: missing.append("GAP_BUFFER_MISSING_OR_INVALID")
    if not c.gap_buffer_source: missing.append("GAP_BUFFER_PROVENANCE_MISSING")
    if not c.mark_price_source: missing.append("MARK_PRICE_SOURCE_MISSING")
    if c.liquidation_buffer_fraction is None or not c.liquidation_buffer_fraction.is_finite() or c.liquidation_buffer_fraction <= 0: missing.append("LIQUIDATION_BUFFER_MISSING_OR_INVALID")
    if not c.fee_per_side.is_finite() or not c.slippage_per_side.is_finite(): missing.append("FEE_OR_SLIPPAGE_NOT_FINITE")
    if not c.fees_verified: missing.append("VENUE_FEE_SCHEDULE_NOT_VERIFIED")
    if not c.liquidation_model_verified: missing.append("LIQUIDATION_MODEL_NOT_VERIFIED")
    if not c.venue_rules_verified: missing.append("VENUE_LOT_TICK_RULES_NOT_VERIFIED")
    if not c.mark_price_verified: missing.append("MARK_PRICE_FEED_NOT_VERIFIED")
    if c.minimum_notional is None or c.minimum_notional <= 0: missing.append("MINIMUM_NOTIONAL_MISSING")
    if c.execution_enabled or c.orders_placed: missing.append("EXECUTION_FLAGS_MUST_REMAIN_FALSE")
    return tuple(missing)


def _evidence_missing(e: ContractEvidence) -> tuple[str, ...]:
    missing = [f"CONTRACT_EVIDENCE_MISSING:{x}" for x in e.missing()]
    hashes = e.evidence_hashes or {}
    for key in _REQUIRED_HASHES:
        value = hashes.get(key)
        if not isinstance(value, str) or len(value) != 64 or any(ch not in "0123456789abcdefABCDEF" for ch in value):
            missing.append("CONTRACT_EVIDENCE_HASH_INVALID:" + key)
    if e.venue != "tabdeal" or e.symbol != "BTC_USDT":
        missing.append("VENUE_SYMBOL_SCOPE_NOT_TABDEAL_BTC_USDT")
    return tuple(missing)


def _validate_bars(bars: tuple[FuturesBar, ...], interval_seconds: int) -> tuple[str, ...]:
    errors = []
    prior = None
    for i, b in enumerate(bars):
        if not _aware(b.timestamp): errors.append(f"BAR_{i}_TIMEZONE_MISSING")
        if prior is not None:
            delta = (b.timestamp - prior).total_seconds()
            if delta <= 0: errors.append("BARS_NOT_STRICTLY_CHRONOLOGICAL")
            elif delta != interval_seconds: errors.append("MARKET_DATA_GAP_OR_INTERVAL_MISMATCH")
        prior = b.timestamp
        vals = (b.open, b.high, b.low, b.close)
        if any(not v.is_finite() or v <= 0 for v in vals): errors.append(f"BAR_{i}_PRICE_INVALID")
        if b.high < max(b.open, b.close, b.low) or b.low > min(b.open, b.close, b.high): errors.append(f"BAR_{i}_OHLC_INCONSISTENT")
        if b.mark_high is None or b.mark_low is None: errors.append(f"BAR_{i}_MARK_PRICE_MISSING")
        elif not b.mark_high.is_finite() or not b.mark_low.is_finite() or b.mark_high <= 0 or b.mark_low <= 0 or b.mark_high < b.mark_low:
            errors.append(f"BAR_{i}_MARK_PRICE_INVALID")
    return tuple(dict.fromkeys(errors))


def _adverse_fill(reference: Decimal, side: str, is_entry: bool, slip: Decimal) -> Decimal:
    if is_entry:
        return reference * (D("1") + slip if side == "LONG" else D("1") - slip)
    return reference * (D("1") - slip if side == "LONG" else D("1") + slip)


def _funding_events(entry: datetime, exit: datetime, hours: int) -> int:
    step = hours * 3600
    start = int(entry.timestamp())
    end = int(exit.timestamp())
    return max(0, end // step - start // step)


def run_futures_simulation(
    candidates: Iterable[FuturesCandidate],
    bars: Iterable[FuturesBar],
    evidence: ContractEvidence,
    config: FuturesSimulatorConfig = FuturesSimulatorConfig(),
) -> FuturesSimulationResult:
    """Replay signal candidates at the next bar open; never uses future entry data."""
    initial = _dec(config.initial_equity)
    missing = _config_missing(config) + _evidence_missing(evidence)
    if missing:
        return FuturesSimulationResult(
            "BLOCKED_MISSING_VERIFIED_INPUTS", str(initial), str(initial), "0",
            0, 0, 0, "0", None, None, "0", "0", "0", "0", "0", 0,
            blocked_reasons=tuple(dict.fromkeys(missing)),
        )

    rows = tuple(bars)
    bar_errors = _validate_bars(rows, config.bar_interval_seconds)
    if bar_errors:
        return FuturesSimulationResult(
            "BLOCKED_INVALID_MARKET_DATA", str(initial), str(initial), "0",
            0, 0, 0, "0", None, None, "0", "0", "0", "0", "0", 0,
            blocked_reasons=bar_errors,
        )
    if len(rows) < 2:
        return FuturesSimulationResult(
            "BLOCKED_INSUFFICIENT_BARS", str(initial), str(initial), "0",
            0, 0, 0, "0", None, None, "0", "0", "0", "0", "0", 0,
            blocked_reasons=("AT_LEAST_TWO_BARS_REQUIRED",),
        )

    items = tuple(sorted(candidates, key=lambda x: x.signal_time))
    if len({x.candidate_id for x in items}) != len(items):
        return FuturesSimulationResult(
            "BLOCKED_DUPLICATE_CANDIDATE_IDS", str(initial), str(initial), "0",
            0, 0, 0, "0", None, None, "0", "0", "0", "0", "0", 0,
            blocked_reasons=("DUPLICATE_CANDIDATE_ID",),
        )

    equity = initial
    peak = initial
    max_dd = D("0")
    trades: list[SimulatedTrade] = []
    rejected: list[tuple[str, tuple[str, ...]]] = []
    unresolved: list[str] = []
    daily_count: dict[str, int] = {}
    daily_pnl: dict[str, Decimal] = {}
    cursor = 0

    for candidate in items:
        if not _aware(candidate.signal_time):
            rejected.append((candidate.candidate_id, ("SIGNAL_TIMEZONE_MISSING",))); continue
        if candidate.side not in ("LONG", "SHORT"):
            rejected.append((candidate.candidate_id, ("INVALID_SIDE",))); continue
        lev = candidate.leverage
        if lev < 10 or lev > config.max_leverage:
            rejected.append((candidate.candidate_id, ("LEVERAGE_OUT_OF_RANGE",))); continue
        if candidate.max_hold_bars < 1:
            rejected.append((candidate.candidate_id, ("MAX_HOLD_BARS_INVALID",))); continue
        if candidate.liquidation_price is None:
            rejected.append((candidate.candidate_id, ("LIQUIDATION_PRICE_MISSING",))); continue
        if _dec(candidate.liquidation_price) <= 0:
            rejected.append((candidate.candidate_id, ("LIQUIDATION_PRICE_INVALID",))); continue

        day = candidate.signal_time.astimezone(timezone.utc).date().isoformat()
        if daily_count.get(day, 0) >= config.max_trades_per_utc_day:
            rejected.append((candidate.candidate_id, ("DAILY_TRADE_CAP_REACHED",))); continue
        if equity <= 0 or (peak - equity) / peak >= config.max_drawdown_fraction:
            rejected.append((candidate.candidate_id, ("DRAWDOWN_HALT_REACHED",))); continue

        entry_idx = next((i for i, b in enumerate(rows) if i >= cursor and b.timestamp > candidate.signal_time), None)
        if entry_idx is None:
            unresolved.append(candidate.candidate_id)
            break
        if candidate.signal_time < rows[entry_idx].timestamp and entry_idx > cursor and candidate.signal_time < rows[entry_idx - 1].timestamp:
            rejected.append((candidate.candidate_id, ("STALE_SIGNAL_AFTER_PRIOR_POSITION",)))
            continue
        raw_entry = rows[entry_idx].open
        entry_fill = _adverse_fill(raw_entry, candidate.side, True, config.slippage_per_side)
        stop = _dec(candidate.stop_price)
        target = _dec(candidate.target_price)
        liq = _dec(candidate.liquidation_price)
        if candidate.side == "LONG":
            if not stop < entry_fill < target or not liq < stop - entry_fill * config.liquidation_buffer_fraction:
                rejected.append((candidate.candidate_id, ("INVALID_LONG_GEOMETRY_OR_LIQUIDATION_BUFFER",))); continue
        else:
            if not target < entry_fill < stop or not liq > stop + entry_fill * config.liquidation_buffer_fraction:
                rejected.append((candidate.candidate_id, ("INVALID_SHORT_GEOMETRY_OR_LIQUIDATION_BUFFER",))); continue

        funding_rounds = ceil((candidate.max_hold_bars * config.bar_interval_seconds / 3600) / config.funding_interval_hours)
        funding_round_trip = abs(config.funding_rate_per_interval) * funding_rounds
        loss_today = max(D("0"), -daily_pnl.get(day, D("0")))
        request = SimulationRequest(
            symbol=evidence.symbol, leverage=lev, risk_fraction=config.risk_fraction,
            equity=equity, entry=entry_fill, stop=stop, side=candidate.side,
            daily_trade_count=daily_count.get(day, 0),
            daily_loss_fraction=loss_today / equity,
            aggregate_open_risk_fraction=D("0"),
        )
        sizing = SizingV2Input(
            realized_net_equity=float(equity), current_marked_equity=float(equity),
            high_watermark_equity=float(peak), entry_price=float(entry_fill),
            stop_price=float(stop), side=candidate.side, leverage=float(lev),
            fee_per_side=float(config.fee_per_side),
            slippage_per_side=float(config.slippage_per_side),
            funding_round_trip=float(funding_round_trip),
            gap_stop_buffer=float(config.gap_buffer_fraction),
            quantity_step=float(evidence.quantity_step),
            minimum_quantity=float(evidence.minimum_quantity),
            minimum_notional=float(config.minimum_notional),
            liquidation_buffer_verified=config.liquidation_model_verified,
            fees_verified=config.fees_verified,
            slippage_verified_or_stressed=True,
            funding_verified_or_conservatively_bounded=config.funding_bounded,
            venue_rules_verified=config.venue_rules_verified,
        )
        snapshot = PortfolioSnapshot(
            equity_usdt=float(equity), positions=(),
            realized_daily_pnl_usdt=float(daily_pnl.get(day, D("0"))),
            unrealized_daily_pnl_usdt=0.0, snapshot_id=f"paper-{day}-{candidate.candidate_id}",
        )
        decision = evaluate_tabdeal_paper_entry(request, evidence, snapshot, sizing)
        if not decision.permitted:
            rejected.append((candidate.candidate_id, decision.contract_reasons or (decision.reason,))); continue
        qty = _dec(decision.portfolio_sizing.sizing.quantity)
        notional = qty * entry_fill
        margin = notional / lev
        daily_count[day] = daily_count.get(day, 0) + 1

        exit_idx = None
        exit_reason = None
        exit_reference = None
        last_idx = min(len(rows) - 1, entry_idx + candidate.max_hold_bars - 1)
        for j in range(entry_idx, last_idx + 1):
            b = rows[j]
            adverse_mark = b.mark_low if candidate.side == "LONG" else b.mark_high
            direction = D("1") if candidate.side == "LONG" else D("-1")
            unrealized = (adverse_mark - entry_fill) * qty * direction
            mark_exit_fee = adverse_mark * qty * config.fee_per_side
            accrued_events = _funding_events(rows[entry_idx].timestamp, b.timestamp, config.funding_interval_hours)
            accrued_funding = notional * abs(config.funding_rate_per_interval) * accrued_events
            marked_equity = equity + unrealized - entry_fill * qty * config.fee_per_side - mark_exit_fee - accrued_funding
            peak = max(peak, marked_equity)
            current_dd = (peak - marked_equity) / peak if peak > 0 else D("1")
            max_dd = max(max_dd, current_dd)
            current_day = b.timestamp.astimezone(timezone.utc).date().isoformat()
            realized_today = daily_pnl.get(current_day, D("0"))

            liq_hit = b.mark_low <= liq if candidate.side == "LONG" else b.mark_high >= liq
            stop_hit = b.low <= stop if candidate.side == "LONG" else b.high >= stop
            target_hit = b.high >= target if candidate.side == "LONG" else b.low <= target
            if liq_hit:
                exit_reason = "LIQUIDATION"
                exit_reference = min(liq, b.open) if candidate.side == "LONG" else max(liq, b.open)
            elif stop_hit:
                exit_reason = "STOP_LOSS"
                exit_reference = min(stop, b.open) if candidate.side == "LONG" else max(stop, b.open)
            elif target_hit:
                exit_reason = "TAKE_PROFIT"
                exit_reference = target
            elif current_dd >= config.max_drawdown_fraction:
                exit_reason = "DRAWDOWN_HALT"
                exit_reference = min(b.close, b.low) if candidate.side == "LONG" else max(b.close, b.high)
            elif max(D("0"), -(realized_today + unrealized - entry_fill * qty * config.fee_per_side - mark_exit_fee - accrued_funding)) >= equity * config.daily_loss_stop_fraction:
                exit_reason = "DAILY_LOSS_HALT"
                exit_reference = min(b.close, b.low) if candidate.side == "LONG" else max(b.close, b.high)
            elif j == last_idx:
                if j < entry_idx + candidate.max_hold_bars - 1:
                    break
                exit_reason = "MAX_HOLD"
                exit_reference = b.close

            if exit_reason:
                exit_idx = j
                break

        if exit_idx is None:
            unresolved.append(candidate.candidate_id)
            break

        exit_bar = rows[exit_idx]
        exit_fill = _adverse_fill(exit_reference, candidate.side, False, config.slippage_per_side)
        direction = D("1") if candidate.side == "LONG" else D("-1")
        gross = direction * (exit_fill - entry_fill) * qty
        entry_fee = entry_fill * qty * config.fee_per_side
        exit_fee = exit_fill * qty * config.fee_per_side
        fees = entry_fee + exit_fee
        entry_slip = abs(entry_fill - raw_entry) * qty
        exit_slip = abs(exit_fill - exit_reference) * qty
        slippage_cost = entry_slip + exit_slip
        n_funding = _funding_events(rows[entry_idx].timestamp, exit_bar.timestamp, config.funding_interval_hours)
        max_mark_notional = qty * max(rows[k].mark_high for k in range(entry_idx, exit_idx + 1))
        funding_cost = max_mark_notional * abs(config.funding_rate_per_interval) * n_funding
        net = gross - fees - funding_cost
        equity += net
        exit_day = exit_bar.timestamp.astimezone(timezone.utc).date().isoformat()
        daily_pnl[exit_day] = daily_pnl.get(exit_day, D("0")) + net
        peak = max(peak, equity)
        max_dd = max(max_dd, (peak - equity) / peak if peak > 0 else D("1"))
        trades.append(SimulatedTrade(
            candidate.candidate_id, candidate.side, lev,
            rows[entry_idx].timestamp.isoformat(), exit_bar.timestamp.isoformat(),
            str(entry_fill), str(exit_fill), str(qty), str(notional), str(margin),
            str(gross), str(fees), str(slippage_cost), str(funding_cost),
            str(net), exit_reason, str(equity),
        ))
        cursor = exit_idx + 1

    gross_total = sum((_dec(t.gross_pnl) for t in trades), D("0"))
    fees_total = sum((_dec(t.fees) for t in trades), D("0"))
    slip_total = sum((_dec(t.slippage_cost) for t in trades), D("0"))
    funding_total = sum((_dec(t.funding_cost) for t in trades), D("0"))
    wins = sum(_dec(t.net_pnl) > 0 for t in trades)
    losses = sum(_dec(t.net_pnl) < 0 for t in trades)
    positive = sum((_dec(t.net_pnl) for t in trades if _dec(t.net_pnl) > 0), D("0"))
    negative = -sum((_dec(t.net_pnl) for t in trades if _dec(t.net_pnl) < 0), D("0"))
    pf = positive / negative if negative > 0 else (None if positive == 0 else D("Infinity"))
    expectancy = sum((_dec(t.net_pnl) for t in trades), D("0")) / len(trades) if trades else None
    status = "COMPLETED_RESEARCH_ONLY" if trades and not unresolved else ("NO_ELIGIBLE_TRADES" if not trades else "INCOMPLETE_UNRESOLVED_POSITIONS")
    return FuturesSimulationResult(
        status, str(initial), str(equity), str((equity - initial) / initial),
        len(trades), wins, losses, str(D(wins) / len(trades) if trades else D("0")),
        str(pf) if pf is not None else None,
        str(expectancy) if expectancy is not None else None,
        str(max_dd), str(gross_total), str(fees_total), str(slip_total),
        str(funding_total), sum(t.exit_reason == "LIQUIDATION" for t in trades),
        tuple(trades), tuple(rejected), tuple(unresolved), (),
    )
