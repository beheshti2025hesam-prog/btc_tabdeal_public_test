import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "forward" / "controlled_forward_observation_runner_contract_v1.json"
RUNNER = ROOT / "forward" / "controlled_forward_observation_runner_v1.py"


def test_runner_contract_does_not_require_trade_sequence_capability():
    contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
    assert contract["sequence_registry_required"] is False
    assert contract["registry_sha256_pinned_in_code"] is False
    assert contract["tabdeal_broadcast_sequence_status"] == "OPAQUE_METADATA_CONFIRMED_NO_RUNTIME_CAPABILITY"
    assert contract["block_reason"] is None
    assert contract["decision_grade"] is False
    assert contract["replay_supported"] is False
    assert contract["block_before_network"] is False
    assert contract["block_before_session_write"] is False
    assert contract["fail_closed"] is True


def test_runner_source_uses_event_ingestion_and_completeness_gate():
    source = RUNNER.read_text(encoding="utf-8")
    assert "SequenceSemanticsRegistryV1.load_default()" not in source
    assert "ingest_trade_events" in source
    assert "SOURCE_COMPLETENESS_UNVERIFIED" in source
    assert "sequence_contract_verified: bool" not in source
    assert "RawTradeEventJournalV1" in source
