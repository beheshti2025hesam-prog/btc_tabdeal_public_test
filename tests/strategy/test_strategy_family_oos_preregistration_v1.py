from datetime import datetime, timedelta, timezone
import hashlib
import json

import pytest

from forward.strategy_family_oos_preregistration_v1 import (
    NO_TRADE_BASELINE_POLICY_ID,
    NO_TRADE_BASELINE_SOURCE_SHA256,
    append_family_oos_preregistration,
    append_matched_baseline_event,
    assign_family_oos_candidate,
    build_family_oos_preregistration,
    build_matched_baseline_event,
    validate_matched_baseline_event,
    verify_family_oos_assignment,
)


def _protocol(tmp_path, *, family_id="trend_breakout", strategy_variant_id=None, baseline_source_sha256="b" * 64):
    now = datetime.now(timezone.utc)
    train_start = now + timedelta(days=1)
    train_end = now + timedelta(days=10)
    oos_start = now + timedelta(days=12)
    oos_end = now + timedelta(days=30)
    event = build_family_oos_preregistration(
        preregistration_id=f"HES-OOS-{family_id.upper()}-20261215-001",
        family_id=family_id,
        family_version="family-v1",
        train_start_at=train_start.isoformat(),
        train_end_at=train_end.isoformat(),
        oos_start_at=oos_start.isoformat(),
        oos_end_at=oos_end.isoformat(),
        purge_seconds=86400,
        source_manifest_sha256="a" * 64,
        baseline_source_sha256=baseline_source_sha256,
        hypothesis_id="HES-HYPOTHESIS-001",
        multiple_testing_family=f"{family_id}-v1",
        strategy_variant_id=strategy_variant_id,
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
        "strategy_variant_id": protocol.get("strategy_variant_id"),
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
    assert before_baseline["reason"] == "OOS_BASELINE_SOURCE_NOT_VERIFIED"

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
    assert verified["valid"] is False
    assert verified["reason"] == "OOS_BASELINE_SOURCE_NOT_VERIFIED"

def test_assignment_derives_oos_from_candidate_time_and_checks_matched_baseline(tmp_path, monkeypatch):
    protocol, _, oos_start = _protocol(tmp_path)
    candidate_time = (oos_start + timedelta(seconds=5)).timestamp()
    outcome, candidate = _rows(protocol, candidate_time, role="OOS")
    for key in ("baseline_match_id", "baseline_observed_at", "baseline_source_sha256", "baseline_net_R", "baseline_evidence_sha256"):
        candidate.pop(key, None)
    verified = verify_family_oos_assignment(
        outcome, candidate, {protocol["preregistration_id"]: protocol}
    )
    assert verified["valid"] is False
    assert verified["reason"] == "OOS_BASELINE_SOURCE_NOT_VERIFIED"
    import forward.strategy_family_oos_preregistration_v1 as oos_contract
    real_datetime = oos_contract.datetime
    class MaturedDateTime(real_datetime):
        @classmethod
        def now(cls, tz=None):
            return real_datetime.fromtimestamp(candidate_time + 120, tz=timezone.utc)
    monkeypatch.setattr(oos_contract, "datetime", MaturedDateTime)
    baseline = build_matched_baseline_event(
        candidate_event_id=candidate["candidate_event_id"],
        family_id=protocol["family_id"], family_version=protocol["family_version"],
        candidate_time=candidate_time, baseline_net_R=0.1,
        baseline_source_sha256=protocol["baseline_source_sha256"],
        baseline_observed_at=datetime.fromtimestamp(candidate_time + 60, tz=timezone.utc).isoformat(),
    )
    outcome.update({key: baseline[key] for key in (
        "baseline_match_id", "baseline_observed_at", "baseline_net_R",
        "baseline_source_sha256", "baseline_evidence_sha256",
    )})
    verified = verify_family_oos_assignment(
        outcome, candidate, {protocol["preregistration_id"]: protocol},
        {candidate["candidate_event_id"]: baseline},
    )
    assert verified["valid"] is False
    assert verified["reason"] == "OOS_BASELINE_SOURCE_NOT_VERIFIED"


@pytest.mark.parametrize(
    ("target", "field", "invalid_value"),
    [
        ("outcome", "event_type", "PAPER_OUTCOME"),
        ("outcome", "outcome_semantics", "PAPER_FILL"),
        ("outcome", "paper_fill_confirmed", True),
        ("outcome", "performance_eligible", True),
        ("outcome", "execution_enabled", True),
        ("outcome", "orders_placed", True),
        ("candidate", "event_type", "PAPER_CANDIDATE"),
        ("candidate", "event_type", None),
        ("candidate", "preapproval_paper_eligible", True),
        ("candidate", "execution_enabled", True),
        ("candidate", "orders_placed", True),
    ],
)
def test_observation_only_exception_rejects_each_non_research_flag(
    tmp_path, target, field, invalid_value
):
    protocol, _, oos_start = _protocol(tmp_path, family_id="range_mean_reversion")
    candidate_time = (oos_start + timedelta(seconds=5)).timestamp()
    outcome, candidate = _rows(protocol, candidate_time, role="OOS")
    outcome.update({
        "event_type": "SHADOW_OUTCOME",
        "outcome_semantics": "SHADOW_OHLC_RESEARCH_PROXY_NOT_PAPER_FILL",
        "paper_fill_confirmed": False,
        "performance_eligible": False,
        "execution_enabled": False,
        "orders_placed": False,
    })
    candidate.update({
        "event_type": "SHADOW_CANDIDATE",
        "preapproval_paper_eligible": False,
        "execution_enabled": False,
        "orders_placed": False,
    })
    row = outcome if target == "outcome" else candidate
    row[field] = invalid_value
    rejected = verify_family_oos_assignment(
        outcome, candidate, {protocol["preregistration_id"]: protocol},
        {}, observation_only=True,
    )
    assert rejected["valid"] is False
    assert rejected["reason"] == "OOS_OBSERVATION_ONLY_SCOPE_INVALID"


def test_observation_only_exception_is_scoped_to_range_shadow_research(tmp_path):
    protocol, _, oos_start = _protocol(tmp_path, family_id="range_mean_reversion")
    candidate_time = (oos_start + timedelta(seconds=5)).timestamp()
    outcome, candidate = _rows(protocol, candidate_time, role="OOS")
    outcome.update({
        "event_type": "SHADOW_OUTCOME",
        "outcome_semantics": "SHADOW_OHLC_RESEARCH_PROXY_NOT_PAPER_FILL",
        "paper_fill_confirmed": False,
        "performance_eligible": False,
        "execution_enabled": False,
        "orders_placed": False,
    })
    candidate.update({
        "event_type": "SHADOW_CANDIDATE",
        "preapproval_paper_eligible": False,
        "execution_enabled": False,
        "orders_placed": False,
    })
    result = verify_family_oos_assignment(
        outcome, candidate, {protocol["preregistration_id"]: protocol},
        {}, observation_only=True,
    )
    assert result["valid"] is False
    assert result["reason"] == "OOS_MATCHED_BASELINE_EVENT_NOT_READY"


def test_observation_only_exception_cannot_bypass_other_family_baseline_gate(tmp_path):
    protocol, _, oos_start = _protocol(tmp_path)
    candidate_time = (oos_start + timedelta(seconds=5)).timestamp()
    outcome, candidate = _rows(protocol, candidate_time, role="OOS")
    outcome.update({
        "event_type": "SHADOW_OUTCOME",
        "outcome_semantics": "SHADOW_OHLC_RESEARCH_PROXY_NOT_PAPER_FILL",
        "paper_fill_confirmed": False,
        "performance_eligible": False,
        "execution_enabled": False,
        "orders_placed": False,
    })
    candidate.update({
        "event_type": "SHADOW_CANDIDATE",
        "preapproval_paper_eligible": False,
        "execution_enabled": False,
        "orders_placed": False,
    })
    rejected = verify_family_oos_assignment(
        outcome, candidate, {protocol["preregistration_id"]: protocol},
        {}, observation_only=True,
    )
    assert rejected["valid"] is False
    assert rejected["reason"] == "OOS_OBSERVATION_ONLY_SCOPE_INVALID"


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
    assert verified["reason"] == "OOS_BASELINE_SOURCE_NOT_VERIFIED"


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


def test_indicator_oos_protocol_and_baseline_are_variant_scoped(tmp_path, monkeypatch):
    import forward.strategy_family_oos_preregistration_v1 as contract

    real_datetime = contract.datetime
    class PastDateTime(real_datetime):
        @classmethod
        def now(cls, tz=None):
            return real_datetime.now(tz) - timedelta(days=5)
    monkeypatch.setattr(contract, "datetime", PastDateTime)
    now = real_datetime.now(timezone.utc) - timedelta(days=5)
    protocol = build_family_oos_preregistration(
        preregistration_id="HES-OOS-INDICATOR-TREND-001",
        family_id="indicator_strategy",
        family_version="hes-indicator-strategy-family-v1.0.0",
        strategy_variant_id="trend_confirmation",
        train_start_at=(now + timedelta(days=1)).isoformat(),
        train_end_at=(now + timedelta(days=2)).isoformat(),
        oos_start_at=(now + timedelta(days=4)).isoformat(),
        oos_end_at=(now + timedelta(days=30)).isoformat(),
        purge_seconds=86400,
        source_manifest_sha256="a" * 64,
        baseline_source_sha256=contract.NO_TRADE_BASELINE_SOURCE_SHA256,
        hypothesis_id="HES-INDICATOR-TREND-001",
        multiple_testing_family="indicator-family-v1",
    )
    monkeypatch.setattr(contract, "datetime", real_datetime)
    assert protocol["strategy_variant_id"] == "trend_confirmation"
    assert protocol["baseline_policy_id"] == contract.NO_TRADE_BASELINE_POLICY_ID
    assert contract.validate_family_oos_preregistration(protocol)
    with pytest.raises(ValueError, match="OOS_INDICATOR_VARIANT_REQUIRED_OR_INVALID"):
        build_family_oos_preregistration(
            preregistration_id="missing-variant", family_id="indicator_strategy",
            family_version="hes-indicator-strategy-family-v1.0.0",
            train_start_at=(real_datetime.now(timezone.utc)+timedelta(days=1)).isoformat(),
            train_end_at=(real_datetime.now(timezone.utc)+timedelta(days=2)).isoformat(),
            oos_start_at=(real_datetime.now(timezone.utc)+timedelta(days=4)).isoformat(),
            oos_end_at=(real_datetime.now(timezone.utc)+timedelta(days=30)).isoformat(),
            purge_seconds=86400, source_manifest_sha256="a"*64,
            baseline_source_sha256="b"*64, hypothesis_id="H", multiple_testing_family="M",
        )

    candidate_time = (real_datetime.now(timezone.utc)-timedelta(minutes=2)).timestamp()
    observed = real_datetime.now(timezone.utc).isoformat()
    candidate = {
        "event_id":"indicator-candidate-001","candidate_event_id":"indicator-candidate-001",
        "candidate_time":candidate_time,"observed_at":observed,
        "strategy_family_id":"indicator_strategy",
        "strategy_family_version":"hes-indicator-strategy-family-v1.0.0",
        "strategy_variant_id":"trend_confirmation",
        "source_manifest_sha256":protocol["source_manifest_sha256"],
    }
    registrations={protocol["preregistration_id"]:protocol}
    assigned=assign_family_oos_candidate(candidate,registrations)
    assert assigned["sample_role"]=="OOS"
    assert assigned["baseline_evidence_status"]=="PENDING"
    baseline=build_matched_baseline_event(
        candidate_event_id=candidate["event_id"], family_id="indicator_strategy",
        family_version=protocol["family_version"], strategy_variant_id="trend_confirmation",
        candidate_time=candidate_time, baseline_net_R=0.0,
        baseline_source_sha256=protocol["baseline_source_sha256"],
        baseline_observed_at=real_datetime.now(timezone.utc).isoformat(),
    )
    baseline["evaluation_horizon_minutes"] = 7
    baseline["evaluation_end_at"] = datetime.fromtimestamp(
        int(datetime.fromisoformat(baseline["baseline_observed_at"]).timestamp()), timezone.utc
    ).isoformat()
    baseline["baseline_observed_at"] = baseline["evaluation_end_at"]
    baseline.pop("baseline_evidence_sha256", None)
    baseline["baseline_evidence_sha256"] = hashlib.sha256(
        json.dumps(baseline, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("utf-8")
    ).hexdigest()
    assert validate_matched_baseline_event(baseline)
    baselines={candidate["event_id"]:baseline}
    assigned=assign_family_oos_candidate(candidate,registrations,baselines)
    assert assigned["baseline_evidence_status"]=="MATCHED"
    assert assigned["baseline_policy_id"]==contract.NO_TRADE_BASELINE_POLICY_ID
    outcome={
        "event_id":"indicator-outcome-001","candidate_event_id":candidate["event_id"],
        "family_id":"indicator_strategy","family_version":protocol["family_version"],
        "strategy_variant_id":"trend_confirmation",
        **{key:assigned[key] for key in (
            "preregistration_id","preregistration_sha256","source_manifest_sha256",
            "hypothesis_id","multiple_testing_family","sample_role","independent_oos",
            "chronological_purged","preregistered","hypothesis_status",
            "baseline_match_id","baseline_observed_at","baseline_net_R",
            "baseline_source_sha256","baseline_policy_id","baseline_evidence_sha256",
        )},
        "observed_at": baseline["evaluation_end_at"], "hold_minutes": 7,
        "exit_candle_close_time": int(datetime.fromisoformat(baseline["evaluation_end_at"]).timestamp()),
    }
    verified=verify_family_oos_assignment(outcome,assigned,registrations,baselines)
    assert verified["valid"] is True
    wrong_horizon=dict(outcome, hold_minutes=8)
    rejected_horizon=verify_family_oos_assignment(wrong_horizon,assigned,registrations,baselines)
    assert rejected_horizon["valid"] is False
    assert rejected_horizon["reason"]=="OOS_MATCHED_BASELINE_BINDING_INVALID"
    nonzero=dict(baseline, baseline_net_R=0.01)
    nonzero.pop("baseline_evidence_sha256",None)
    nonzero["baseline_evidence_sha256"]=hashlib.sha256(
        json.dumps(nonzero,sort_keys=True,separators=(",",":"),ensure_ascii=True,allow_nan=False).encode("utf-8")
    ).hexdigest()
    assert not validate_matched_baseline_event(nonzero)
    wrong_variant=dict(assigned)
    wrong_variant["strategy_variant_id"]="momentum_breakout"
    rejected=verify_family_oos_assignment(outcome,wrong_variant,registrations,baselines)
    assert rejected["valid"] is False
    assert rejected["reason"]=="OOS_CANDIDATE_VARIANT_MISMATCH"
    other_variant=dict(candidate, strategy_variant_id="momentum_breakout")
    assert "preregistration_id" not in assign_family_oos_candidate(other_variant,registrations)


def test_indicator_baseline_variant_is_required_and_bound():
    with pytest.raises(ValueError, match="OOS_INDICATOR_VARIANT_REQUIRED_OR_INVALID"):
        build_matched_baseline_event(
            candidate_event_id="indicator-candidate-002", family_id="indicator_strategy",
            family_version="hes-indicator-strategy-family-v1.0.0",
            candidate_time=1_800_000_000, baseline_net_R=0.0,
            baseline_source_sha256="b"*64,
            baseline_observed_at=datetime.now(timezone.utc).isoformat(),
        )


def test_indicator_oos_rejects_noncanonical_baseline_and_unknown_family_stays_unassigned():
    import forward.strategy_family_oos_preregistration_v1 as contract

    now=datetime.now(timezone.utc)
    with pytest.raises(ValueError,match="OOS_INDICATOR_BASELINE_MUST_BE_NO_TRADE_ZERO_R"):
        build_family_oos_preregistration(
            preregistration_id="indicator-wrong-baseline",family_id="indicator_strategy",
            family_version="hes-indicator-strategy-family-v1.0.0",
            strategy_variant_id="trend_confirmation",
            train_start_at=(now+timedelta(days=1)).isoformat(),
            train_end_at=(now+timedelta(days=2)).isoformat(),
            oos_start_at=(now+timedelta(days=4)).isoformat(),
            oos_end_at=(now+timedelta(days=30)).isoformat(),
            purge_seconds=86400,source_manifest_sha256="a"*64,
            baseline_source_sha256="b"*64,hypothesis_id="H",multiple_testing_family="M",
        )
    unknown={"event_id":"legacy-candidate","strategy_family_id":"legacy_unknown",
             "strategy_family_version":"v1","observed_at":now.isoformat(),
             "candidate_time":now.timestamp()-30}
    assert assign_family_oos_candidate(unknown,{})==unknown
    missing_variant={"event_id":"indicator-missing-variant","strategy_family_id":"indicator_strategy",
                     "strategy_family_version":"hes-indicator-strategy-family-v1.0.0",
                     "observed_at":now.isoformat(),"candidate_time":now.timestamp()-30}
    blocked=assign_family_oos_candidate(missing_variant,{})
    assert blocked["oos_assignment_status"]=="BLOCKED"
    assert blocked["oos_assignment_reason"]=="OOS_INDICATOR_VARIANT_REQUIRED_OR_INVALID"


def test_indicator_zero_r_baseline_rejects_nonzero_values():
    import forward.strategy_family_oos_preregistration_v1 as contract
    now = datetime.now(timezone.utc)
    with pytest.raises(ValueError, match="OOS_INDICATOR_BASELINE_MUST_BE_NO_TRADE_ZERO_R"):
        build_matched_baseline_event(
            candidate_event_id="indicator-nonzero-baseline",
            family_id="indicator_strategy",
            family_version="hes-indicator-strategy-family-v1.0.0",
            strategy_variant_id="trend_confirmation",
            candidate_time=(now - timedelta(minutes=5)).timestamp(),
            baseline_net_R=0.01,
            baseline_source_sha256=contract.NO_TRADE_BASELINE_SOURCE_SHA256,
            baseline_observed_at=now.isoformat(),
        )


def test_trend_breakout_subvariants_are_preregistered_and_assigned_independently(tmp_path):
    for variant in ("trend_confirmation", "momentum_breakout"):
        protocol, _, _ = _protocol(
            tmp_path, family_id="trend_breakout", strategy_variant_id=variant,
        )
        assert protocol["strategy_variant_id"] == variant
        assert "baseline_policy_id" not in protocol
        no_trade_protocol = build_family_oos_preregistration(
            preregistration_id=f"HES-OOS-TREND-{variant.upper()}-NO-TRADE-001",
            family_id="trend_breakout",
            family_version="family-v1",
            train_start_at=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
            train_end_at=(datetime.now(timezone.utc) + timedelta(days=10)).isoformat(),
            oos_start_at=(datetime.now(timezone.utc) + timedelta(days=12)).isoformat(),
            oos_end_at=(datetime.now(timezone.utc) + timedelta(days=30)).isoformat(),
            purge_seconds=86400,
            source_manifest_sha256="a" * 64,
            baseline_source_sha256=NO_TRADE_BASELINE_SOURCE_SHA256,
            hypothesis_id="HES-HYPOTHESIS-TREND-NO-TRADE-001",
            multiple_testing_family="trend-breakout-no-trade-v1",
            strategy_variant_id=variant,
        )
        assert no_trade_protocol["baseline_policy_id"] == NO_TRADE_BASELINE_POLICY_ID
        candidate_time = datetime.fromisoformat(protocol["train_start_at"]).timestamp() + 1
        observed_at = datetime.fromtimestamp(candidate_time, tz=timezone.utc).isoformat()
        candidate = {
            "event_id": f"candidate-{variant}",
            "candidate_event_id": f"candidate-{variant}",
            "candidate_time": candidate_time,
            "observed_at": observed_at,
            "strategy_family_id": "trend_breakout",
            "strategy_family_version": "family-v1",
            "strategy_variant_id": variant,
            "source_manifest_sha256": protocol["source_manifest_sha256"],
        }
        assigned = assign_family_oos_candidate(
            candidate, {protocol["preregistration_id"]: protocol},
        )
        assert assigned["oos_assignment_status"] == "ASSIGNED"
        assert assigned["strategy_variant_id"] == variant
        assert assigned["sample_role"] == "TRAIN"




def test_trend_oos_accepts_only_release_pinned_no_trade_baseline(tmp_path, monkeypatch):
    protocol, _, oos_start = _protocol(
        tmp_path,
        family_id="trend_breakout",
        strategy_variant_id="trend_confirmation",
        baseline_source_sha256=NO_TRADE_BASELINE_SOURCE_SHA256,
    )
    candidate_time = (oos_start + timedelta(seconds=5)).timestamp()
    candidate_id = "trend-no-trade-oos-candidate"
    candidate = {
        "event_id": candidate_id,
        "candidate_event_id": candidate_id,
        "candidate_time": candidate_time,
        "observed_at": datetime.fromtimestamp(candidate_time, tz=timezone.utc).isoformat(),
        "strategy_family_id": "trend_breakout",
        "strategy_family_version": protocol["family_version"],
        "strategy_variant_id": "trend_confirmation",
        "source_manifest_sha256": protocol["source_manifest_sha256"],
        "preapproval_paper_eligible": True,
        "execution_enabled": False,
        "orders_placed": False,
    }
    import forward.strategy_family_oos_preregistration_v1 as oos_contract
    real_datetime = oos_contract.datetime

    class MaturedDateTime(real_datetime):
        @classmethod
        def now(cls, tz=None):
            return real_datetime.fromtimestamp(candidate_time + 120, tz=timezone.utc)

    monkeypatch.setattr(oos_contract, "datetime", MaturedDateTime)
    baseline = build_matched_baseline_event(
        candidate_event_id=candidate_id,
        family_id="trend_breakout",
        family_version=protocol["family_version"],
        candidate_time=candidate_time,
        baseline_net_R=0.0,
        baseline_source_sha256=NO_TRADE_BASELINE_SOURCE_SHA256,
        baseline_observed_at=datetime.fromtimestamp(candidate_time + 60, tz=timezone.utc).isoformat(),
        strategy_variant_id="trend_confirmation",
    )
    assigned = assign_family_oos_candidate(
        candidate,
        {protocol["preregistration_id"]: protocol},
        {candidate_id: baseline},
    )
    assert assigned["sample_role"] == "OOS"
    assert assigned["baseline_policy_id"] == NO_TRADE_BASELINE_POLICY_ID
    outcome = dict(assigned)
    verified = verify_family_oos_assignment(
        outcome,
        assigned,
        {protocol["preregistration_id"]: protocol},
        {candidate_id: baseline},
    )
    assert verified["valid"] is True
    assert verified["sample_role"] == "OOS"

def test_trend_breakout_rejects_unknown_subvariant(tmp_path):
    with pytest.raises(ValueError, match="OOS_TREND_BREAKOUT_VARIANT_INVALID"):
        _protocol(tmp_path, family_id="trend_breakout", strategy_variant_id="unknown")


def test_cost_adjusted_trend_variant_requires_its_own_preregistration(tmp_path):
    protocol, _, _ = _protocol(
        tmp_path, strategy_variant_id="strategy_v2_cost_adjusted"
    )
    assert protocol["strategy_variant_id"] == "strategy_v2_cost_adjusted"
    assert protocol["execution_enabled"] is False
    assert protocol["orders_placed"] is False
