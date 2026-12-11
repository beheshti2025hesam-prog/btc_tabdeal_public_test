"""Fail-closed gate for Tabdeal BTC_USDT derivatives paper simulation.

This module intentionally does not invent a liquidation formula or venue fees.
It is a precondition checker only; it cannot place orders or enable execution.
"""
from dataclasses import dataclass
from decimal import Decimal
from typing import Mapping

REQUIRED_EVIDENCE = (
    "max_leverage",
    "maintenance_margin_tiers",
    "liquidation_formula",
    "mark_price_rules",
    "funding_schedule_and_history",
    "fee_schedule",
    "quantity_step_and_minimum",
    "price_tick",
    "position_mode",
    "margin_mode",
    "stop_trigger_semantics",
)

@dataclass(frozen=True)
class ContractEvidence:
    venue: str
    symbol: str
    max_leverage: int | None = None
    maintenance_margin_tiers: tuple[Mapping, ...] = ()
    liquidation_formula_id: str | None = None
    mark_price_rules_id: str | None = None
    funding_schedule_id: str | None = None
    fee_schedule_id: str | None = None
    quantity_step: Decimal | None = None
    minimum_quantity: Decimal | None = None
    price_tick: Decimal | None = None
    position_mode: str | None = None
    margin_mode: str | None = None
    stop_trigger_semantics: str | None = None
    evidence_hashes: Mapping[str, str] | None = None

    def missing(self) -> tuple[str, ...]:
        checks = {
            "max_leverage": self.max_leverage is not None and self.max_leverage >= 1,
            "maintenance_margin_tiers": bool(self.maintenance_margin_tiers),
            "liquidation_formula": bool(self.liquidation_formula_id),
            "mark_price_rules": bool(self.mark_price_rules_id),
            "funding_schedule_and_history": bool(self.funding_schedule_id),
            "fee_schedule": bool(self.fee_schedule_id),
            "quantity_step_and_minimum": self.quantity_step is not None and self.quantity_step > 0 and self.minimum_quantity is not None and self.minimum_quantity > 0,
            "price_tick": self.price_tick is not None and self.price_tick > 0,
            "position_mode": self.position_mode in ("ONE_WAY", "HEDGE"),
            "margin_mode": self.margin_mode in ("ISOLATED", "CROSS"),
            "stop_trigger_semantics": bool(self.stop_trigger_semantics),
        }
        return tuple(k for k in REQUIRED_EVIDENCE if not checks[k])

@dataclass(frozen=True)
class SimulationRequest:
    symbol: str
    leverage: int
    risk_fraction: Decimal
    equity: Decimal
    entry: Decimal
    stop: Decimal
    side: str
    daily_trade_count: int = 0
    daily_loss_fraction: Decimal = Decimal("0")
    aggregate_open_risk_fraction: Decimal = Decimal("0")

@dataclass(frozen=True)
class SimulationGateResult:
    permitted: bool
    reasons: tuple[str, ...]
    notional: Decimal | None = None
    initial_margin: Decimal | None = None
    max_loss_budget: Decimal | None = None

def validate_simulation_request(req: SimulationRequest, evidence: ContractEvidence) -> SimulationGateResult:
    reasons = []
    if evidence.venue != "tabdeal" or evidence.symbol != req.symbol or req.symbol != "BTC_USDT":
        reasons.append("VENUE_OR_SYMBOL_SCOPE_MISMATCH")
    missing = evidence.missing()
    if missing:
        reasons.extend("CONTRACT_EVIDENCE_MISSING:" + x for x in missing)
    if not 10 <= req.leverage <= 20:
        reasons.append("LEVERAGE_OUTSIDE_APPROVED_SIMULATION_BAND")
    elif evidence.max_leverage is not None and req.leverage > evidence.max_leverage:
        reasons.append("REQUESTED_LEVERAGE_EXCEEDS_VERIFIED_MAXIMUM")
    if req.equity <= 0 or req.entry <= 0 or req.stop <= 0:
        reasons.append("NON_POSITIVE_EQUITY_OR_PRICE")
    if req.risk_fraction != Decimal("0.0025"):
        reasons.append("INITIAL_RISK_MUST_EQUAL_0_25_PERCENT")
    if req.side not in ("LONG", "SHORT"):
        reasons.append("INVALID_SIDE")
    elif req.side == "LONG" and not req.stop < req.entry:
        reasons.append("LONG_STOP_GE_ENTRY")
    elif req.side == "SHORT" and not req.stop > req.entry:
        reasons.append("SHORT_STOP_LE_ENTRY")
    if req.daily_trade_count >= 5:
        reasons.append("DAILY_TRADE_CAP_REACHED")
    if req.daily_loss_fraction >= Decimal("0.01"):
        reasons.append("DAILY_LOSS_STOP_REACHED")
    if req.aggregate_open_risk_fraction + req.risk_fraction > Decimal("0.005"):
        reasons.append("AGGREGATE_OPEN_RISK_CAP_EXCEEDED")
    if reasons:
        return SimulationGateResult(False, tuple(reasons))
    stop_fraction = abs(req.entry - req.stop) / req.entry
    if stop_fraction <= 0:
        return SimulationGateResult(False, ("INVALID_STOP_DISTANCE",))
    risk_budget = req.equity * req.risk_fraction
    notional = risk_budget / stop_fraction
    margin = notional / Decimal(req.leverage)
    return SimulationGateResult(True, (), notional, margin, risk_budget)
