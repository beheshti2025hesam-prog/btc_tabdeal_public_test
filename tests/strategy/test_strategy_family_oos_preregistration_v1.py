from datetime import datetime, timedelta, timezone
import hashlib
import json

import pytest

from forward.strategy_family_oos_preregistration_v1 import (
    append_family_oos_preregistration,
    append_matched_baseline_event,
    assign_family_oos_candidate,
    build_family_oos_preregistration,
    build_matched_baseline_event,
    validate_matched_baseline_event,
    verify_family_oos_assignment,
)


def _protocol(tmp_path):
    now = datetime.now(timezone.utc)
    train_start = now + timedelta(days=1)
    train_end = now + timedelta(days=10)
    oos_start = now + timedelta(days=12)
    oos_end = now + timedelta(days=30)
    event = build_family_oos_preregistration(
        preregistration_id="HES-OOS-TREND-20261215-001",
        family_id="trend_breakout",
        family_version="family-v1",
        train_start_at=train_start.isoformat(),
        train_end_at=train_end.isoformat(),
        oos_start_at=oos_start.isoformat(),
        oos_end_at=oos_end.isoformat(),
        purge_seconds=86400,
        source_manifest_sha256="a" * 64,
        baseline_source_sha256="b" * 64,
        hypothesis_id="HES-HYPOTHESIS-001",
        multiple_testing_family="trend-breakout-v1",
    )
    return event, train_end, oos_start


def _rows(protocol, candidate_time, *, role, baseline_ok=True):
    candidate_id = "candidate-001"
    observed = datetime.fromtimestamp(candidate_time, tz=timezone.utc).isoformat()
    candidate = {
        "event_id": candidate_id,
        "candidate_event_id": candidate_id,
        "candidate_time": candidate_time,
        "observed_at": observed,
        "strategy_family_id": protocol["family_id"],
        "strategy_family_version": protocol["family_version"],
        "source_manifest_sha256": protocol["source_manifest_sha256"],
        "preregistration_id": protocol["preregistration_id"],
        "preregistration_sha256": protocol["preregistration_sha256"],
        "hypothesis_id": protocol["hypothesis_id"],
        "multiple_testing_family": protocol["multiple_testing_family"],
        "sample_role": "OOS",
        "preregistered": True,
        "hypothesis_status": "PREREGISTERED",
        "independent_oos": True,
        "chronological_purged": True,
        "oos_assignment_status": "ASSIGNED",
        "baseline_match_id": candidate_id,
        "baseline_observed_at": observed,
        "baseline_source_sha256": protocol["baseline_source_sha256"],
        "baseline_net_R": 0.1,
        "baseline_evidence_sha256": "f" * 64,
        "run_id": "run-001",
    }
    outcome = {
        "event_id": "outcome-001",
        "candidate_event_id": candidate_id,
        "family_id": protocol["family_id"],
        "family_version": protocol["family_version"],
        "preregistration_id": protocol["preregistration_id"],
        "preregistration_sha256": protocol["preregistration_sha256"],
        "source_manifest_sha256": protocol["source_manifest_sha256"],
        "hypothesis_id": protocol["hypothesis_id"],
        "multiple_testing_family": protocol["multiple_testing_family"],
        "sample_role": role,
        "independent_oos": role == "OOS",
        "baseline_match_id": candidate_id if baseline_ok else "different-candidate",
        "baseline_observed_at": observed,
        "baseline_source_sha256": protocol["baseline_source_sha256"],
        "baseline_net_R": 0.1,
        "baseline_evidence_sha256": "f" * 64,
    }
    return outcome, candidate


def test_protocol_is_timestamped_now_and_requires_future_oos(tmp_path):
    protocol, _, oos_start = _protocol(tmp_path)
    assert protocol["preregistered_at"] < oos_start.isoformat()
    assert protocol["execution_enabled"] is False
    assert protocol["orders_placed"] is False
    with pytest.raises(ValueError, match="OOS_PREREGISTRATION_MUST_PRECEDE_TRAIN_AND_OOS"):
        build_family_oos_preregistration(
            preregistration_id="retroactive",
            family_id="trend_breakout",
            family_version="family-v1",
            train_start_at=(datetime.now(timezone.utc)-timedelta(days=30)).isoformat(),
            train_end_at=(datetime.now(timezone.utc)-timedelta(days=3)).isoformat(),
            oos_start_at=(datetime.now(timezone.utc)-timedelta(days=2)).isoformat(),
            oos_end_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(),
            purge_seconds=0,
            source_manifest_sha256="a"*64,
            baseline_source_sha256="b"*64,
            hypothesis_id="HES-HYPOTHESIS-002",
            multiple_testing_family="trend-breakout-v1",
        )


def test_protocol_rejects_insufficient_purge_gap():
    now = datetime.now(timezone.utc)
    with pytest.raises(ValueError, match="OOS_PURGE_GAP_TOO_SHORT"):
        build_family_oos_preregistration(
            preregistration_id="short-purge",
            family_id="trend_breakout",
            family_version="family-v1",
            train_start_at=(now+timedelta(days=1)).isoformat(),
            train_end_at=(now+timedelta(days=2)).isoformat(),
            oos_start_at=(now+timedelta(days=3)).isoformat(),
            oos_end_at=(now+timedelta(days=10)).isoformat(),
            purge_seconds=86400*5,
            source_manifest_sha256="a"*64,
            baseline_source_sha256="b"*64,
            hypothesis_id="HES-HYPOTHESIS-003",
            multiple_testing_family="trend-breakout-v1",
        )




def test_matched_baseline_ledger_is_immutable_and_time_bound(tmp_path):
    candidate_time = (datetime.now(timezone.utc) - timedelta(seconds=5)).timestamp()
    event = build_matched_baseline_event(
        candidate_event_id="candidate-baseline-001",
        family_id="trend_breakout",
        family_version="family-v1",
        candidate_time=candidate_time,
        baseline_net_R=0.2,
        baseline_source_sha256="b" * 64,
        baseline_observed_at=datetime.now(timezone.utc).isoformat(),
    )
    assert validate_matched_baseline_event(event) is True
    assert datetime.fromisoformat(event["baseline_observed_at"]) >= datetime.fromtimestamp(candidate_time, tz=timezone.utc)
    with pytest.raises(ValueError, match="OOS_BASELINE_OUTCOME_NOT_MATURED"):
        build_matched_baseline_event(
            candidate_event_id="candidate-baseline-early",
            family_id="trend_breakout",
            family_version="family-v1",
            candidate_time=candidate_time,
            baseline_net_R=0.2,
            baseline_source_sha256="b" * 64,
            baseline_observed_at=datetime.fromtimestamp(candidate_time - 1, tz=timezone.utc).isoformat(),
        )
    malformed = dict(event)
    malformed["baseline_net_R"] = "0.2"
    payload = {key: value for key, value in malformed.items() if key != "baseline_evidence_sha256"}
    malformed["baseline_evidence_sha256"] = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("utf-8")
    ).hexdigest()
    assert validate_matched_baseline_event(malformed) is False
    ledger = tmp_path / "strategy_family_matched_baseline_v1.jsonl"
    append_matched_baseline_event(ledger, event)
    append_matched_baseline_event(ledger, event)
    assert len(ledger.read_text().splitlines()) == 1
    tampered = dict(event)
    tampered["baseline_net_R"] = 0.3
    with pytest.raises(ValueError, match="OOS_MATCHED_BASELINE_EVENT_INVALID"):
        append_matched_baseline_event(ledger, tampered)

def test_candidate_role_is_frozen_before_delayed_baseline_matures(tmp_path, monkeypatch):
    import forward.strategy_family_oos_preregistration_v1 as oos_contract

    protocol, _, oos_start = _protocol(tmp_path)
    candidate_time = (oos_start + timedelta(seconds=5)).timestamp()
    observed = datetime.fromtimestamp(candidate_time, tz=timezone.utc).isoformat()
    candidate = {
        "event_id": "candidate-001", "candidate_event_id": "candidate-001",
        "candidate_time": candidate_time, "observed_at": observed,
        "strategy_family_id": protocol["family_id"],
        "strategy_family_version": protocol["family_version"],
        "source_manifest_sha256": protocol["source_manifest_sha256"],
    }
    registrations = {protocol["preregistration_id"]: protocol}
    assigned = assign_family_oos_candidate(candidate, registrations)
    assert assigned["oos_assignment_status"] == "ASSIGNED"
    assert assigned["sample_role"] == "OOS"
    assert assigned["baseline_evidence_status"] == "PENDING"
    assert assigned["preregistration_sha256"] == protocol["preregistration_sha256"]

    outcome = {
        "candidate_event_id": "candidate-001",
        "family_id": protocol["family_id"],
        "family_version": protocol["family_version"],
        "preregistration_id": protocol["preregistration_id"],
        "preregistration_sha256": protocol["preregistration_sha256"],
        "source_manifest_sha256": protocol["source_manifest_sha256"],
        "hypothesis_id": protocol["hypothesis_id"],
        "multiple_testing_family": protocol["multiple_testing_family"],
        "sample_role": "OOS",
        "independent_oos": True,
    }
    before_baseline = verify_family_oos_assignment(outcome, assigned, registrations, {})
    assert before_baseline["valid"] is False
    assert before_baseline["reason"] == "OOS_MATCHED_BASELINE_EVENT_NOT_READY"

    real_datetime = oos_contract.datetime
    class MaturedDateTime(real_datetime):
        @classmethod
        def now(cls, tz=None):
            return real_datetime.fromtimestamp(candidate_time + 120, tz=timezone.utc)
    monkeypatch.setattr(oos_contract, "datetime", MaturedDateTime)
    baseline = build_matched_baseline_event(
        candidate_event_id="candidate-001",
        family_id=protocol["family_id"],
        family_version=protocol["family_version"],
        candidate_time=candidate_time,
        baseline_net_R=0.15,
        baseline_source_sha256=protocol["baseline_source_sha256"],
        baseline_observed_at=datetime.fromtimestamp(candidate_time + 60, tz=timezone.utc).isoformat(),
    )
    assert validate_matched_baseline_event(baseline) is True
    outcome.update({
        "baseline_match_id": baseline["baseline_match_id"],
        "baseline_observed_at": baseline["baseline_observed_at"],
        "baseline_net_R": baseline["baseline_net_R"],
        "baseline_source_sha256": baseline["baseline_source_sha256"],
        "baseline_evidence_sha256": baseline["baseline_evidence_sha256"],
    })
    verified = verify_family_oos_assignment(
        outcome, assigned, registrations, {"candidate-001": baseline}
    )
    assert verified["valid"] is True
    assert verified["sample_role"] == "OOS"
    assert verified["baseline_evidence_sha256"] == baseline["baseline_evidence_sha256"]

def test_assignment_derives_oos_from_candidate_time_and_checks_matched_baseline(tmp_path):
    protocol, _, oos_start = _protocol(tmp_path)
    candidate_time = (oos_start + timedelta(seconds=5)).timestamp()
    outcome, candidate = _rows(protocol, candidate_time, role="OOS")
    verified = verify_family_oos_assignment(
        outcome, candidate, {protocol["preregistration_id"]: protocol}
    )
    assert verified["valid"] is True
    assert verified["sample_role"] == "OOS"
    assert verified["independent_oos"] is True
    assert verified["chronological_purged"] is True


def test_caller_cannot_relabel_train_timestamp_as_oos(tmp_path):
    protocol, train_end, _ = _protocol(tmp_path)
    candidate_time = (train_end - timedelta(seconds=5)).timestamp()
    outcome, candidate = _rows(protocol, candidate_time, role="OOS")
    verified = verify_family_oos_assignment(
        outcome, candidate, {protocol["preregistration_id"]: protocol}
    )
    assert verified["valid"] is False
    assert verified["reason"] == "OOS_CALLER_ROLE_DIFFERS_FROM_CHRONOLOGICAL_ASSIGNMENT"


def test_oos_assignment_rejects_unmatched_baseline(tmp_path):
    protocol, _, oos_start = _protocol(tmp_path)
    candidate_time = (oos_start + timedelta(seconds=5)).timestamp()
    outcome, candidate = _rows(protocol, candidate_time, role="OOS", baseline_ok=False)
    verified = verify_family_oos_assignment(
        outcome, candidate, {protocol["preregistration_id"]: protocol}
    )
    assert verified["valid"] is False
    assert verified["reason"] == "OOS_MATCHED_BASELINE_EVIDENCE_INVALID"


def test_preregistration_append_is_idempotent_and_rejects_conflict(tmp_path):
    protocol, _, _ = _protocol(tmp_path)
    ledger = tmp_path / "strategy_family_oos_preregistrations_v1.jsonl"
    append_family_oos_preregistration(ledger, protocol)
    append_family_oos_preregistration(ledger, protocol)
    assert len(ledger.read_text().splitlines()) == 1
    tampered = dict(protocol)
    tampered["hypothesis_id"] = "different-hypothesis"
    tampered["preregistration_sha256"] = "c" * 64
    with pytest.raises(ValueError, match="OOS_PREREGISTRATION_INVALID"):
        append_family_oos_preregistration(ledger, tampered)
