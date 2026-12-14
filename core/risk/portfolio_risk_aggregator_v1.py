"""Fail-closed pure portfolio exposure aggregator; no exchange side effects."""
from dataclasses import dataclass
import math

@dataclass(frozen=True)
class OpenPositionRisk:
    symbol: str
    modeled_stop_risk_usdt: float
    initial_margin_usdt: float

@dataclass(frozen=True)
class PortfolioSnapshot:
    equity_usdt: float
    positions: tuple[OpenPositionRisk, ...]
    realized_daily_pnl_usdt: float
    unrealized_daily_pnl_usdt: float
    correlation_by_open_symbol: dict[str, float] | None = None
    correlation_evidence_verified: bool = False
    correlation_observations: int = 0
    snapshot_id: str = ""

@dataclass(frozen=True)
class PortfolioRiskState:
    approved: bool
    equity_usdt: float = 0.0
    existing_open_risk_usdt: float = 0.0
    existing_margin_usdt: float = 0.0
    daily_loss_usdt: float = 0.0
    candidate_correlation_multiplier: float = 1.0
    reason: str = "REJECTED"
    snapshot_id: str = ""

def aggregate_portfolio_risk(snapshot: PortfolioSnapshot, candidate_symbol: str) -> PortfolioRiskState:
    vals=(snapshot.equity_usdt,snapshot.realized_daily_pnl_usdt,snapshot.unrealized_daily_pnl_usdt)
    if not candidate_symbol or not all(math.isfinite(v) for v in vals) or snapshot.equity_usdt<=0:
        return PortfolioRiskState(False,reason="INVALID_SNAPSHOT_OR_EQUITY",snapshot_id=snapshot.snapshot_id)
    risks=[]; margins=[]; symbols=[]
    for p in snapshot.positions:
        if not p.symbol or not math.isfinite(p.modeled_stop_risk_usdt) or not math.isfinite(p.initial_margin_usdt) or p.modeled_stop_risk_usdt<0 or p.initial_margin_usdt<0:
            return PortfolioRiskState(False,reason="INVALID_OPEN_POSITION_RISK",snapshot_id=snapshot.snapshot_id)
        risks.append(p.modeled_stop_risk_usdt); margins.append(p.initial_margin_usdt); symbols.append(p.symbol)
    if len(set(symbols))!=len(symbols):
        return PortfolioRiskState(False,reason="DUPLICATE_OPEN_POSITION_SYMBOL_REQUIRES_POSITION_IDS",snapshot_id=snapshot.snapshot_id)
    open_risk=sum(risks); margin=sum(margins)
    daily_loss=max(0.0,-(snapshot.realized_daily_pnl_usdt+snapshot.unrealized_daily_pnl_usdt))
    multiplier=1.0
    if symbols:
        corr=snapshot.correlation_by_open_symbol or {}
        if not snapshot.correlation_evidence_verified or snapshot.correlation_observations<500:
            return PortfolioRiskState(False,equity_usdt=snapshot.equity_usdt,existing_open_risk_usdt=open_risk,existing_margin_usdt=margin,daily_loss_usdt=daily_loss,reason="CORRELATION_EVIDENCE_MISSING_OR_INSUFFICIENT",snapshot_id=snapshot.snapshot_id)
        if any(sym not in corr for sym in symbols):
            return PortfolioRiskState(False,equity_usdt=snapshot.equity_usdt,existing_open_risk_usdt=open_risk,existing_margin_usdt=margin,daily_loss_usdt=daily_loss,reason="CORRELATION_PAIR_MISSING",snapshot_id=snapshot.snapshot_id)
        values=[corr[sym] for sym in symbols]
        if not all(math.isfinite(v) and -1<=v<=1 for v in values):
            return PortfolioRiskState(False,equity_usdt=snapshot.equity_usdt,existing_open_risk_usdt=open_risk,existing_margin_usdt=margin,daily_loss_usdt=daily_loss,reason="INVALID_CORRELATION_VALUE",snapshot_id=snapshot.snapshot_id)
        # Conservative: correlation magnitude increases candidate risk; no hedge/diversification credit.
        multiplier=1.0+max(abs(v) for v in values)
    return PortfolioRiskState(True,snapshot.equity_usdt,open_risk,margin,daily_loss,multiplier,"AGGREGATED_FOR_RESEARCH_ONLY",snapshot.snapshot_id)
