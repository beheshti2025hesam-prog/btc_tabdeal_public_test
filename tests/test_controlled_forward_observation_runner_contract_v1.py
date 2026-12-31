import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "forward" / "controlled_forward_observation_runner_contract_v1.json"
RUNNER = ROOT / "forward" / "controlled_forward_observation_runner_v1.py"
OBSERVATION_PATH = ROOT / "forward" / "forward_observation_path_v1.py"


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


def test_runner_delegates_event_ingestion_and_keeps_completeness_gate():
    runner = RUNNER.read_text(encoding="utf-8")
    path = OBSERVATION_PATH.read_text(encoding="utf-8")
    assert "SequenceSemanticsRegistryV1.load_default()" not in runner
    assert "ingest_trade_events" in path
    assert "SOURCE_COMPLETENESS_UNVERIFIED" in path
    assert "sequence_contract_verified: bool" not in runner
    assert "RawTradeEventJournalV1" in runner
