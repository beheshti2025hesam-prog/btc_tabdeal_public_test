"""Fail-closed bridge from Tabdeal contract evidence to portfolio-aware paper sizing."""
from dataclasses import dataclass
import re
from core.paper.derivatives_contract_gate_v1 import ContractEvidence, SimulationRequest, validate_simulation_request
from core.risk.adaptive_position_sizing_v2 import SizingV2Input
from core.risk.portfolio_risk_aggregator_v1 import PortfolioSnapshot
from scripts.portfolio_sizing_gate_v1 import PortfolioSizingDecision, evaluate_portfolio_candidate

FUTURES_MAX_OBSERVED_FEE_PER_SIDE = 0.0011
MIN_STRESSED_SLIPPAGE_PER_SIDE = 0.0005
_REQUIRED_HASH_KEYS = ("max_leverage","maintenance_margin_tiers","liquidation_formula","mark_price_rules","funding_schedule_and_history","fee_schedule","quantity_step_and_minimum","price_tick","position_mode","margin_mode","stop_trigger_semantics")
@dataclass(frozen=True)
class TabdealPaperEntryDecision:
    permitted: bool
    contract_reasons: tuple[str, ...] = ()
    portfolio_sizing: PortfolioSizingDecision | None = None
    reason: str = "REJECTED"

def _hashes_complete(evidence: ContractEvidence) -> bool:
    hashes=evidence.evidence_hashes or {}
    return all(isinstance(hashes.get(k),str) and re.fullmatch(r"[0-9a-fA-F]{64}",hashes[k]) for k in _REQUIRED_HASH_KEYS)

def evaluate_tabdeal_paper_entry(request: SimulationRequest, evidence: ContractEvidence, snapshot: PortfolioSnapshot, sizing: SizingV2Input) -> TabdealPaperEntryDecision:
    if not _hashes_complete(evidence): return TabdealPaperEntryDecision(False,("CONTRACT_EVIDENCE_HASHES_MISSING_OR_INVALID",),reason="CONTRACT_EVIDENCE_HASHES_MISSING_OR_INVALID")
    if (sizing.leverage != request.leverage or sizing.entry_price != float(request.entry) or sizing.stop_price != float(request.stop) or sizing.side != request.side):
        return TabdealPaperEntryDecision(False,("SIMULATION_AND_SIZING_INPUT_MISMATCH",),reason="SIMULATION_AND_SIZING_INPUT_MISMATCH")
    if sizing.fee_per_side < FUTURES_MAX_OBSERVED_FEE_PER_SIDE:
        return TabdealPaperEntryDecision(False,("FEE_STRESS_BELOW_MAX_OBSERVED_FUTURES_RATE",),reason="FEE_STRESS_BELOW_MAX_OBSERVED_FUTURES_RATE")
    if sizing.slippage_per_side < MIN_STRESSED_SLIPPAGE_PER_SIDE:
        return TabdealPaperEntryDecision(False,("SLIPPAGE_STRESS_BELOW_MINIMUM",),reason="SLIPPAGE_STRESS_BELOW_MINIMUM")
    contract=validate_simulation_request(request,evidence)
    if not contract.permitted: return TabdealPaperEntryDecision(False,contract.reasons,reason="CONTRACT_GATE_REJECTED")
    if abs(float(request.equity)-snapshot.equity_usdt)>0.01:
        return TabdealPaperEntryDecision(False,("REQUEST_AND_PORTFOLIO_EQUITY_MISMATCH",),reason="REQUEST_AND_PORTFOLIO_EQUITY_MISMATCH")
    decision=evaluate_portfolio_candidate(snapshot,request.symbol,sizing)
    if not decision.approved: return TabdealPaperEntryDecision(False,(),decision,decision.reason)
    if decision.sizing.notional>float(contract.notional)+1e-8 or decision.sizing.initial_margin>float(contract.initial_margin)+1e-8:
        return TabdealPaperEntryDecision(False,("COST_AWARE_SIZE_EXCEEDS_CONTRACT_GATE",),decision,"COST_AWARE_SIZE_EXCEEDS_CONTRACT_GATE")
    return TabdealPaperEntryDecision(True,(),decision,"APPROVED_FOR_PAPER_RESEARCH_ONLY")
