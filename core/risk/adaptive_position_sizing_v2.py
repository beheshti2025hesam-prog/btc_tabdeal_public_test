"""Research-only portfolio-aware sizing. No exchange or execution side effects."""
from dataclasses import dataclass
from decimal import Decimal, ROUND_FLOOR
import math

@dataclass(frozen=True)
class SizingV2Input:
    realized_net_equity: float
    current_marked_equity: float
    high_watermark_equity: float
    entry_price: float
    stop_price: float
    side: str
    leverage: float
    fee_per_side: float
    slippage_per_side: float
    funding_round_trip: float
    gap_stop_buffer: float
    existing_open_risk: float = 0.0
    correlation_risk_multiplier: float = 1.0
    realized_daily_loss: float = 0.0
    unrealized_daily_loss: float = 0.0
    existing_margin: float = 0.0
    quantity_step: float = 0.0
    minimum_quantity: float = 0.0
    minimum_notional: float = 0.0
    liquidation_buffer_verified: bool = False
    fees_verified: bool = False
    slippage_verified_or_stressed: bool = False
    funding_verified_or_conservatively_bounded: bool = False
    venue_rules_verified: bool = False

@dataclass(frozen=True)
class SizingV2Result:
    approved: bool
    quantity: float = 0.0
    notional: float = 0.0
    initial_margin: float = 0.0
    conservative_equity: float = 0.0
    risk_budget: float = 0.0
    modeled_loss_at_stop: float = 0.0
    modeled_loss_fraction: float = 0.0
    drawdown_multiplier: float = 0.0
    reason: str = "rejected"

def _finite_nonnegative(values):
    return all(math.isfinite(v) and v >= 0 for v in values)

def size_portfolio_aware(x: SizingV2Input) -> SizingV2Result:
    positive=(x.realized_net_equity,x.current_marked_equity,x.high_watermark_equity,x.entry_price,x.stop_price,x.leverage)
    if not all(math.isfinite(v) and v>0 for v in positive): return SizingV2Result(False,reason="INVALID_OR_NONFINITE_CORE_INPUT")
    nonneg=(x.fee_per_side,x.slippage_per_side,x.funding_round_trip,x.gap_stop_buffer,x.existing_open_risk,x.correlation_risk_multiplier,x.realized_daily_loss,x.unrealized_daily_loss,x.existing_margin,x.quantity_step,x.minimum_quantity,x.minimum_notional)
    if not _finite_nonnegative(nonneg): return SizingV2Result(False,reason="INVALID_COST_OR_PORTFOLIO_INPUT")
    if x.side not in ("LONG","SHORT") or (x.side=="LONG" and x.stop_price>=x.entry_price) or (x.side=="SHORT" and x.stop_price<=x.entry_price): return SizingV2Result(False,reason="INVALID_SIDE_OR_STOP")
    if x.leverage<1 or x.leverage>20: return SizingV2Result(False,reason="LEVERAGE_OUT_OF_BOUNDS")
    if not (x.liquidation_buffer_verified and x.fees_verified and x.slippage_verified_or_stressed and x.funding_verified_or_conservatively_bounded and x.venue_rules_verified): return SizingV2Result(False,reason="EXECUTION_COST_LIQUIDATION_OR_VENUE_EVIDENCE_MISSING")
    if x.quantity_step<=0 or x.minimum_quantity<=0 or x.minimum_notional<=0: return SizingV2Result(False,reason="VENUE_LOT_AND_MINIMUM_RULES_REQUIRED")
    if not 1.0<=x.correlation_risk_multiplier<=2.0: return SizingV2Result(False,reason="CORRELATION_MULTIPLIER_OUT_OF_BOUNDS")
    eq=min(x.realized_net_equity,x.current_marked_equity)
    if eq<=0: return SizingV2Result(False,reason="NONPOSITIVE_CONSERVATIVE_EQUITY")
    dd=max(0.0,1.0-x.current_marked_equity/x.high_watermark_equity)
    if dd>=0.08: return SizingV2Result(False,conservative_equity=eq,reason="DRAWDOWN_HALT_8_PERCENT")
    dd_mult=1.0 if dd<0.02 else (0.5 if dd<0.05 else 0.25)
    daily_loss=x.realized_daily_loss+x.unrealized_daily_loss
    if daily_loss>=eq*0.01: return SizingV2Result(False,conservative_equity=eq,drawdown_multiplier=dd_mult,reason="DAILY_LOSS_HALT_1_PERCENT")
    remaining_heat=max(0.0,eq*0.005-x.existing_open_risk)
    remaining_day=max(0.0,eq*0.01-daily_loss)
    risk_budget=min(eq*0.0025*dd_mult,remaining_heat,remaining_day)/x.correlation_risk_multiplier
    if risk_budget<=0: return SizingV2Result(False,conservative_equity=eq,reason="NO_REMAINING_RISK_CAPACITY")
    stop_fraction=abs(x.entry_price-x.stop_price)/x.entry_price
    loss_fraction=stop_fraction+2*x.fee_per_side+2*x.slippage_per_side+x.funding_round_trip+x.gap_stop_buffer
    if not math.isfinite(loss_fraction) or loss_fraction<=0: return SizingV2Result(False,reason="INVALID_STRESSED_STOP_LOSS_FRACTION")
    margin_cap=min(eq*0.02,max(0.0,eq*0.25-x.existing_margin))
    notional=min(risk_budget/loss_fraction,margin_cap*x.leverage)
    raw_qty=Decimal(str(notional))/Decimal(str(x.entry_price))
    step=Decimal(str(x.quantity_step))
    qty=float((raw_qty/step).to_integral_value(rounding=ROUND_FLOOR)*step)
    notional=qty*x.entry_price
    margin=notional/x.leverage
    modeled=notional*loss_fraction
    if qty<=0 or qty<x.minimum_quantity or notional<x.minimum_notional: return SizingV2Result(False,conservative_equity=eq,risk_budget=risk_budget,drawdown_multiplier=dd_mult,reason="BELOW_VENUE_MINIMUM_NO_UPWARD_ROUNDING")
    if margin>margin_cap+1e-9 or modeled>risk_budget+1e-9: return SizingV2Result(False,conservative_equity=eq,risk_budget=risk_budget,drawdown_multiplier=dd_mult,reason="SIZING_CAP_INVARIANT_BREACH")
    return SizingV2Result(True,qty,notional,margin,eq,risk_budget,modeled,loss_fraction,dd_mult,"APPROVED_FOR_RESEARCH_ONLY")
