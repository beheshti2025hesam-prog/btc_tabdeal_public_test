from decimal import Decimal as D

from core.paper.derivatives_contract_gate_v1 import ContractEvidence, SimulationRequest, validate_simulation_request


def test_tabdeal_contract_missing_evidence_blocks_futures_simulation():
    evidence = ContractEvidence(venue="tabdeal", symbol="BTC_USDT")
    request = SimulationRequest(
        symbol="BTC_USDT", leverage=15, risk_fraction=D("0.0025"),
        equity=D("1000"), entry=D("65000"), stop=D("64500"), side="LONG",
    )
    result = validate_simulation_request(request, evidence)
    assert result.permitted is False
    assert any(reason.startswith("CONTRACT_EVIDENCE_MISSING:") for reason in result.reasons)
    assert result.notional is None
