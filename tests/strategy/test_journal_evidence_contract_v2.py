import copy
import hashlib
from datetime import datetime, timedelta, timezone

import pytest

from forward.journal_evidence_contract_v2 import (
    CANDIDATE_REQUIRED,
    NO_TRADE_REQUIRED,
    OUTCOME_REQUIRED,
    validate_candidate_record,
    validate_no_trade_record,
    validate_outcome_record,
)


NOW = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
STAMP = NOW.isoformat()
HASH = hashlib.sha256(b"hes-journal-v2-fixture").hexdigest()


def _snapshot(name="fixture"):
    return {
        "artifact_id": name,
        "sha256": HASH,
        "captured_at": STAMP,
        "media_type": "application/json",
        "locator": f"artifact://{name}",
    }


def _cost():
    return {
        "status": "VERIFIED",
        "venue": "gateio",
        "instrument": "BTC_USDT_SPOT",
        "method": "captured_fee_schedule_plus_independent_slippage_sample",
        "captured_at": STAMP,
        "evidence_snapshot": _snapshot("cost-evidence"),
        "fee_schedule_sha256": HASH,
        "slippage_model_sha256": HASH,
    }


def _assignment():
    return {
        "role": "OOS",
        "preregistration_id": "hes-oos-prereg-2026-12",
        "preregistration_sha256": HASH,
        "assigned_at": (NOW - timedelta(days=1)).isoformat(),
        "window_start": (NOW - timedelta(days=1)).isoformat(),
        "window_end": (NOW + timedelta(days=30)).isoformat(),
        "purge_gap_seconds": 900,
        "evaluation_mode": "LIVE_PROSPECTIVE",
        "evaluation_started_at": (NOW - timedelta(days=1)).isoformat(),
        "oos_window_start": (NOW - timedelta(days=1)).isoformat(),
        "assignment_sha256": HASH,
    }


def _candidate():
    return {
        "schema": "hes_journal_evidence_contract_v2",
        "contract_version": "2.0.0",
        "event_id": "candidate-v2-001",
        "event_type": "CANDIDATE",
        "recorded_at": STAMP,
        "observed_at": STAMP,
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "source": "gateio_public_spot",
        "family": {
            "family_id": "trend_breakout",
            "family_version": "2.0.0",
            "variant_id": "trend-breakout-cost-aware",
        },
        "mother_decision": {
            "decision_id": "mother-decision-001",
            "decision_class": "APPROVED",
            "decision_sha256": HASH,
        },
        "gate_evidence": {
            name: {"status": "PASS", "evidence_snapshot": _snapshot(f"{name}-evidence")}
            for name in ("news", "confirmation", "risk")
        },
        "market_snapshot": _snapshot("market-snapshot"),
        "raw_inputs": [_snapshot("closed-candle-batch")],
        "cost_evidence": _cost(),
        "dataset_assignment": _assignment(),
        "source_manifest_sha256": HASH,
    }


def _no_trade():
    record = _candidate()
    record.pop("family")
    record["event_id"] = "no-trade-v2-001"
    record["event_type"] = "NO_TRADE"
    record["mother_decision"]["decision_id"] = "mother-no-trade-001"
    record["mother_decision"]["decision_class"] = "NO_TRADE"
    return record


def _outcome(candidate=None):
    candidate = candidate or _candidate()
    return {
        "schema": "hes_journal_evidence_contract_v2",
        "contract_version": "2.0.0",
        "event_id": f"outcome-v2:{candidate['event_id']}",
        "event_type": "OUTCOME",
        "recorded_at": (NOW + timedelta(hours=4)).isoformat(),
        "candidate_event_id": candidate["event_id"],
        "candidate_record_sha256": HASH,
        "candidate_observed_at": candidate["observed_at"],
        "resolved_at": (NOW + timedelta(hours=4)).isoformat(),
        "outcome_class": "TRADE_SUCCESS",
        "outcome_semantics": "PAPER_FILL_CONFIRMED",
        "paper_fill_confirmed": True,
        "performance_eligible": False,
        "training_label_eligible": False,
        "outcome_snapshot": _snapshot("outcome-snapshot"),
        "resolution_evidence": [_snapshot("closed-outcome-candle")],
        "cost_evidence": _cost(),
        "dataset_assignment": copy.deepcopy(candidate["dataset_assignment"]),
        "candidate_assignment_sha256": candidate["dataset_assignment"]["assignment_sha256"],
        "source_manifest_sha256": HASH,
    }


def test_valid_candidate_and_outcome_contracts_pass():
    candidate = _candidate()
    validate_candidate_record(candidate)
    outcome = _outcome(candidate)
    from forward.journal_evidence_contract_v2 import canonical_record_sha256
    outcome["candidate_record_sha256"] = canonical_record_sha256(candidate)
    validate_outcome_record(outcome, candidate_record=candidate)


@pytest.mark.parametrize("field", sorted(CANDIDATE_REQUIRED))
def test_each_required_candidate_field_is_enforced(field):
    candidate = _candidate()
    del candidate[field]
    with pytest.raises(ValueError, match="MISSING_FIELDS"):
        validate_candidate_record(candidate)


@pytest.mark.parametrize("field", sorted(NO_TRADE_REQUIRED))
def test_each_required_standalone_no_trade_field_is_enforced(field):
    record = _no_trade()
    del record[field]
    with pytest.raises(ValueError, match="MISSING_FIELDS"):
        validate_no_trade_record(record)


def test_standalone_no_trade_without_family_passes():
    record = _no_trade()
    assert "family" not in record
    validate_no_trade_record(record)


def test_standalone_no_trade_rejects_non_no_trade_mother_decision():
    record = _no_trade()
    record["mother_decision"]["decision_class"] = "APPROVED"
    with pytest.raises(ValueError, match="DECISION_CLASS_MUST_BE_NO_TRADE"):
        validate_no_trade_record(record)


@pytest.mark.parametrize("field", sorted(OUTCOME_REQUIRED))
def test_each_required_outcome_field_is_enforced(field):
    candidate = _candidate()
    outcome = _outcome(candidate)
    from forward.journal_evidence_contract_v2 import canonical_record_sha256
    outcome["candidate_record_sha256"] = canonical_record_sha256(candidate)
    del outcome[field]
    with pytest.raises(ValueError, match="MISSING_FIELDS"):
        validate_outcome_record(outcome, candidate_record=candidate)


@pytest.mark.parametrize("field", ["artifact_id", "sha256", "captured_at", "media_type", "locator"])
def test_each_snapshot_field_is_enforced(field):
    candidate = _candidate()
    del candidate["market_snapshot"][field]
    with pytest.raises(ValueError):
        validate_candidate_record(candidate)


@pytest.mark.parametrize("field", ["family_id", "family_version", "variant_id"])
def test_each_family_identity_field_is_enforced(field):
    candidate = _candidate()
    del candidate["family"][field]
    with pytest.raises(ValueError):
        validate_candidate_record(candidate)


@pytest.mark.parametrize("field", [
    "role", "preregistration_id", "preregistration_sha256", "assigned_at",
    "window_start", "window_end", "purge_gap_seconds", "assignment_sha256",
    "evaluation_mode", "evaluation_started_at", "oos_window_start",
])
def test_each_train_oos_assignment_field_is_enforced(field):
    candidate = _candidate()
    del candidate["dataset_assignment"][field]
    with pytest.raises(ValueError):
        validate_candidate_record(candidate)


@pytest.mark.parametrize("field", [
    "status", "venue", "instrument", "method", "captured_at", "evidence_snapshot",
    "fee_schedule_sha256", "slippage_model_sha256",
])
def test_each_cost_evidence_field_is_enforced(field):
    candidate = _candidate()
    del candidate["cost_evidence"][field]
    with pytest.raises(ValueError):
        validate_candidate_record(candidate)


@pytest.mark.parametrize("gate", ["news", "confirmation", "risk"])
def test_each_gate_requires_status_and_captured_evidence(gate):
    candidate = _candidate()
    candidate["gate_evidence"][gate] = {"status": "PASS"}
    with pytest.raises(ValueError, match="STATUS_AND_SNAPSHOT_REQUIRED"):
        validate_candidate_record(candidate)


def test_missing_raw_input_evidence_fails_closed():
    candidate = _candidate()
    candidate["raw_inputs"] = []
    with pytest.raises(ValueError, match="NONEMPTY_LIST_REQUIRED"):
        validate_candidate_record(candidate)


def test_future_snapshot_is_rejected():
    candidate = _candidate()
    candidate["market_snapshot"]["captured_at"] = (
        NOW + timedelta(seconds=1)
    ).isoformat()
    with pytest.raises(ValueError, match="CAPTURE_AFTER_RECORD"):
        validate_candidate_record(candidate)


def test_naive_timestamp_is_rejected():
    candidate = _candidate()
    candidate["observed_at"] = "2026-12-19T12:00:00"
    with pytest.raises(ValueError, match="TIMEZONE_REQUIRED"):
        validate_candidate_record(candidate)


def test_unverified_costs_cannot_claim_verification_hashes():
    candidate = _candidate()
    candidate["cost_evidence"]["status"] = "UNVERIFIED"
    with pytest.raises(ValueError, match="UNVERIFIED_COST_HASH_MUST_NOT_BE_CLAIMED"):
        validate_candidate_record(candidate)


def test_verified_costs_require_both_fee_and_slippage_hashes():
    candidate = _candidate()
    candidate["cost_evidence"]["slippage_model_sha256"] = None
    with pytest.raises(ValueError, match="INVALID_SHA256"):
        validate_candidate_record(candidate)


def test_train_oos_assignment_must_be_prospective_and_inside_window():
    candidate = _candidate()
    candidate["dataset_assignment"]["assigned_at"] = (
        NOW + timedelta(seconds=1)
    ).isoformat()
    with pytest.raises(ValueError, match="ASSIGNMENT_NOT_PROSPECTIVE"):
        validate_candidate_record(candidate)


def test_historical_train_replay_uses_separate_market_and_evaluation_clocks():
    candidate = _candidate()
    assignment = candidate["dataset_assignment"]
    assignment.update({
        "role": "TRAIN",
        "evaluation_mode": "HISTORICAL_REPLAY",
        "window_start": (NOW - timedelta(days=20)).isoformat(),
        "window_end": (NOW - timedelta(days=3)).isoformat(),
        "assigned_at": (NOW - timedelta(days=3)).isoformat(),
        "evaluation_started_at": (NOW - timedelta(days=2, hours=1)).isoformat(),
        "oos_window_start": (NOW - timedelta(days=2)).isoformat(),
        "purge_gap_seconds": 86400,
    })
    candidate["observed_at"] = (NOW - timedelta(days=10)).isoformat()
    validate_candidate_record(candidate)


def test_historical_train_replay_is_blocked_if_started_at_or_after_oos():
    candidate = _candidate()
    assignment = candidate["dataset_assignment"]
    assignment.update({
        "role": "TRAIN",
        "evaluation_mode": "HISTORICAL_REPLAY",
        "window_start": (NOW - timedelta(days=20)).isoformat(),
        "window_end": (NOW - timedelta(days=3)).isoformat(),
        "assigned_at": (NOW - timedelta(days=3)).isoformat(),
        "evaluation_started_at": (NOW - timedelta(days=2)).isoformat(),
        "oos_window_start": (NOW - timedelta(days=2)).isoformat(),
        "purge_gap_seconds": 86400,
    })
    candidate["observed_at"] = (NOW - timedelta(days=10)).isoformat()
    with pytest.raises(ValueError, match="HISTORICAL_TRAIN_REPLAY_LEAKAGE_OR_PURGE_GAP"):
        validate_candidate_record(candidate)


def test_oos_assignment_must_be_frozen_before_oos_window():
    candidate = _candidate()
    candidate["dataset_assignment"]["assigned_at"] = (NOW - timedelta(hours=12)).isoformat()
    candidate["dataset_assignment"]["evaluation_started_at"] = (NOW - timedelta(hours=1)).isoformat()
    with pytest.raises(ValueError, match="ASSIGNMENT_NOT_PREREGISTERED_BEFORE_OOS"):
        validate_candidate_record(candidate)


def test_historical_replay_cannot_be_used_for_oos():
    candidate = _candidate()
    candidate["dataset_assignment"]["evaluation_mode"] = "HISTORICAL_REPLAY"
    with pytest.raises(ValueError, match="OOS_MUST_BE_LOCKED_BEFORE_PROSPECTIVE_WINDOW"):
        validate_candidate_record(candidate)


def test_outcome_cannot_change_candidate_train_oos_assignment():
    candidate = _candidate()
    outcome = _outcome(candidate)
    outcome["dataset_assignment"]["role"] = "TRAIN"
    outcome["dataset_assignment"]["assignment_sha256"] = "a" * 64
    from forward.journal_evidence_contract_v2 import canonical_record_sha256
    outcome["candidate_record_sha256"] = canonical_record_sha256(candidate)
    with pytest.raises(ValueError, match="TRAIN_OOS_ASSIGNMENT_CHANGED"):
        validate_outcome_record(outcome, candidate_record=candidate)


def test_outcome_must_reference_exact_candidate_digest():
    outcome = _outcome()
    outcome["candidate_record_sha256"] = "bad"
    with pytest.raises(ValueError, match="INVALID_SHA256"):
        validate_outcome_record(outcome, candidate_record=_candidate())


def test_invalid_event_class_fails_closed():
    candidate = _candidate()
    candidate["mother_decision"]["decision_class"] = "EXECUTE"
    with pytest.raises(ValueError, match="decision_class:INVALID"):
        validate_candidate_record(candidate)


def test_v2_validator_does_not_mutate_input_record():
    candidate = _candidate()
    before = copy.deepcopy(candidate)
    validate_candidate_record(candidate)
    assert candidate == before

def test_outcome_can_resolve_after_oos_window_without_relabelling_candidate():
    candidate = _candidate()
    outcome = _outcome(candidate)
    from forward.journal_evidence_contract_v2 import canonical_record_sha256
    outcome["candidate_record_sha256"] = canonical_record_sha256(candidate)
    outcome["resolved_at"] = (NOW + timedelta(days=31)).isoformat()
    outcome["recorded_at"] = outcome["resolved_at"]
    outcome["outcome_snapshot"]["captured_at"] = outcome["recorded_at"]
    outcome["resolution_evidence"][0]["captured_at"] = outcome["recorded_at"]
    outcome["cost_evidence"]["captured_at"] = outcome["recorded_at"]
    outcome["cost_evidence"]["evidence_snapshot"]["captured_at"] = outcome["recorded_at"]
    validate_outcome_record(outcome, candidate_record=candidate)


def test_contract_json_and_runtime_required_fields_stay_in_sync():
    import json
    from pathlib import Path
    from forward.journal_evidence_contract_v2 import CANDIDATE_REQUIRED, NO_TRADE_REQUIRED, OUTCOME_REQUIRED
    contract = json.loads(
        (Path(__file__).parents[2] / "forward" / "journal_evidence_contract_v2.json").read_text()
    )
    assert set(contract["event_types"]["CANDIDATE"]["required_fields"]) == CANDIDATE_REQUIRED
    assert set(contract["event_types"]["NO_TRADE"]["required_fields"]) == NO_TRADE_REQUIRED
    assert set(contract["event_types"]["OUTCOME"]["required_fields"]) == OUTCOME_REQUIRED

def test_outcome_rejects_candidate_payload_digest_mismatch():
    candidate = _candidate()
    outcome = _outcome(candidate)
    from forward.journal_evidence_contract_v2 import canonical_record_sha256
    outcome["candidate_record_sha256"] = canonical_record_sha256(candidate)
    changed = copy.deepcopy(candidate)
    changed["family"]["variant_id"] = "tampered-variant"
    with pytest.raises(ValueError, match="CANDIDATE_RECORD_DIGEST_MISMATCH"):
        validate_outcome_record(outcome, candidate_record=changed)

def test_shadow_outcome_cannot_be_counted_as_paper_performance():
    candidate = _candidate()
    outcome = _outcome(candidate)
    from forward.journal_evidence_contract_v2 import canonical_record_sha256
    outcome["candidate_record_sha256"] = canonical_record_sha256(candidate)
    outcome["outcome_semantics"] = "SHADOW_OHLC_RESEARCH_PROXY"
    outcome["paper_fill_confirmed"] = False
    outcome["performance_eligible"] = True
    with pytest.raises(ValueError, match="NON_PAPER_EVENT_CANNOT_QUALIFY"):
        validate_outcome_record(outcome, candidate_record=candidate)


def test_confirmed_paper_fill_requires_verified_cost_evidence():
    candidate = _candidate()
    outcome = _outcome(candidate)
    from forward.journal_evidence_contract_v2 import canonical_record_sha256
    outcome["candidate_record_sha256"] = canonical_record_sha256(candidate)
    outcome["cost_evidence"]["status"] = "UNVERIFIED"
    outcome["cost_evidence"]["fee_schedule_sha256"] = None
    outcome["cost_evidence"]["slippage_model_sha256"] = None
    with pytest.raises(ValueError, match="PAPER_FILL_REQUIRES_VERIFIED_COSTS"):
        validate_outcome_record(outcome, candidate_record=candidate)


def test_blocked_outcome_must_be_counterfactual_research_only():
    candidate = _candidate()
    outcome = _outcome(candidate)
    from forward.journal_evidence_contract_v2 import canonical_record_sha256
    outcome["candidate_record_sha256"] = canonical_record_sha256(candidate)
    outcome["outcome_class"] = "BLOCKED"
    with pytest.raises(ValueError, match="BLOCKED_MUST_BE_COUNTERFACTUAL"):
        validate_outcome_record(outcome, candidate_record=candidate)


def test_not_applicable_costs_require_explicit_rationale():
    candidate = _candidate()
    candidate["cost_evidence"]["status"] = "NOT_APPLICABLE"
    candidate["cost_evidence"]["fee_schedule_sha256"] = None
    candidate["cost_evidence"]["slippage_model_sha256"] = None
    with pytest.raises(ValueError, match="not_applicable_reason"):
        validate_candidate_record(candidate)

def test_v2_writer_persists_candidate_and_outcome_to_an_independent_stream(tmp_path):
    import json
    from forward.journal_evidence_writer_v2 import JournalEvidenceWriterV2
    from forward.journal_evidence_contract_v2 import canonical_record_sha256

    candidate = _candidate()
    outcome = _outcome(candidate)
    outcome["candidate_record_sha256"] = canonical_record_sha256(candidate)
    v1_path = tmp_path / "legacy-v1.jsonl"
    v1_path.write_text('{"event_id":"legacy-v1-event","decision":"NO_TRADE"}\\n')
    v2_path = tmp_path / "journal-evidence-v2.jsonl"
    writer = JournalEvidenceWriterV2(v2_path)

    no_trade = _no_trade()
    assert writer.append_candidate(candidate) is True
    assert writer.append_no_trade(no_trade) is True
    assert writer.append_outcome(outcome, candidate_record=candidate) is True
    assert writer.append_candidate(candidate) is False
    assert writer.append_no_trade(no_trade) is False
    assert writer.append_outcome(outcome, candidate_record=candidate) is False

    rows = [json.loads(line) for line in v2_path.read_text().splitlines()]
    assert [row["event_type"] for row in rows] == ["CANDIDATE", "NO_TRADE", "OUTCOME"]
    assert v1_path.read_text() == '{"event_id":"legacy-v1-event","decision":"NO_TRADE"}\\n'


def test_v2_writer_rejects_non_deterministic_second_outcome_id(tmp_path):
    from forward.journal_evidence_writer_v2 import JournalEvidenceWriterV2
    from forward.journal_evidence_contract_v2 import canonical_record_sha256

    candidate = _candidate()
    outcome = _outcome(candidate)
    outcome["candidate_record_sha256"] = canonical_record_sha256(candidate)
    outcome["event_id"] = "different-outcome-id"
    writer = JournalEvidenceWriterV2(tmp_path / "journal-v2.jsonl")
    assert writer.append_candidate(candidate) is True
    with pytest.raises(ValueError, match="DETERMINISTIC_EVENT_ID_REQUIRED"):
        writer.append_outcome(outcome, candidate_record=candidate)

def test_v2_writer_rejects_outcome_before_candidate_is_persisted(tmp_path):
    from forward.journal_evidence_writer_v2 import JournalEvidenceWriterV2
    from forward.journal_evidence_contract_v2 import canonical_record_sha256

    candidate = _candidate()
    outcome = _outcome(candidate)
    outcome["candidate_record_sha256"] = canonical_record_sha256(candidate)
    writer = JournalEvidenceWriterV2(tmp_path / "journal-v2.jsonl")
    with pytest.raises(ValueError, match="CANDIDATE_NOT_APPENDED"):
        writer.append_outcome(outcome, candidate_record=candidate)


def test_v2_writer_rejects_outcome_if_persisted_candidate_differs(tmp_path):
    from forward.journal_evidence_writer_v2 import JournalEvidenceWriterV2
    from forward.journal_evidence_contract_v2 import canonical_record_sha256

    candidate = _candidate()
    writer = JournalEvidenceWriterV2(tmp_path / "journal-v2.jsonl")
    assert writer.append_candidate(candidate) is True
    altered = copy.deepcopy(candidate)
    altered["family"]["variant_id"] = "altered-after-capture"
    outcome = _outcome(altered)
    outcome["candidate_record_sha256"] = canonical_record_sha256(altered)
    with pytest.raises(ValueError, match="PERSISTED_CANDIDATE_NOT_FOUND_OR_MUTATED"):
        writer.append_outcome(outcome, candidate_record=altered)

@pytest.mark.parametrize("field", ["decision_id", "decision_class", "decision_sha256"])
def test_each_mother_decision_field_is_enforced(field):
    candidate = _candidate()
    del candidate["mother_decision"][field]
    with pytest.raises(ValueError, match="MISSING_FIELDS"):
        validate_candidate_record(candidate)


@pytest.mark.parametrize("gate", ["news", "confirmation", "risk"])
@pytest.mark.parametrize("field", ["status", "evidence_snapshot"])
def test_each_gate_field_is_enforced(gate, field):
    candidate = _candidate()
    del candidate["gate_evidence"][gate][field]
    with pytest.raises(ValueError):
        validate_candidate_record(candidate)


@pytest.mark.parametrize("snapshot_path", ["outcome_snapshot", "resolution_evidence"])
@pytest.mark.parametrize("field", ["artifact_id", "sha256", "captured_at", "media_type", "locator"])
def test_each_outcome_snapshot_field_is_enforced(snapshot_path, field):
    candidate = _candidate()
    outcome = _outcome(candidate)
    from forward.journal_evidence_contract_v2 import canonical_record_sha256
    outcome["candidate_record_sha256"] = canonical_record_sha256(candidate)
    if snapshot_path == "outcome_snapshot":
        del outcome[snapshot_path][field]
    else:
        del outcome[snapshot_path][0][field]
    with pytest.raises(ValueError):
        validate_outcome_record(outcome, candidate_record=candidate)


def test_each_cost_evidence_snapshot_field_is_enforced():
    candidate = _candidate()
    del candidate["cost_evidence"]["evidence_snapshot"]["sha256"]
    with pytest.raises(ValueError):
        validate_candidate_record(candidate)
