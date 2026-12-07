from pathlib import Path

from scripts.ops.hes_operational_recovery_v1 import REPAIR_ORDER


def test_self_repair_contract_lists_every_deployed_recovery_worker_in_order():
    root = Path(__file__).resolve().parents[2]
    contract = (root / "docs/ops/SELF_REPAIR_AND_LEARNING_CONTRACT_V1.md").read_text(
        encoding="utf-8"
    )

    positions = []
    for service in REPAIR_ORDER:
        marker = f"`{service}`"
        assert marker in contract, f"self-repair contract omits deployed worker: {service}"
        positions.append(contract.index(marker))

    assert positions == sorted(positions), "self-repair contract order differs from REPAIR_ORDER"


def test_self_repair_contract_does_not_claim_deployed_monitor_is_still_a_draft():
    root = Path(__file__).resolve().parents[2]
    contract = (root / "docs/ops/SELF_REPAIR_AND_LEARNING_CONTRACT_V1.md").read_text(
        encoding="utf-8"
    )

    assert "bounded paper-worker recovery are deployed and timer-active" in contract
    assert "readiness-hardening changes in this PR are a Draft candidate and are not deployed" not in contract
    assert "This candidate is not production-active" not in contract
