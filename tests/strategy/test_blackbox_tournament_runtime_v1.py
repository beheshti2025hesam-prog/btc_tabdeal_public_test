import hashlib
import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from forward.blackbox_experience_memory_v1 import (
    append_hypothesis_events, build_hypothesis_event, build_hypothesis_transition_event,
    canonical_sha256,
)
from forward.blackbox_tournament_runtime_v1 import run_competition_cycle
from forward.strategy_v2_run_provenance_v1 import SOURCE_PATHS, create_run_manifest, source_manifest_sha256
import forward.strategy_family_oos_preregistration_v1 as oos_contract
from forward.strategy_family_oos_preregistration_v1 import (
    assign_family_oos_candidate, build_family_oos_preregistration, build_matched_baseline_event,
)
import forward.blackbox_tournament_runtime_v1 as runtime




def _oos_protocol(preregistration_id, source_manifest_sha256, baseline_source_sha256, hypothesis_id, multiple_testing_family, family_id="trend_breakout"):
    real_datetime = oos_contract.datetime
    class FrozenDateTime(real_datetime):
        @classmethod
        def now(cls, tz=None):
            return real_datetime.now(tz) - timedelta(days=5)
    oos_contract.datetime = FrozenDateTime
    now = real_datetime.now(timezone.utc) - timedelta(days=5)
    try:
        return build_family_oos_preregistration(
        preregistration_id=preregistration_id,
        family_id=family_id, family_version=("family-v1" if family_id == "trend_breakout" else "range-v1"),
        train_start_at=(now+timedelta(days=1)).isoformat(),
        train_end_at=(now+timedelta(days=2)).isoformat(),
        oos_start_at=(now+timedelta(days=4)).isoformat(),
        oos_end_at=(now+timedelta(days=30)).isoformat(),
        purge_seconds=86400,
        source_manifest_sha256=source_manifest_sha256,
        baseline_source_sha256=baseline_source_sha256,
        hypothesis_id=hypothesis_id,
        multiple_testing_family=multiple_testing_family,
        )
    finally:
        oos_contract.datetime = real_datetime


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_family_fixture(root, outcomes, candidates, *, attributed_candidates=None, attributed_outcomes=None, registrations=None):
    base = root / "data" / "forward"
    base.mkdir(parents=True, exist_ok=True)
    baseline_events = []
    if registrations:
        for candidate in candidates:
            if candidate.get("sample_role") != "OOS":
                continue
            baseline = build_matched_baseline_event(
                candidate_event_id=candidate["candidate_event_id"],
                family_id=candidate["family_id"],
                family_version=candidate["family_version"],
                candidate_time=candidate["candidate_time"],
                baseline_net_R=candidate["baseline_net_R"],
                baseline_source_sha256=candidate["baseline_source_sha256"],
            )
            baseline_fields = {
                "baseline_match_id": baseline["baseline_match_id"],
                "baseline_observed_at": baseline["baseline_observed_at"],
                "baseline_net_R": baseline["baseline_net_R"],
                "baseline_source_sha256": baseline["baseline_source_sha256"],
                "baseline_evidence_sha256": baseline["baseline_evidence_sha256"],
            }
            candidate.update(baseline_fields)
            for outcome in outcomes:
                if outcome.get("candidate_event_id") == candidate["candidate_event_id"]:
                    outcome.update(baseline_fields)
            baseline_events.append(baseline)
        (base / "strategy_family_matched_baseline_v1.jsonl").write_text(
            "".join(json.dumps(x, sort_keys=True) + "\n" for x in baseline_events)
        )
        registration_map = {x["preregistration_id"]: x for x in registrations}
        baseline_map = {x["candidate_event_id"]: x for x in baseline_events}
        for candidate in candidates:
            candidate.update(assign_family_oos_candidate(candidate, registration_map, baseline_map))
    for row in candidates:
        if row.get("event_type") == "PAPER_CANDIDATE":
            row.setdefault("preapproval_paper_eligible", True)
            row.setdefault("execution_enabled", False)
            row.setdefault("orders_placed", False)
        elif row.get("event_type") == "SHADOW_CANDIDATE":
            row.setdefault("preapproval_paper_eligible", False)
    family_id = "trend_breakout"
    journal = base / "strategy_family_trend_breakout_results_v1.jsonl"
    journal.write_text("".join(json.dumps(x, sort_keys=True) + "\n" for x in candidates + outcomes))
    paper_candidates = [x for x in candidates if x.get("event_type") == "PAPER_CANDIDATE"]
    shadow_candidates = [x for x in candidates if x.get("event_type") == "SHADOW_CANDIDATE"]
    paper_outcomes = [x for x in outcomes if x.get("event_type") == "PAPER_OUTCOME"]
    shadow_outcomes = [x for x in outcomes if x.get("event_type") == "SHADOW_OUTCOME"]
    attributed_candidates = paper_candidates if attributed_candidates is None else attributed_candidates
    attributed_outcomes = paper_outcomes if attributed_outcomes is None else attributed_outcomes
    report = {
        "schema": "hes_strategy_family_results_report_v1",
        "attribution_schema_version": "hes-family-attribution-manifest-v2",
        "execution_enabled": False, "orders_placed": False,
        "families": {
            family_id: {
                "family_id": family_id, "family_version": "family-v1",
                "journal_file": journal.name, "journal_sha256": _sha(journal),
                "journal_event_count": len(candidates) + len(outcomes),
                "journal_candidate_event_count": len(paper_candidates),
                "journal_shadow_candidate_event_count": len(shadow_candidates),
                "journal_outcome_event_count": len(paper_outcomes),
                "journal_shadow_outcome_event_count": len(shadow_outcomes),
                "attributed_candidate_event_ids": [x["event_id"] for x in attributed_candidates],
                "attributed_shadow_candidate_event_ids": [x["event_id"] for x in shadow_candidates],
                "attributed_outcome_event_ids": [x["event_id"] for x in attributed_outcomes],
                "attributed_shadow_outcome_event_ids": [x["event_id"] for x in shadow_outcomes],
                "candidate_count": len(attributed_candidates),
                "shadow_candidate_count": len(shadow_candidates),
                "outcome_count": len(attributed_outcomes),
                "shadow_outcome_count": len(shadow_outcomes),
                "performance_eligible_resolved": sum(x.get("performance_eligible") is True for x in paper_outcomes),
                "execution_enabled": False, "orders_placed": False,
            }
        },
    }
    (base / "strategy_family_results_report_v1.json").write_text(json.dumps(report, sort_keys=True))
    if registrations:
        (base / "strategy_family_oos_preregistrations_v1.jsonl").write_text(
            "".join(json.dumps(x, sort_keys=True) + "\n" for x in registrations)
        )
    return base, journal


def test_family_audit_requires_at_least_100_independent_oos_outcomes(tmp_path):
    sha = "a" * 64
    manifest_sha = "b" * 64
    candidates, outcomes = [], []
    protocol = _oos_protocol("prereg-floor-001", manifest_sha, "e"*64,
                             "HES-BBX-OOS-FLOOR-001", "family-v1")
    # 199 TRAIN + 1 OOS = 200 total: total count alone must not pass.
    for role, count in (("TRAIN", 199), ("OOS", 1)):
        for i in range(count):
            cid = f"{role.lower()}-c{i}"
            window_start = datetime.fromisoformat(protocol["train_start_at"] if role == "TRAIN" else protocol["oos_start_at"])
            candidate_time = (window_start + timedelta(minutes=i)).timestamp()
            observed_at = datetime.fromtimestamp(candidate_time, tz=timezone.utc).isoformat()
            candidates.append({
                "event_type": "PAPER_CANDIDATE", "event_id": cid, "candidate_event_id": cid,
                "candidate_time": candidate_time, "observed_at": observed_at,
                "family_id": "trend_breakout", "family_version": "family-v1",
                "preapproval_paper_eligible": True, "execution_enabled": False,
                "orders_placed": False, "run_id": "run-1", "source_record_sha256": "c" * 64,
                "source_manifest_sha256": protocol["source_manifest_sha256"],
            })
            if role == "OOS":
                candidates[-1].update({
                    "preregistration_id": protocol["preregistration_id"],
                    "preregistration_sha256": protocol["preregistration_sha256"],
                    "hypothesis_id": protocol["hypothesis_id"],
                    "multiple_testing_family": protocol["multiple_testing_family"],
                    "sample_role": "OOS",
                    "oos_assignment_status": "ASSIGNED",
                    "baseline_match_id": cid,
                    "baseline_observed_at": observed_at,
                    "baseline_source_sha256": "e" * 64,
                    "baseline_net_R": 0.2,
                })
            outcomes.append({
                "event_type": "PAPER_OUTCOME", "event_id": f"{role.lower()}-o{i}",
                "family_id": "trend_breakout", "family_version": "family-v1", "run_id": "run-1",
                "candidate_event_id": cid, "candidate_source_sha256": "c" * 64,
                "source_record_sha256": "d" * 64,
                "performance_eligible": True, "paper_fill_confirmed": True,
                "costs_verified": True, "cost_model_status": "VERIFIED",
                "fee_schedule_sha256": sha, "slippage_evidence_sha256": manifest_sha,
                "net_R": 1.0, "baseline_net_R": 0.2 if role == "OOS" else None,
                "baseline_source_sha256": "e" * 64 if role == "OOS" else None,
                "baseline_match_id": cid if role == "OOS" else None,
                "baseline_observed_at": observed_at if role == "OOS" else None,
                "independent_oos": role == "OOS", "chronological_purged": True,
                "provenance_complete": True, "sample_role": role,
                "preregistered": True, "hypothesis_status": "TESTING",
                "preregistration_id": protocol["preregistration_id"],
                "preregistration_sha256": protocol["preregistration_sha256"],
                "source_manifest_sha256": protocol["source_manifest_sha256"],
                "source_hashes": {"source": sha}, "hypothesis_id": protocol["hypothesis_id"],
                "multiple_testing_family": protocol["multiple_testing_family"], "direction": "LONG",
                "regime": "BULLISH", "unmatched": 0, "unscorable": 0,
            })
    _write_family_fixture(tmp_path, outcomes, candidates, registrations=[protocol])
    report = run_competition_cycle(tmp_path)
    family = report["family_evidence_audit"]["families"]["trend_breakout"]
    assert family["verified_eligible_outcome_count"] == 200
    assert family["verified_train_count"] == 199
    assert family["verified_oos_count"] == 1
    assert "INSUFFICIENT_VERIFIED_INDEPENDENT_OOS_OUTCOMES" in family["blockers"]
    assert report["hypotheses_tested"] == 0
    assert report["status"] == "WAITING_FOR_PREREGISTERED_INDEPENDENT_OOS_EVIDENCE"


def test_continuous_cycle_collects_unverified_family_rows_but_never_promotes(tmp_path):
    candidates = [{"event_type": "PAPER_CANDIDATE", "event_id": "c1", "family_id": "trend_breakout",
                   "final_gate_decision": "NO_TRADE"}]
    outcomes = [{"event_type": "PAPER_OUTCOME", "event_id": "o1", "family_id": "trend_breakout",
                 "candidate_event_id": "c1", "performance_eligible": False, "costs_verified": False}]
    base, _ = _write_family_fixture(tmp_path, outcomes, candidates)
    first = run_competition_cycle(tmp_path)
    second = run_competition_cycle(tmp_path)
    assert first["status"] == "WAITING_FOR_PREREGISTERED_INDEPENDENT_OOS_EVIDENCE"
    assert first["hypotheses_tested"] == 0
    assert first["family_evidence_audit"]["eligible_outcomes"] == 0
    assert first["family_evidence_audit"]["families"]["trend_breakout"]["candidate_count"] == 1
    assert "trend_breakout:INSUFFICIENT_VERIFIED_TRAIN_AND_OOS_OUTCOMES" in first["family_evidence_audit"]["blockers"]
    assert second["family_evidence_audit"]["append_result"]["exact_replays"] == 1
    assert first["safety"]["execution_enabled"] is False
    assert first["safety"]["policy_mutation_enabled"] is False


def test_paired_oos_tournament_accepts_only_preregistered_verified_evidence(tmp_path):
    base = tmp_path / "data" / "forward"
    base.mkdir(parents=True)
    sha = "a" * 64
    manifest_sha = "b" * 64
    hypothesis_id = "HES-BBX-TEST-001"
    protocol = _oos_protocol("prereg-tournament-001", manifest_sha, "e"*64,
                             hypothesis_id, "family-v1")
    discovery = build_hypothesis_event(
        hypothesis_id=hypothesis_id, family_id="trend_breakout",
        statement="Test frozen breakout hypothesis against baseline.",
        discovery_window={"start": "2026-01-01T00:00:00+00:00", "end": "2026-06-30T00:00:00+00:00"},
        source_hashes={"discovery": sha},
        feature_definition={"feature": "test_feature", "threshold": 1.0},
        null_hypothesis="No net-R improvement over baseline.",
        alternative_hypothesis="Positive paired net-R improvement over baseline.",
        primary_metric="oos_mean_net_r_minus_baseline",
        falsification_rule="Reject on significant paired underperformance.",
        multiple_testing_family="family-v1",
    )
    ledger = base / "blackbox_hypothesis_events_v1.jsonl"
    append_hypothesis_events(ledger, [discovery])
    append_hypothesis_events(ledger, [
        build_hypothesis_transition_event(
            hypothesis_id=hypothesis_id,
            previous_status="DISCOVERED",
            next_status="PREREGISTERED",
            preregistration_sha256=protocol["preregistration_sha256"],
            source_manifest_sha256=manifest_sha,
            rationale="Pin the hypothesis protocol and independent source manifest.",
        ),
    ])
    candidates, outcomes = [], []
    for role, count in (("TRAIN", 100), ("OOS", 100)):
        for i in range(count):
            cid = f"{role.lower()}-c{i}"
            window_start = datetime.fromisoformat(protocol["train_start_at"] if role == "TRAIN" else protocol["oos_start_at"])
            candidate_time = (window_start + timedelta(minutes=i)).timestamp()
            observed_at = datetime.fromtimestamp(candidate_time, tz=timezone.utc).isoformat()
            candidates.append({"event_type": "PAPER_CANDIDATE", "event_id": cid,
                               "candidate_event_id": cid, "candidate_time": candidate_time, "observed_at": observed_at,
                               "family_id": "trend_breakout", "family_version": "family-v1",
                               "final_gate_decision": "NO_TRADE", "preapproval_paper_eligible": True,
                               "execution_enabled": False, "orders_placed": False,
                               "run_id": "run-1", "source_record_sha256": "c" * 64,
                               "source_manifest_sha256": protocol["source_manifest_sha256"]})
            if role == "OOS":
                candidates[-1].update({
                    "preregistration_id": protocol["preregistration_id"],
                    "preregistration_sha256": protocol["preregistration_sha256"],
                    "hypothesis_id": protocol["hypothesis_id"],
                    "multiple_testing_family": protocol["multiple_testing_family"],
                    "sample_role": "OOS",
                    "oos_assignment_status": "ASSIGNED",
                    "baseline_match_id": cid,
                    "baseline_observed_at": observed_at,
                    "baseline_source_sha256": "e" * 64,
                    "baseline_net_R": 0.2,
                })
            row = {
                "event_type": "PAPER_OUTCOME", "event_id": f"{role.lower()}-o{i}",
                "family_id": "trend_breakout", "family_version": "family-v1", "run_id": "run-1",
                "candidate_event_id": cid, "candidate_source_sha256": "c" * 64,
                "source_record_sha256": "d" * 64,
                "performance_eligible": True, "paper_fill_confirmed": True, "costs_verified": True,
                "cost_model_status": "VERIFIED", "fee_schedule_sha256": sha,
                "slippage_evidence_sha256": manifest_sha,
                "baseline_source_sha256": "e" * 64 if role == "OOS" else None,
                "baseline_match_id": cid if role == "OOS" else None,
                "baseline_observed_at": observed_at if role == "OOS" else None,
                "net_R": 1.0 if role == "TRAIN" else 1.2,
                "baseline_net_R": 0.2 if role == "OOS" else None,
                "independent_oos": role == "OOS", "chronological_purged": True,
                "provenance_complete": True, "sample_role": role,
                "preregistered": True, "hypothesis_status": "TESTING",
                "preregistration_id": protocol["preregistration_id"],
                "preregistration_sha256": protocol["preregistration_sha256"],
                "source_manifest_sha256": protocol["source_manifest_sha256"],
                "source_hashes": {"source": sha}, "hypothesis_id": hypothesis_id,
                "multiple_testing_family": protocol["multiple_testing_family"], "direction": "LONG",
                "regime": ("BULLISH" if i % 2 else "BEARISH") if role == "OOS" else "BULLISH",
                "unmatched": 0, "unscorable": 0,
            }
            outcomes.append(row)
    _write_family_fixture(tmp_path, outcomes, candidates, registrations=[protocol])
    report = run_competition_cycle(tmp_path)
    assert report["status"] == "TOURNAMENT_EVALUATED"
    assert report["hypotheses_tested"] == 1
    assert report["hypothesis_state_gate"]["transitions_to_testing"] == 1
    assert report["family_evidence_audit"]["families"]["trend_breakout"]["candidate_count"] == 200
    result = report["tournament"]["results"][0]
    assert result["status"] == "ACCEPTED"
    assert result["holm_adjusted_p_value"] <= 0.05
    rows = [json.loads(x) for x in ledger.read_text().splitlines()]
    assert rows[-2]["event_type"] == "STATUS_TRANSITION"
    assert rows[-2]["status"] == "TESTING"
    assert rows[-2]["preregistration_sha256"] == protocol["preregistration_sha256"]
    assert rows[-2]["source_manifest_sha256"] == manifest_sha
    assert rows[-1]["event_type"] == "STATUS_TRANSITION"
    assert rows[-1]["status"] == "ACCEPTED"
    assert rows[-1]["preregistration_sha256"] == protocol["preregistration_sha256"]
    assert rows[-1]["source_manifest_sha256"] == manifest_sha
    assert report["safety"]["execution_enabled"] is False
    assert report["safety"]["policy_mutation_enabled"] is False


def test_range_shadow_oos_is_observation_only_and_never_paper_performance(tmp_path):
    base = tmp_path / "data" / "forward"
    base.mkdir(parents=True)
    baseline_sha = "b" * 64
    repository_root = Path(__file__).resolve().parents[2]
    release_root = tmp_path / "releases" / ("a" * 40)
    for relative in SOURCE_PATHS.values():
        source = repository_root / relative
        target = release_root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    manifest = create_run_manifest(
        root=release_root,
        service_name="strategy_policy_v2_forward_evaluator",
        policy_version="test-policy-v1",
        run_id="HESV2-range-shadow-0001",
    )
    source_sha = source_manifest_sha256(manifest)
    protocol = _oos_protocol(
        "range-prereg-001", source_sha, baseline_sha,
        "HES-RANGE-SHADOW-OOS-001", "range-multiple-testing-v1",
        family_id="range_mean_reversion",
    )
    candidate_time = (
        datetime.fromisoformat(protocol["oos_start_at"]) + timedelta(minutes=5)
    ).timestamp()
    observed_at = datetime.fromtimestamp(candidate_time, tz=timezone.utc).isoformat()
    candidate_id = "range-shadow-candidate-001"
    baseline = build_matched_baseline_event(
        candidate_event_id=candidate_id,
        family_id="range_mean_reversion",
        family_version="range-v1",
        candidate_time=candidate_time,
        baseline_net_R=0.1,
        baseline_source_sha256=baseline_sha,
    )
    candidate = {
        "event_type": "SHADOW_CANDIDATE",
        "event_id": candidate_id,
        "candidate_event_id": candidate_id,
        "candidate_time": candidate_time,
        "observed_at": observed_at,
        "family_id": "range_mean_reversion",
        "family_version": "range-v1",
        "source_manifest_sha256": source_sha,
        "source_record_sha256": "c" * 64,
        "source_hashes": manifest["source_hashes"],
        "code_release_id": manifest["code_release_id"],
        "run_manifest_sha256": manifest["run_manifest_sha256"],
        "service_name": manifest["service_name"],
        "policy_version": manifest["policy_version"],
        "preapproval_paper_eligible": False,
        "execution_enabled": False,
        "orders_placed": False,
        "run_id": manifest["run_id"],
    }
    candidate.update(assign_family_oos_candidate(
        candidate, {protocol["preregistration_id"]: protocol},
        {candidate_id: baseline},
    ))
    outcome = {
        "event_type": "SHADOW_OUTCOME",
        "event_id": "range-shadow-outcome-001",
        "family_id": "range_mean_reversion",
        "family_version": "range-v1",
        "run_id": manifest["run_id"],
        "code_release_id": manifest["code_release_id"],
        "candidate_event_id": candidate_id,
        "candidate_source_sha256": candidate["source_record_sha256"],
        "source_record_sha256": "d" * 64,
        "run_manifest_sha256": candidate["run_manifest_sha256"],
        "service_name": candidate["service_name"],
        "policy_version": candidate["policy_version"],
        "sample_role": "OOS",
        "independent_oos": True,
        "chronological_purged": True,
        "preregistered": True,
        "hypothesis_status": "PREREGISTERED",
        "preregistration_id": protocol["preregistration_id"],
        "preregistration_sha256": protocol["preregistration_sha256"],
        "source_manifest_sha256": source_sha,
        "hypothesis_id": protocol["hypothesis_id"],
        "multiple_testing_family": protocol["multiple_testing_family"],
        "baseline_match_id": candidate_id,
        "baseline_observed_at": candidate["baseline_observed_at"],
        "baseline_net_R": candidate["baseline_net_R"],
        "baseline_source_sha256": baseline_sha,
        "baseline_evidence_sha256": candidate["baseline_evidence_sha256"],
        "source_hashes": manifest["source_hashes"],
        "outcome": "wins",
        "outcome_semantics": "SHADOW_OHLC_RESEARCH_PROXY_NOT_PAPER_FILL",
        "paper_fill_confirmed": False,
        "performance_eligible": False,
        "execution_enabled": False,
        "orders_placed": False,
    }
    journal = base / "strategy_family_range_mean_reversion_results_v1.jsonl"
    journal.write_text("".join(json.dumps(x, sort_keys=True) + "\n" for x in (candidate, outcome)))
    (base / "strategy_family_oos_preregistrations_v1.jsonl").write_text(
        json.dumps(protocol, sort_keys=True) + "\n"
    )
    (base / "strategy_family_matched_baseline_v1.jsonl").write_text(
        json.dumps(baseline, sort_keys=True) + "\n"
    )
    (base / "strategy_policy_v2_run_manifests_v2.jsonl").write_text(
        json.dumps(manifest, sort_keys=True) + "\n"
    )
    report = {
        "schema": "hes_strategy_family_results_report_v1",
        "attribution_schema_version": "hes-family-attribution-manifest-v2",
        "execution_enabled": False,
        "orders_placed": False,
        "families": {
            "range_mean_reversion": {
                "family_id": "range_mean_reversion",
                "family_version": "range-v1",
                "activation_state": "RESEARCH_ONLY_NOT_ACTIVE",
                "journal_file": journal.name,
                "journal_sha256": _sha(journal),
                "journal_event_count": 2,
                "journal_candidate_event_count": 0,
                "journal_shadow_candidate_event_count": 1,
                "journal_outcome_event_count": 0,
                "journal_shadow_outcome_event_count": 1,
                "attributed_candidate_event_ids": [],
                "attributed_shadow_candidate_event_ids": [candidate_id],
                "attributed_outcome_event_ids": [],
                "attributed_shadow_outcome_event_ids": [outcome["event_id"]],
                "candidate_count": 0,
                "shadow_candidate_count": 1,
                "outcome_count": 0,
                "shadow_outcome_count": 1,
                "performance_eligible_resolved": 0,
            }
        },
    }
    (base / "strategy_family_results_report_v1.json").write_text(json.dumps(report, sort_keys=True))
    result = run_competition_cycle(tmp_path)
    family = result["family_evidence_audit"]["families"]["range_mean_reversion"]
    assert family["validated_shadow_oos_observation_count"] == 1
    assert family["validated_shadow_oos_observation_ids"] == [outcome["event_id"]]
    assert family["shadow_oos_status"] == "OBSERVATION_ONLY_NOT_PERFORMANCE_ELIGIBLE"
    assert family["verified_eligible_outcome_count"] == 0
    assert result["family_evidence_audit"]["eligible_outcomes"] == 0
    assert result["hypotheses_tested"] == 0
    assert result["safety"]["execution_enabled"] is False
    assert result["safety"]["policy_mutation_enabled"] is False

def test_shadow_candidates_and_outcomes_are_counted_but_never_qualified(tmp_path):
    candidates = [{
        "event_type": "SHADOW_CANDIDATE", "event_id": "shadow-c1",
        "family_id": "trend_breakout", "final_gate_decision": "NO_TRADE",
    }]
    outcomes = [{
        "event_type": "SHADOW_OUTCOME", "event_id": "shadow-o1",
        "family_id": "trend_breakout", "candidate_event_id": "shadow-c1",
        "paper_fill_confirmed": False, "performance_eligible": False,
        "outcome_semantics": "SHADOW_OHLC_RESEARCH_PROXY_NOT_PAPER_FILL",
    }]
    _write_family_fixture(tmp_path, outcomes, candidates)
    report = run_competition_cycle(tmp_path)
    family = report["family_evidence_audit"]["families"]["trend_breakout"]
    assert family["candidate_count"] == 0
    assert family["outcome_count"] == 0
    assert family["shadow_candidate_count"] == 1
    assert family["shadow_outcome_count"] == 1
    assert report["family_evidence_audit"]["eligible_outcomes"] == 0
    assert report["hypotheses_tested"] == 0
    assert report["status"] == "WAITING_FOR_PREREGISTERED_INDEPENDENT_OOS_EVIDENCE"


def test_paper_outcome_without_explicit_fill_confirmation_is_rejected(tmp_path):
    candidate = {
        "event_type": "PAPER_CANDIDATE", "event_id": "paper-c1",
        "family_id": "trend_breakout", "family_version": "family-v1",
        "final_gate_decision": "LONG", "run_id": "run-1",
        "source_record_sha256": "c" * 64,
    }
    outcome = {
        "event_type": "PAPER_OUTCOME", "event_id": "paper-o1",
        "family_id": "trend_breakout", "family_version": "family-v1",
        "run_id": "run-1", "candidate_event_id": "paper-c1",
        "candidate_source_sha256": "c" * 64, "source_record_sha256": "d" * 64,
        "performance_eligible": True, "costs_verified": True, "cost_model_status": "VERIFIED",
        "fee_schedule_sha256": "a" * 64, "slippage_evidence_sha256": "b" * 64,
        "net_R": 1.0, "sample_role": "TRAIN", "chronological_purged": True,
        "provenance_complete": True, "preregistered": True, "hypothesis_status": "TESTING",
        "preregistration_sha256": "a" * 64, "source_manifest_sha256": "b" * 64,
        "source_hashes": {"source": "a" * 64}, "direction": "LONG",
    }
    _write_family_fixture(tmp_path, [outcome], [candidate])
    report = run_competition_cycle(tmp_path)
    family = report["family_evidence_audit"]["families"]["trend_breakout"]
    assert family["verified_eligible_outcome_count"] == 0
    assert family["rejection_reason_counts"]["PAPER_FILL_NOT_CONFIRMED"] == 1
    assert report["hypotheses_tested"] == 0


def test_tournament_rejects_rows_that_fail_family_audit_even_if_local_flags_pass(tmp_path):
    base = tmp_path / "data" / "forward"
    base.mkdir(parents=True)
    sha = "a" * 64
    manifest_sha = "b" * 64
    hypothesis_id = "HES-BBX-UNVERIFIED-001"
    discovery = build_hypothesis_event(
        hypothesis_id=hypothesis_id, family_id="trend_breakout",
        statement="Reject outcomes that bypass the canonical family evidence audit.",
        discovery_window={"start": "2026-01-01T00:00:00+00:00", "end": "2026-06-30T00:00:00+00:00"},
        source_hashes={"discovery": sha},
        feature_definition={"feature": "audit_linkage", "threshold": 1.0},
        null_hypothesis="No net-R improvement over baseline.",
        alternative_hypothesis="Positive paired net-R improvement over baseline.",
        primary_metric="oos_mean_net_r_minus_baseline",
        falsification_rule="Reject if canonical evidence linkage or cost provenance is absent.",
        multiple_testing_family="family-v1",
    )
    ledger = base / "blackbox_hypothesis_events_v1.jsonl"
    append_hypothesis_events(ledger, [discovery])
    append_hypothesis_events(ledger, [
        build_hypothesis_transition_event(
            hypothesis_id=hypothesis_id,
            previous_status="DISCOVERED",
            next_status="PREREGISTERED",
            preregistration_sha256=sha,
            source_manifest_sha256=manifest_sha,
            rationale="Pin the hypothesis protocol and independent source manifest.",
        ),
    ])

    candidates, outcomes = [], []
    for role, count in (("TRAIN", 100), ("OOS", 100)):
        for i in range(count):
            cid = f"{role.lower()}-c{i}"
            candidates.append({
                "event_type": "PAPER_CANDIDATE", "event_id": cid,
                "family_id": "trend_breakout", "family_version": "family-v1",
                "final_gate_decision": "LONG", "run_id": "run-1",
                "source_record_sha256": "c" * 64,
            })
            outcomes.append({
                "event_type": "PAPER_OUTCOME", "event_id": f"{role.lower()}-o{i}",
                "family_id": "trend_breakout", "family_version": "family-v1", "run_id": "run-1",
                # Deliberately invalid linkage: the candidate does not exist in the family journal.
                "candidate_event_id": f"missing-{cid}", "candidate_source_sha256": "c" * 64,
                "source_record_sha256": "d" * 64,
                "performance_eligible": True, "costs_verified": True, "cost_model_status": "VERIFIED",
                # Deliberately omit fee_schedule_sha256 and slippage_evidence_sha256.
                "baseline_source_sha256": "e" * 64 if role == "OOS" else None,
                "net_R": 1.0 if role == "TRAIN" else 1.2,
                "baseline_net_R": 0.2 if role == "OOS" else None,
                "independent_oos": role == "OOS", "chronological_purged": True,
                "provenance_complete": True, "sample_role": role,
                "preregistered": True, "hypothesis_status": "TESTING",
                "preregistration_sha256": sha, "source_manifest_sha256": manifest_sha,
                "source_hashes": {"source": sha}, "hypothesis_id": hypothesis_id,
                "multiple_testing_family": "family-v1", "direction": "LONG",
                "regime": ("BULLISH" if i % 2 else "BEARISH") if role == "OOS" else "BULLISH",
                "unmatched": 0, "unscorable": 0,
            })

    _write_family_fixture(tmp_path, outcomes, candidates)
    report = run_competition_cycle(tmp_path)

    assert report["family_evidence_audit"]["eligible_outcomes"] == 0
    assert report["hypotheses_tested"] == 0
    assert report["status"] == "WAITING_FOR_PREREGISTERED_INDEPENDENT_OOS_EVIDENCE"
    assert report["hypothesis_state_gate"]["transitions_to_testing"] == 0
    ledger_rows = [json.loads(line) for line in ledger.read_text().splitlines()]
    assert ledger_rows[-1]["status"] == "PREREGISTERED"
    assert report["safety"]["policy_mutation_enabled"] is False
    assert report["safety"]["execution_enabled"] is False


@pytest.mark.parametrize("mismatch_field", ["preregistration_sha256", "source_manifest_sha256"])
def test_preregistered_manifest_mismatch_does_not_enter_testing(tmp_path, monkeypatch, mismatch_field):
    base = tmp_path / "data" / "forward"
    base.mkdir(parents=True)
    hypothesis_id = "HES-BBX-MANIFEST-MISMATCH-001"
    prereg_sha = "a" * 64
    source_sha = "b" * 64
    discovery = build_hypothesis_event(
        hypothesis_id=hypothesis_id,
        family_id="trend_breakout",
        statement="A fixed hypothesis with a pinned preregistration.",
        discovery_window={"start": "2026-01-01T00:00:00+00:00", "end": "2026-06-30T00:00:00+00:00"},
        source_hashes={"discovery": "c" * 64},
        feature_definition={"feature": "x", "threshold": 1.0},
        null_hypothesis="No improvement.",
        alternative_hypothesis="Positive improvement.",
        primary_metric="oos_mean_net_r_minus_baseline",
        falsification_rule="Reject on significant paired underperformance.",
        multiple_testing_family="family-v1",
    )
    ledger = base / "blackbox_hypothesis_events_v1.jsonl"
    append_hypothesis_events(ledger, [discovery])
    append_hypothesis_events(ledger, [
        build_hypothesis_transition_event(
            hypothesis_id=hypothesis_id,
            previous_status="DISCOVERED",
            next_status="PREREGISTERED",
            preregistration_sha256=prereg_sha,
            source_manifest_sha256=source_sha,
            rationale="Pin the preregistration and source manifest.",
        ),
    ])
    mismatched_row = {
        "hypothesis_id": hypothesis_id,
        "preregistration_sha256": prereg_sha,
        "source_manifest_sha256": source_sha,
    }
    mismatched_row[mismatch_field] = "d" * 64
    monkeypatch.setattr(runtime, "collect_family_evidence_audit", lambda root: {"families": {}})
    monkeypatch.setattr(
        runtime,
        "_aggregate_hypothesis_evidence",
        lambda root, **kwargs: ([mismatched_row], {"outcomes_seen": 2, "outcomes_qualified": 2, "outcomes_rejected": 0}),
    )
    monkeypatch.setattr(
        runtime,
        "evaluate_hypothesis_tournament",
        lambda rows: (_ for _ in ()).throw(AssertionError("mismatched manifest must not enter tournament")),
    )
    report = runtime.run_competition_cycle(tmp_path)
    assert report["status"] == "WAITING_FOR_PREREGISTERED_INDEPENDENT_OOS_EVIDENCE"
    assert report["hypothesis_state_gate"]["manifest_mismatch_rows"] == 1
    assert report["hypothesis_state_gate"]["registered_hash_matched_rows"] == 0
    rows = [json.loads(line) for line in ledger.read_text().splitlines()]
    assert rows[-1]["status"] == "PREREGISTERED"



def test_family_audit_ignores_legacy_route_only_rows_outside_attribution_manifest(tmp_path):
    attributed_candidate = {
        "event_type": "PAPER_CANDIDATE", "event_id": "valid-candidate",
        "family_id": "trend_breakout", "final_gate_decision": "NO_TRADE",
    }
    legacy_candidate = {
        "event_type": "PAPER_CANDIDATE", "event_id": "legacy-route-only",
        "family_id": "trend_breakout", "final_gate_decision": "NO_TRADE",
    }
    attributed_outcome = {
        "event_type": "PAPER_OUTCOME", "event_id": "valid-outcome",
        "family_id": "trend_breakout", "candidate_event_id": "valid-candidate",
        "performance_eligible": False, "costs_verified": False,
    }
    legacy_outcome = {
        "event_type": "PAPER_OUTCOME", "event_id": "legacy-outcome",
        "family_id": "trend_breakout", "candidate_event_id": "legacy-route-only",
        "performance_eligible": False, "costs_verified": False,
    }
    _write_family_fixture(
        tmp_path,
        [attributed_outcome, legacy_outcome],
        [attributed_candidate, legacy_candidate],
        attributed_candidates=[attributed_candidate],
        attributed_outcomes=[attributed_outcome],
    )
    report = run_competition_cycle(tmp_path)
    family = report["family_evidence_audit"]["families"]["trend_breakout"]
    assert family["candidate_count"] == 1
    assert family["outcome_count"] == 1
    assert family["excluded_legacy_candidate_event_count"] == 1
    assert family["excluded_legacy_outcome_event_count"] == 1
    assert family["verified_eligible_outcome_count"] == 0


def test_family_audit_fails_closed_when_attribution_manifest_is_missing(tmp_path):
    candidates = [{"event_type": "PAPER_CANDIDATE", "event_id": "c1", "family_id": "trend_breakout"}]
    outcomes = [{"event_type": "PAPER_OUTCOME", "event_id": "o1", "family_id": "trend_breakout",
                 "candidate_event_id": "c1", "performance_eligible": False}]
    base, _ = _write_family_fixture(tmp_path, outcomes, candidates)
    report_path = base / "strategy_family_results_report_v1.json"
    report = json.loads(report_path.read_text())
    report.pop("attribution_schema_version")
    report["families"]["trend_breakout"].pop("attributed_candidate_event_ids")
    report["families"]["trend_breakout"].pop("attributed_outcome_event_ids")
    report_path.write_text(json.dumps(report, sort_keys=True))
    result = run_competition_cycle(tmp_path)
    family = result["family_evidence_audit"]["families"]["trend_breakout"]
    assert family["candidate_count"] == 0
    assert family["outcome_count"] == 0
    assert "FAMILY_ATTRIBUTION_MANIFEST_MISSING" in family["blockers"]