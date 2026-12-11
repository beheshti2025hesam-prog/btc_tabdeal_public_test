"""Research-only composition of portfolio aggregation and adaptive sizing. Pure helper; no account reads or order placement."""
from dataclasses import dataclass, replace
import math
from core.risk.adaptive_position_sizing_v2 import SizingV2Input, SizingV2Result, size_portfolio_aware
from core.risk.portfolio_risk_aggregator_v1 import PortfolioRiskState, PortfolioSnapshot, aggregate_portfolio_risk

@dataclass(frozen=True)
class PortfolioSizingDecision:
    approved: bool
    sizing: SizingV2Result | None = None
    portfolio: PortfolioRiskState | None = None
    reason: str = "REJECTED"

def evaluate_portfolio_candidate(snapshot: PortfolioSnapshot, candidate_symbol: str, sizing_input: SizingV2Input) -> PortfolioSizingDecision:
    if not candidate_symbol: return PortfolioSizingDecision(False, reason="CANDIDATE_SYMBOL_REQUIRED")
    if any(p.symbol == candidate_symbol for p in snapshot.positions): return PortfolioSizingDecision(False, reason="CANDIDATE_SYMBOL_ALREADY_OPEN")
    if (not math.isfinite(snapshot.equity_usdt) or not math.isfinite(sizing_input.current_marked_equity) or abs(snapshot.equity_usdt-sizing_input.current_marked_equity)>0.01): return PortfolioSizingDecision(False, reason="PORTFOLIO_SNAPSHOT_EQUITY_MISMATCH")
    portfolio=aggregate_portfolio_risk(snapshot,candidate_symbol)
    if not portfolio.approved: return PortfolioSizingDecision(False,portfolio=portfolio,reason=portfolio.reason)
    combined=replace(sizing_input,existing_open_risk=portfolio.existing_open_risk_usdt,existing_margin=portfolio.existing_margin_usdt,correlation_risk_multiplier=portfolio.candidate_correlation_multiplier,realized_daily_loss=portfolio.daily_loss_usdt,unrealized_daily_loss=0.0)
    sized=size_portfolio_aware(combined)
    return PortfolioSizingDecision(sized.approved,sized,portfolio,sized.reason)
