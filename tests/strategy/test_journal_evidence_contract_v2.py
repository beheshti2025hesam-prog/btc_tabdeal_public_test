import copy
import hashlib
from datetime import datetime, timedelta, timezone

import pytest

from forward.journal_evidence_contract_v2 import (
    CANDIDATE_REQUIRED,
    NO_TRADE_REQUIRED,
    OUTCOME_REQUIRED,
    PREREGISTRATION_REQUIRED,
    validate_candidate_record,
    validate_no_trade_record,
    validate_outcome_record,
    validate_preregistration_record,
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
    from forward.journal_evidence_contract_v2 import canonical_record_sha256
    result = {
        "role": "OOS",
        "preregistration_id": "hes-oos-prereg-2026-12",
        "preregistration_event_id": "preregistration-v2:hes-oos-prereg-2026-12",
        "preregistration_sha256": HASH,
        "assigned_at": (NOW - timedelta(days=1)).isoformat(),
        "window_start": (NOW - timedelta(days=1)).isoformat(),
        "window_end": (NOW + timedelta(days=30)).isoformat(),
        "purge_gap_seconds": 900,
        "evaluation_mode": "LIVE_PROSPECTIVE",
        "evaluation_started_at": (NOW - timedelta(days=1)).isoformat(),
        "oos_window_start": (NOW - timedelta(days=1)).isoformat(),
    }
    result["assignment_sha256"] = canonical_record_sha256(result)
    return result

def _rehash_assignment(assignment):
    from forward.journal_evidence_contract_v2 import canonical_record_sha256
    assignment.pop("assignment_sha256", None)
    assignment["assignment_sha256"] = canonical_record_sha256(assignment)
    return assignment


def _preregistration_payload(now=NOW):
    return {
        "data_source": {
            "venue": "gateio",
            "product": "spot",
            "symbol": "BTC_USDT",
            "source": "gateio_public_spot",
            "timeframes": ["15m", "1h", "4h", "1m"],
            "source_manifest_sha256": HASH,
        },
        "execution_instrument": {
            "venue": "tabdeal",
            "product": "FAPI",
            "symbol": "BTC_USDT",
            "cost_status": "UNVERIFIED",
            "fee_schedule_sha256": None,
            "slippage_model_sha256": None,
            "fee_assumption_bps_per_side": 10,
            "slippage_assumption_bps_per_side": 5,
            "funding_treatment": "UNVERIFIED_RESEARCH_ONLY",
        },
        "families": [{
            "family_id": "trend_breakout",
            "family_version": "2.0.0",
            "variant_ids": ["trend-breakout-cost-aware"],
        }],
        "train_window": {
            "start": (now - timedelta(days=30)).isoformat(),
            "end": (now - timedelta(days=3)).isoformat(),
        },
        "oos_window": {
            "start": (now + timedelta(days=1)).isoformat(),
            "end": (now + timedelta(days=31)).isoformat(),
        },
        "purge_gap_seconds": 86400,
        "outcome_horizon_seconds": 86400,
        "entry_exit_semantics": "closed-15m-signal; first-1m-open-entry; stop-first-on-same-candle",
        "metrics": ["candidate_yield", "net_r_expectancy", "win_rate", "max_drawdown", "tail_loss"],
    }


def _preregistration_record(now=NOW):
    from forward.journal_evidence_contract_v2 import canonical_record_sha256
    payload = _preregistration_payload(now)
    return {
        "schema": "hes_journal_evidence_contract_v2",
        "contract_version": "2.0.0",
        "event_id": "preregistration-v2:hes-oos-prereg-2026-12",
        "event_type": "PREREGISTRATION",
        "recorded_at": now.isoformat(),
        "preregistration_id": "hes-oos-prereg-2026-12",
        "preregistration": payload,
        "preregistration_sha256": canonical_record_sha256(payload),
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
        "candidate_evidence": {
            "event_id": "family-paper-fixture-001",
            "variant_id": "trend-breakout-cost-aware",
            "direction": "SHORT",
            "reference_price": 100.0,
            "stop_loss": 110.0,
            "take_profit": 70.0,
            "rr": 3.0,
            "entry_semantics": "CLOSED_15M_REFERENCE_NOT_EXECUTION_FILL",
            "confirmation": {"state": "CONFIRMED_SHORT", "reason_codes": []},
            "risk": {"state": "RISK_APPROVED", "reason_codes": []},
            "regime_consensus": {"status": "ALIGNED", "direction": "SHORT"},
            "strategy_family_route": {
                "family_id": "trend_breakout",
                "family_version": "2.0.0",
                "paper_candidate_generation_authorized": True,
                "candidate_generation_authorized": False,
                "execution_enabled": False,
                "orders_placed": False,
            },
            "paper_candidate_generation_authorized": True,
            "decision_authority": False,
            "risk_gate_bypass": False,
            "execution_enabled": False,
            "orders_placed": False,
        },
        "mother_decision": {
            "decision_id": "mother-decision-001",
            "decision_class": "APPROVED",
            "decision_sha256": HASH,
            "evidence_snapshot": _snapshot("mother-decision-source"),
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
    record.pop("candidate_evidence")
    record["family_evaluations"] = {
        "strategy_proposal": {"decision": "NO_TRADE", "reason_codes": ["NO_CANDIDATE"]},
        "paper_lane": {"status": "NO_CANDIDATE", "research_families": {}},
        "stage_attribution": [],
        "consensus": {},
        "evidence_snapshot": _snapshot("no-trade-family-evaluations"),
    }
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


@pytest.mark.parametrize("field", sorted(PREREGISTRATION_REQUIRED))
def test_each_preregistration_event_field_is_enforced(field):
    record = _preregistration_record()
    del record[field]
    with pytest.raises(ValueError, match="MISSING_FIELDS"):
        validate_preregistration_record(record)


@pytest.mark.parametrize("field", [
    "data_source", "execution_instrument", "families", "train_window",
    "oos_window", "purge_gap_seconds", "outcome_horizon_seconds",
    "entry_exit_semantics", "metrics",
])
def test_each_preregistration_payload_field_is_enforced(field):
    record = _preregistration_record()
    del record["preregistration"][field]
    from forward.journal_evidence_contract_v2 import canonical_record_sha256
    record["preregistration_sha256"] = canonical_record_sha256(record["preregistration"])
    with pytest.raises(ValueError, match="MISSING_FIELDS"):
        validate_preregistration_record(record)


@pytest.mark.parametrize("field", [
    "venue", "product", "symbol", "source", "timeframes", "source_manifest_sha256",
])
def test_each_preregistration_data_source_field_is_enforced(field):
    record = _preregistration_record()
    del record["preregistration"]["data_source"][field]
    from forward.journal_evidence_contract_v2 import canonical_record_sha256
    record["preregistration_sha256"] = canonical_record_sha256(record["preregistration"])
    with pytest.raises(ValueError):
        validate_preregistration_record(record)


@pytest.mark.parametrize("field", [
    "venue", "product", "symbol", "cost_status", "fee_schedule_sha256",
    "slippage_model_sha256", "fee_assumption_bps_per_side",
    "slippage_assumption_bps_per_side", "funding_treatment",
])
def test_each_preregistration_execution_cost_field_is_enforced(field):
    record = _preregistration_record()
    del record["preregistration"]["execution_instrument"][field]
    from forward.journal_evidence_contract_v2 import canonical_record_sha256
    record["preregistration_sha256"] = canonical_record_sha256(record["preregistration"])
    with pytest.raises(ValueError):
        validate_preregistration_record(record)


def test_verified_preregistration_costs_require_both_evidence_hashes():
    record = _preregistration_record()
    execution = record["preregistration"]["execution_instrument"]
    execution["cost_status"] = "VERIFIED"
    execution["fee_schedule_sha256"] = HASH
    execution["slippage_model_sha256"] = None
    from forward.journal_evidence_contract_v2 import canonical_record_sha256
    record["preregistration_sha256"] = canonical_record_sha256(record["preregistration"])
    with pytest.raises(ValueError, match="INVALID_SHA256"):
        validate_preregistration_record(record)


def test_unverified_preregistration_allows_explicitly_unknown_cost_assumptions():
    record = _preregistration_record()
    execution = record["preregistration"]["execution_instrument"]
    execution["fee_assumption_bps_per_side"] = None
    execution["slippage_assumption_bps_per_side"] = None
    from forward.journal_evidence_contract_v2 import canonical_record_sha256
    record["preregistration_sha256"] = canonical_record_sha256(record["preregistration"])
    validate_preregistration_record(record)


def test_assignment_payload_digest_is_verified():
    record = _candidate()
    record["dataset_assignment"]["window_end"] = (NOW + timedelta(days=31)).isoformat()
    with pytest.raises(ValueError, match="ASSIGNMENT_DIGEST_MISMATCH"):
        validate_candidate_record(record)


def test_unverified_preregistration_costs_cannot_claim_evidence_hashes():
    record = _preregistration_record()
    record["preregistration"]["execution_instrument"]["fee_schedule_sha256"] = HASH
    from forward.journal_evidence_contract_v2 import canonical_record_sha256
    record["preregistration_sha256"] = canonical_record_sha256(record["preregistration"])
    with pytest.raises(ValueError, match="UNVERIFIED_COST_HASH_MUST_NOT_BE_CLAIMED"):
        validate_preregistration_record(record)


def test_preregistration_payload_digest_is_verified():
    record = _preregistration_record()
    record["preregistration"]["families"][0]["variant_ids"] = ["tampered"]
    with pytest.raises(ValueError, match="PAYLOAD_DIGEST_MISMATCH"):
        validate_preregistration_record(record)


def test_preregistration_train_oos_purge_gap_is_enforced():
    record = _preregistration_record()
    record["preregistration"]["train_window"]["end"] = (NOW + timedelta(days=1)).isoformat()
    from forward.journal_evidence_contract_v2 import canonical_record_sha256
    record["preregistration_sha256"] = canonical_record_sha256(record["preregistration"])
    with pytest.raises(ValueError, match="TRAIN_OOS_PURGE_GAP_INVALID"):
        validate_preregistration_record(record)


def test_preregistration_recorded_after_oos_start_is_rejected():
    record = _preregistration_record()
    record["preregistration"]["oos_window"]["start"] = (NOW - timedelta(seconds=1)).isoformat()
    from forward.journal_evidence_contract_v2 import canonical_record_sha256
    record["preregistration_sha256"] = canonical_record_sha256(record["preregistration"])
    with pytest.raises(ValueError, match="RECORDED_AFTER_OOS_START"):
        validate_preregistration_record(record)


def test_preregistration_event_id_is_deterministic():
    record = _preregistration_record()
    record["event_id"] = "preregistration-v2:another-id"
    with pytest.raises(ValueError, match="DETERMINISTIC_EVENT_ID_REQUIRED"):
        validate_preregistration_record(record)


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
    "role", "preregistration_id", "preregistration_event_id",
    "preregistration_sha256", "assigned_at", "window_start", "window_end",
    "purge_gap_seconds", "assignment_sha256",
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


def test_candidate_evidence_cannot_bypass_authority_or_risk_gate():
    candidate = _candidate()
    candidate["candidate_evidence"]["risk_gate_bypass"] = True
    with pytest.raises(ValueError, match="risk_gate_bypass:MUST_BE_FALSE"):
        validate_candidate_record(candidate)


def test_candidate_evidence_route_must_match_parent_family():
    candidate = _candidate()
    candidate["candidate_evidence"]["strategy_family_route"]["family_id"] = "range_mean_reversion"
    with pytest.raises(ValueError, match="ROUTE_FAMILY_IDENTITY_MISMATCH"):
        validate_candidate_record(candidate)


def test_candidate_evidence_risk_geometry_must_be_directionally_valid():
    candidate = _candidate()
    candidate["candidate_evidence"]["take_profit"] = 120.0
    with pytest.raises(ValueError, match="RISK_GEOMETRY_INVALID"):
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
    _rehash_assignment(candidate["dataset_assignment"])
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
    _rehash_assignment(assignment)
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
    _rehash_assignment(assignment)
    candidate["observed_at"] = (NOW - timedelta(days=10)).isoformat()
    with pytest.raises(ValueError, match="HISTORICAL_TRAIN_REPLAY_LEAKAGE_OR_PURGE_GAP"):
        validate_candidate_record(candidate)


def test_oos_assignment_must_be_frozen_before_oos_window():
    candidate = _candidate()
    candidate["dataset_assignment"]["assigned_at"] = (NOW - timedelta(hours=12)).isoformat()
    candidate["dataset_assignment"]["evaluation_started_at"] = (NOW - timedelta(hours=1)).isoformat()
    _rehash_assignment(candidate["dataset_assignment"])
    with pytest.raises(ValueError, match="ASSIGNMENT_NOT_PREREGISTERED_BEFORE_OOS"):
        validate_candidate_record(candidate)


def test_historical_replay_cannot_be_used_for_oos():
    candidate = _candidate()
    candidate["dataset_assignment"]["evaluation_mode"] = "HISTORICAL_REPLAY"
    _rehash_assignment(candidate["dataset_assignment"])
    with pytest.raises(ValueError, match="OOS_MUST_BE_LOCKED_BEFORE_PROSPECTIVE_WINDOW"):
        validate_candidate_record(candidate)


def test_outcome_cannot_change_candidate_train_oos_assignment():
    candidate = _candidate()
    outcome = _outcome(candidate)
    outcome["dataset_assignment"]["role"] = "TRAIN"
    _rehash_assignment(outcome["dataset_assignment"])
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
    from forward.journal_evidence_contract_v2 import CANDIDATE_REQUIRED, NO_TRADE_REQUIRED, OUTCOME_REQUIRED, PREREGISTRATION_REQUIRED
    contract = json.loads(
        (Path(__file__).parents[2] / "forward" / "journal_evidence_contract_v2.json").read_text()
    )
    assert set(contract["event_types"]["CANDIDATE"]["required_fields"]) == CANDIDATE_REQUIRED
    assert set(contract["event_types"]["NO_TRADE"]["required_fields"]) == NO_TRADE_REQUIRED
    assert set(contract["event_types"]["OUTCOME"]["required_fields"]) == OUTCOME_REQUIRED
    assert set(contract["event_types"]["PREREGISTRATION"]["required_fields"]) == PREREGISTRATION_REQUIRED

def test_outcome_rejects_candidate_payload_digest_mismatch():
    candidate = _candidate()
    outcome = _outcome(candidate)
    from forward.journal_evidence_contract_v2 import canonical_record_sha256
    outcome["candidate_record_sha256"] = canonical_record_sha256(candidate)
    changed = copy.deepcopy(candidate)
    changed["family"]["variant_id"] = "tampered-variant"
    changed["candidate_evidence"]["variant_id"] = "tampered-variant"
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

def _writer_preregistration(writer):
    from datetime import datetime, timezone
    return writer.append_preregistration(
        "writer-prereg-001",
        _preregistration_payload(datetime.now(timezone.utc)),
    )


def _writer_candidate(prereg):
    candidate = _candidate()
    recorded = datetime.fromisoformat(prereg["recorded_at"])
    payload = prereg["preregistration"]
    capture = (recorded + timedelta(seconds=1)).isoformat()
    candidate["recorded_at"] = (recorded + timedelta(seconds=2)).isoformat()
    candidate["observed_at"] = (
        datetime.fromisoformat(payload["train_window"]["start"]) + timedelta(days=10)
    ).isoformat()
    candidate["market_snapshot"]["captured_at"] = capture
    for gate in candidate["gate_evidence"].values():
        gate["evidence_snapshot"]["captured_at"] = capture
    for raw in candidate["raw_inputs"]:
        raw["captured_at"] = capture
    candidate["cost_evidence"].update({
        "status": "UNVERIFIED",
        "venue": "tabdeal",
        "instrument": "BTC_USDT_FAPI",
        "method": "account_fee_tier_and_historical_slippage_unverified",
        "fee_schedule_sha256": None,
        "slippage_model_sha256": None,
        "captured_at": capture,
    })
    candidate["cost_evidence"]["evidence_snapshot"]["captured_at"] = capture
    candidate["dataset_assignment"].update({
        "role": "TRAIN",
        "preregistration_id": prereg["preregistration_id"],
        "preregistration_event_id": prereg["event_id"],
        "preregistration_sha256": prereg["preregistration_sha256"],
        "assigned_at": prereg["recorded_at"],
        "window_start": payload["train_window"]["start"],
        "window_end": payload["train_window"]["end"],
        "purge_gap_seconds": payload["purge_gap_seconds"],
        "evaluation_mode": "HISTORICAL_REPLAY",
        "evaluation_started_at": capture,
        "oos_window_start": payload["oos_window"]["start"],
    })
    from forward.journal_evidence_contract_v2 import canonical_record_sha256
    candidate["dataset_assignment"].pop("assignment_sha256", None)
    candidate["dataset_assignment"]["assignment_sha256"] = canonical_record_sha256(candidate["dataset_assignment"])
    return candidate


def _writer_no_trade(prereg):
    record = _writer_candidate(prereg)
    record.pop("family")
    record.pop("candidate_evidence")
    record["family_evaluations"] = {
        "strategy_proposal": {"decision": "NO_TRADE", "reason_codes": ["NO_CANDIDATE"]},
        "paper_lane": {"status": "NO_CANDIDATE", "research_families": {}},
        "stage_attribution": [],
        "consensus": {},
        "evidence_snapshot": _snapshot("writer-no-trade-family-evaluations"),
    }
    record["event_id"] = "no-trade-v2-writer-001"
    record["event_type"] = "NO_TRADE"
    record["mother_decision"]["decision_id"] = "mother-no-trade-writer-001"
    record["mother_decision"]["decision_class"] = "NO_TRADE"
    return record


def _writer_outcome(candidate):
    from forward.journal_evidence_contract_v2 import canonical_record_sha256
    outcome = _outcome(candidate)
    resolved = (
        datetime.fromisoformat(candidate["recorded_at"]) + timedelta(seconds=1)
    ).isoformat()
    outcome["recorded_at"] = resolved
    outcome["resolved_at"] = resolved
    outcome["candidate_observed_at"] = candidate["observed_at"]
    outcome["candidate_record_sha256"] = canonical_record_sha256(candidate)
    outcome["candidate_assignment_sha256"] = candidate["dataset_assignment"]["assignment_sha256"]
    outcome["dataset_assignment"] = copy.deepcopy(candidate["dataset_assignment"])
    outcome["outcome_semantics"] = "SHADOW_OHLC_RESEARCH_PROXY"
    outcome["paper_fill_confirmed"] = False
    outcome["performance_eligible"] = False
    outcome["training_label_eligible"] = False
    outcome["cost_evidence"].update({
        "status": "UNVERIFIED",
        "venue": "tabdeal",
        "instrument": "BTC_USDT_FAPI",
        "method": "account_fee_tier_and_historical_slippage_unverified",
        "fee_schedule_sha256": None,
        "slippage_model_sha256": None,
    })
    outcome["outcome_snapshot"]["captured_at"] = resolved
    outcome["resolution_evidence"][0]["captured_at"] = resolved
    outcome["cost_evidence"]["captured_at"] = resolved
    outcome["cost_evidence"]["evidence_snapshot"]["captured_at"] = resolved
    return outcome


def test_v2_writer_persists_preregistration_candidate_no_trade_and_outcome(tmp_path):
    import json
    from forward.journal_evidence_writer_v2 import JournalEvidenceWriterV2

    v1_path = tmp_path / "legacy-v1.jsonl"
    v1_path.write_text('{"event_id":"legacy-v1-event","decision":"NO_TRADE"}\\n')
    v2_path = tmp_path / "journal-evidence-v2.jsonl"
    writer = JournalEvidenceWriterV2(v2_path)

    prereg = _writer_preregistration(writer)
    candidate = _writer_candidate(prereg)
    no_trade = _writer_no_trade(prereg)
    outcome = _writer_outcome(candidate)
    assert writer.append_candidate(candidate) is True
    assert writer.append_no_trade(no_trade) is True
    assert writer.append_outcome(outcome, candidate_record=candidate) is True
    assert writer.append_candidate(candidate) is False
    assert writer.append_no_trade(no_trade) is False
    assert writer.append_outcome(outcome, candidate_record=candidate) is False

    rows = [json.loads(line) for line in v2_path.read_text().splitlines()]
    assert [row["event_type"] for row in rows] == ["PREREGISTRATION", "CANDIDATE", "NO_TRADE", "OUTCOME"]
    assert v1_path.read_text() == '{"event_id":"legacy-v1-event","decision":"NO_TRADE"}\\n'


def test_v2_writer_rejects_family_variant_outside_persisted_roster(tmp_path):
    from forward.journal_evidence_writer_v2 import JournalEvidenceWriterV2
    writer = JournalEvidenceWriterV2(tmp_path / "journal-v2.jsonl")
    prereg = _writer_preregistration(writer)
    candidate = _writer_candidate(prereg)
    candidate["family"]["variant_id"] = "unregistered-variant"
    candidate["candidate_evidence"]["variant_id"] = "unregistered-variant"
    with pytest.raises(ValueError, match="FAMILY_VARIANT_NOT_IN_PREREGISTERED_ROSTER"):
        writer.append_candidate(candidate)


def test_v2_writer_rejects_candidate_without_persisted_preregistration(tmp_path):
    from forward.journal_evidence_writer_v2 import JournalEvidenceWriterV2
    writer = JournalEvidenceWriterV2(tmp_path / "journal-v2.jsonl")
    with pytest.raises(ValueError, match="PREREGISTRATION_NOT_APPENDED"):
        writer.append_candidate(_candidate())


def test_v2_writer_preregistration_is_idempotent_for_same_payload(tmp_path):
    from forward.journal_evidence_writer_v2 import JournalEvidenceWriterV2
    writer = JournalEvidenceWriterV2(tmp_path / "journal-v2.jsonl")
    payload = _preregistration_payload(datetime.now(timezone.utc))
    first = writer.append_preregistration("writer-prereg-idempotent", payload)
    second = writer.append_preregistration("writer-prereg-idempotent", payload)
    assert first["event_id"] == second["event_id"]
    assert first["recorded_at"] == second["recorded_at"]
    assert len(writer._read_events()) == 1


def test_v2_writer_rejects_candidate_with_oos_window_mismatch(tmp_path):
    from forward.journal_evidence_writer_v2 import JournalEvidenceWriterV2
    writer = JournalEvidenceWriterV2(tmp_path / "journal-v2.jsonl")
    prereg = _writer_preregistration(writer)
    candidate = _writer_candidate(prereg)
    candidate["dataset_assignment"]["oos_window_start"] = (
        datetime.fromisoformat(prereg["preregistration"]["oos_window"]["start"])
        + timedelta(seconds=1)
    ).isoformat()
    _rehash_assignment(candidate["dataset_assignment"])
    with pytest.raises(ValueError, match="OOS_WINDOW_DIFFERS_FROM_PREREGISTRATION"):
        writer.append_candidate(candidate)


def test_v2_writer_rejects_preregistration_id_reuse_with_changed_payload(tmp_path):
    from forward.journal_evidence_writer_v2 import JournalEvidenceWriterV2
    writer = JournalEvidenceWriterV2(tmp_path / "journal-v2.jsonl")
    _writer_preregistration(writer)
    changed = _preregistration_payload(datetime.now(timezone.utc))
    changed["metrics"] = ["different-metric"]
    with pytest.raises(ValueError, match="PREREGISTRATION:ID_CONFLICT"):
        writer.append_preregistration("writer-prereg-001", changed)


def test_v2_writer_rejects_candidate_source_manifest_mismatch(tmp_path):
    from forward.journal_evidence_writer_v2 import JournalEvidenceWriterV2
    writer = JournalEvidenceWriterV2(tmp_path / "journal-v2.jsonl")
    prereg = _writer_preregistration(writer)
    candidate = _writer_candidate(prereg)
    candidate["source_manifest_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="SOURCE_MANIFEST_DIFFERS_FROM_PREREGISTRATION"):
        writer.append_candidate(candidate)


def test_v2_writer_rejects_candidate_cost_status_mismatch(tmp_path):
    from forward.journal_evidence_writer_v2 import JournalEvidenceWriterV2
    writer = JournalEvidenceWriterV2(tmp_path / "journal-v2.jsonl")
    prereg = _writer_preregistration(writer)
    candidate = _writer_candidate(prereg)
    candidate["cost_evidence"]["status"] = "VERIFIED"
    candidate["cost_evidence"]["fee_schedule_sha256"] = HASH
    candidate["cost_evidence"]["slippage_model_sha256"] = HASH
    with pytest.raises(ValueError, match="COST_EVIDENCE_DIFFERS_FROM_PREREGISTRATION"):
        writer.append_candidate(candidate)


def test_v2_writer_rejects_outcome_cost_status_changed_after_preregistration(tmp_path):
    from forward.journal_evidence_writer_v2 import JournalEvidenceWriterV2
    writer = JournalEvidenceWriterV2(tmp_path / "journal-v2.jsonl")
    prereg = _writer_preregistration(writer)
    candidate = _writer_candidate(prereg)
    assert writer.append_candidate(candidate) is True
    outcome = _writer_outcome(candidate)
    outcome["cost_evidence"]["status"] = "VERIFIED"
    outcome["cost_evidence"]["fee_schedule_sha256"] = HASH
    outcome["cost_evidence"]["slippage_model_sha256"] = HASH
    with pytest.raises(ValueError, match="COST_EVIDENCE_DIFFERS_FROM_PREREGISTRATION"):
        writer.append_outcome(outcome, candidate_record=candidate)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_canonical_preregistration_digest_rejects_non_finite_cost_assumptions(value):
    record = _preregistration_record()
    record["preregistration"]["execution_instrument"]["fee_assumption_bps_per_side"] = value
    from forward.journal_evidence_contract_v2 import canonical_record_sha256
    with pytest.raises(ValueError):
        canonical_record_sha256(record["preregistration"])


def test_v2_writer_rejects_assignment_backdated_before_persisted_preregistration(tmp_path):
    from forward.journal_evidence_writer_v2 import JournalEvidenceWriterV2
    writer = JournalEvidenceWriterV2(tmp_path / "journal-v2.jsonl")
    prereg = _writer_preregistration(writer)
    candidate = _writer_candidate(prereg)
    candidate["dataset_assignment"]["assigned_at"] = (
        datetime.fromisoformat(prereg["recorded_at"]) - timedelta(seconds=1)
    ).isoformat()
    _rehash_assignment(candidate["dataset_assignment"])
    with pytest.raises(ValueError, match="PRECEDES_PERSISTED_PREREGISTRATION"):
        writer.append_candidate(candidate)


def test_v2_writer_rejects_preregistration_digest_mismatch(tmp_path):
    from forward.journal_evidence_writer_v2 import JournalEvidenceWriterV2
    writer = JournalEvidenceWriterV2(tmp_path / "journal-v2.jsonl")
    prereg = _writer_preregistration(writer)
    candidate = _writer_candidate(prereg)
    candidate["dataset_assignment"]["preregistration_sha256"] = "0" * 64
    _rehash_assignment(candidate["dataset_assignment"])
    with pytest.raises(ValueError, match="PREREGISTRATION_ID_OR_DIGEST_MISMATCH"):
        writer.append_candidate(candidate)


def test_v2_writer_rejects_non_deterministic_second_outcome_id(tmp_path):
    from forward.journal_evidence_writer_v2 import JournalEvidenceWriterV2
    candidate_writer = JournalEvidenceWriterV2(tmp_path / "journal-v2.jsonl")
    prereg = _writer_preregistration(candidate_writer)
    candidate = _writer_candidate(prereg)
    outcome = _writer_outcome(candidate)
    outcome["event_id"] = "different-outcome-id"
    assert candidate_writer.append_candidate(candidate) is True
    with pytest.raises(ValueError, match="DETERMINISTIC_EVENT_ID_REQUIRED"):
        candidate_writer.append_outcome(outcome, candidate_record=candidate)


def test_v2_writer_rejects_outcome_before_candidate_is_persisted(tmp_path):
    from forward.journal_evidence_writer_v2 import JournalEvidenceWriterV2
    writer = JournalEvidenceWriterV2(tmp_path / "journal-v2.jsonl")
    prereg = _writer_preregistration(writer)
    candidate = _writer_candidate(prereg)
    outcome = _writer_outcome(candidate)
    with pytest.raises(ValueError, match="CANDIDATE_NOT_APPENDED"):
        writer.append_outcome(outcome, candidate_record=candidate)


def test_v2_writer_rejects_outcome_if_persisted_candidate_differs(tmp_path):
    from forward.journal_evidence_writer_v2 import JournalEvidenceWriterV2
    writer = JournalEvidenceWriterV2(tmp_path / "journal-v2.jsonl")
    prereg = _writer_preregistration(writer)
    candidate = _writer_candidate(prereg)
    assert writer.append_candidate(candidate) is True
    altered = copy.deepcopy(candidate)
    altered["candidate_evidence"]["event_id"] = "altered-after-capture"
    outcome = _writer_outcome(altered)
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
