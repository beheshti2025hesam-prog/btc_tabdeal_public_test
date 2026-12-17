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
from scripts.run_indicator_strategy_forward_paper_v1 import INDICATOR_SOURCE_PATHS
from forward.strategy_family_oos_preregistration_v1 import NO_TRADE_BASELINE_SOURCE_SHA256
import forward.strategy_family_oos_preregistration_v1 as oos_contract
from forward.strategy_family_oos_preregistration_v1 import (
    assign_family_oos_candidate, build_family_oos_preregistration, build_matched_baseline_event,
)
import forward.blackbox_tournament_runtime_v1 as runtime




def _oos_protocol(preregistration_id, source_manifest_sha256, baseline_source_sha256, hypothesis_id, multiple_testing_family, family_id="trend_breakout", family_version=None, strategy_variant_id=None):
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
        family_id=family_id, family_version=(family_version or ("family-v1" if family_id == "trend_breakout" else "range-v1")),
        strategy_variant_id=strategy_variant_id,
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
                baseline_observed_at=datetime.now(timezone.utc).isoformat(),
                strategy_variant_id=candidate.get("strategy_variant_id"),
            )
            baseline_events.append(baseline)
        (base / "strategy_family_matched_baseline_v1.jsonl").write_text(
            "".join(json.dumps(x, sort_keys=True) + "\n" for x in baseline_events)
        )
        registration_map = {x["preregistration_id"]: x for x in registrations}
        baseline_fields = (
            "baseline_match_id", "baseline_observed_at", "baseline_net_R",
            "baseline_source_sha256", "baseline_evidence_sha256",
        )
        # Candidate/outcome rows are immutable and predate baseline maturity.
        # The audit must join the later append-only baseline ledger itself.
        for candidate in candidates:
            for key in baseline_fields:
                candidate.pop(key, None)
            candidate.update(assign_family_oos_candidate(candidate, registration_map))
        for outcome in outcomes:
            for key in baseline_fields:
                outcome.pop(key, None)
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
    assert family["verified_eligible_outcome_count"] == 199
    assert family["verified_train_count"] == 199
    assert family["verified_oos_count"] == 0
    assert "INSUFFICIENT_VERIFIED_INDEPENDENT_OOS_OUTCOMES" in family["blockers"]
    assert report["hypotheses_tested"] == 0
    assert report["status"] == "WAITING_FOR_PREREGISTERED_INDEPENDENT_OOS_EVIDENCE"


def test_family_oos_maturity_cannot_be_pooled_across_strategy_variants(tmp_path):
    sha = "a" * 64
    manifest_sha = "b" * 64
    protocols = [
        _oos_protocol(
            "prereg-variant-trend", manifest_sha, NO_TRADE_BASELINE_SOURCE_SHA256,
            "HES-TREND-VARIANT-001", "trend-variants-v1",
            strategy_variant_id="trend_confirmation",
        ),
        _oos_protocol(
            "prereg-variant-momentum", manifest_sha, NO_TRADE_BASELINE_SOURCE_SHA256,
            "HES-MOMENTUM-VARIANT-001", "trend-variants-v1",
            strategy_variant_id="momentum_breakout",
        ),
    ]
    candidates, outcomes = [], []
    for protocol in protocols:
        variant = protocol["strategy_variant_id"]
        for role, count in (("TRAIN", 50), ("OOS", 50)):
            window_start = datetime.fromisoformat(
                protocol["train_start_at"] if role == "TRAIN" else protocol["oos_start_at"]
            )
            for index in range(count):
                candidate_id = f"{variant}-{role.lower()}-{index}"
                candidate_time = (window_start + timedelta(minutes=index)).timestamp()
                observed_at = datetime.fromtimestamp(candidate_time, tz=timezone.utc).isoformat()
                candidates.append({
                    "event_type": "PAPER_CANDIDATE",
                    "event_id": candidate_id,
                    "candidate_event_id": candidate_id,
                    "candidate_time": candidate_time,
                    "observed_at": observed_at,
                    "family_id": "trend_breakout",
                    "family_version": "family-v1",
                    "strategy_variant_id": variant,
                    "sample_role": role,
                    "preapproval_paper_eligible": True,
                    "execution_enabled": False,
                    "orders_placed": False,
                    "run_id": "run-1",
                    "source_record_sha256": "c" * 64,
                    "source_manifest_sha256": protocol["source_manifest_sha256"],
                    "baseline_net_R": 0.0 if role == "OOS" else None,
                    "baseline_source_sha256": NO_TRADE_BASELINE_SOURCE_SHA256 if role == "OOS" else None,
                })
                outcome = {
                    "event_type": "PAPER_OUTCOME",
                    "event_id": f"{candidate_id}-outcome",
                    "family_id": "trend_breakout",
                    "family_version": "family-v1",
                    "strategy_variant_id": variant,
                    "run_id": "run-1",
                    "candidate_event_id": candidate_id,
                    "candidate_source_sha256": "c" * 64,
                    "source_record_sha256": "d" * 64,
                    "performance_eligible": True,
                    "paper_fill_confirmed": True,
                    "costs_verified": True,
                    "cost_model_status": "VERIFIED",
                    "fee_schedule_sha256": sha,
                    "slippage_evidence_sha256": manifest_sha,
                    "net_R": 1.0,
                    "independent_oos": role == "OOS",
                    "chronological_purged": True,
                    "provenance_complete": True,
                    "sample_role": role,
                    "preregistered": True,
                    "hypothesis_status": "TESTING",
                    "preregistration_id": protocol["preregistration_id"],
                    "preregistration_sha256": protocol["preregistration_sha256"],
                    "source_manifest_sha256": protocol["source_manifest_sha256"],
                    "source_hashes": {"source": sha},
                    "hypothesis_id": protocol["hypothesis_id"],
                    "multiple_testing_family": protocol["multiple_testing_family"],
                    "direction": "LONG",
                    "regime": "BULLISH",
                    "unmatched": 0,
                    "unscorable": 0,
                }
                outcome["baseline_policy_id"] = "HES_NO_TRADE_ZERO_R_V1"
                outcomes.append(outcome)
    _write_family_fixture(tmp_path, outcomes, candidates, registrations=protocols)
    report = run_competition_cycle(tmp_path)
    family = report["family_evidence_audit"]["families"]["trend_breakout"]
    assert family["verified_train_count"] == 100
    assert family["verified_oos_count"] == 100
    assert family["variants"]["trend_confirmation"]["verified_oos_count"] == 50
    assert family["variants"]["momentum_breakout"]["verified_oos_count"] == 50
    assert "STRATEGY_VARIANT:trend_confirmation:INSUFFICIENT_VERIFIED_INDEPENDENT_OOS_OUTCOMES" in family["blockers"]
    assert "STRATEGY_VARIANT:momentum_breakout:INSUFFICIENT_VERIFIED_INDEPENDENT_OOS_OUTCOMES" in family["blockers"]
    assert any("STRATEGY_VARIANT:trend_confirmation:" in item for item in report["family_evidence_audit"]["blockers"])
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
    assert second["family_evidence_audit"]["append_result"]["exact_replays"] == 2
    assert first["safety"]["execution_enabled"] is False
    assert first["safety"]["policy_mutation_enabled"] is False


def test_paired_oos_tournament_blocks_unverified_baseline_sources(tmp_path):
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
    assert report["status"] == "WAITING_FOR_PREREGISTERED_INDEPENDENT_OOS_EVIDENCE"
    assert report["hypotheses_tested"] == 0
    family = report["family_evidence_audit"]["families"]["trend_breakout"]
    assert family["verified_eligible_outcome_count"] == 100
    assert family["verified_train_count"] == 100
    assert family["verified_oos_count"] == 0
    assert "INSUFFICIENT_VERIFIED_INDEPENDENT_OOS_OUTCOMES" in family["blockers"]
    rows = [json.loads(x) for x in ledger.read_text().splitlines()]
    assert rows[-1]["event_type"] == "STATUS_TRANSITION"
    assert rows[-1]["status"] == "PREREGISTERED"
    assert not any(row.get("status") in ("TESTING", "ACCEPTED") for row in rows)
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
        baseline_observed_at=datetime.now(timezone.utc).isoformat(),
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

def _indicator_row_sha(row):
    payload={key:value for key,value in dict(row).items() if key!="source_record_sha256"}
    return hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(",",":"),
        ensure_ascii=False,allow_nan=False).encode("utf-8")).hexdigest()


def test_indicator_family_shadow_oos_is_variant_scoped_and_never_performance(tmp_path):
    base,_=_write_family_fixture(tmp_path,[],[])
    repository_root=Path(__file__).resolve().parents[2]
    release_root=tmp_path/"releases"/("e"*40)
    for relative in INDICATOR_SOURCE_PATHS.values():
        source=repository_root/relative
        target=release_root/relative
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(source,target)
    manifest=create_run_manifest(
        root=release_root,
        service_name="hes-indicator-strategy-forward-paper",
        policy_version="hes-indicator-strategy-family-v1.0.0",
        run_id="HESIND-test-run-0001",
        source_paths=INDICATOR_SOURCE_PATHS,
        run_scope="INDICATOR_STRATEGY_FORWARD_PAPER",
    )
    source_sha=source_manifest_sha256(manifest)
    protocol=_oos_protocol(
        "indicator-prereg-001",source_sha,NO_TRADE_BASELINE_SOURCE_SHA256,
        "HES-INDICATOR-TREND-OOS-001","indicator-family-v1",
        family_id="indicator_strategy",
        family_version="hes-indicator-strategy-family-v1.0.0",
        strategy_variant_id="trend_confirmation",
    )
    candidate_time=int((int(datetime.now(timezone.utc).timestamp())//60-1)*60)
    observed=datetime.now(timezone.utc).isoformat()
    raw_entry_bar={
        "schema":"hes_global_candle_v1","source":"gateio_public_spot","symbol":"BTC_USDT",
        "timeframe":"1m","open_time":int(candidate_time),"close_time":int(candidate_time)+60,
        "open":100.0,"high":103.5,"low":99.5,"close":103.0,
        "volume":1.0,"quote_volume":103.0,"closed":True,"observed_at":observed,
    }
    entry_bar_sha=hashlib.sha256(json.dumps(
        raw_entry_bar,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False
    ).encode("utf-8")).hexdigest()
    (base/"global_market_candles_1m_v1.jsonl").write_text(json.dumps(raw_entry_bar,sort_keys=True)+"\n")
    candidate_id="hes-indicator-forward-trend_confirmation-test"
    candidate={
        "schema":"hes_indicator_strategy_forward_decision_v1",
        "event_id":candidate_id,"candidate_event_id":candidate_id,
        "candidate_time":candidate_time,"observed_at":observed,
        "entry_candle_open_time":candidate_time,
        "entry_1m_candle_sha256":entry_bar_sha,"one_minute_path_sha256":entry_bar_sha,
        "one_minute_candle_count":1,"path_provenance_status":"VERIFIED_CHAIN_V1",
        "max_hold_minutes":1440,
        "symbol":"BTC_USDT","timeframe":"15m","status":"OPENED",
        "strategy_family_id":"indicator_strategy",
        "strategy_family_version":"hes-indicator-strategy-family-v1.0.0",
        "strategy_variant_id":"trend_confirmation","direction":"LONG",
        "market_regime":"BULLISH","entry":100.0,"stop_loss":99.0,"take_profit":103.0,
        "cost_assumption_round_trip_bps":20,
        "input_sha256_by_timeframe":{"15m":"1"*64,"1h":"2"*64,"4h":"3"*64},
        "research_only":True,"performance_eligible":False,"training_label_eligible":False,
        "candidate_generation_authorized":False,"decision_authority":False,
        "risk_gate_bypass":False,"execution_enabled":False,"orders_placed":False,
        "run_id":manifest["run_id"],"service_name":manifest["service_name"],
        "policy_version":manifest["policy_version"],"code_release_id":manifest["code_release_id"],
        "source_hashes":manifest["source_hashes"],
        "source_manifest_sha256":source_sha,"run_manifest_sha256":manifest["run_manifest_sha256"],
    }
    candidate.update(assign_family_oos_candidate(candidate,{protocol["preregistration_id"]:protocol}))
    baseline=build_matched_baseline_event(
        candidate_event_id=candidate_id,family_id="indicator_strategy",
        family_version="hes-indicator-strategy-family-v1.0.0",
        strategy_variant_id="trend_confirmation",candidate_time=candidate_time,
        baseline_net_R=0.0,baseline_source_sha256=NO_TRADE_BASELINE_SOURCE_SHA256,
        baseline_observed_at=observed,
    )
    baseline["evaluation_horizon_minutes"] = 0
    baseline["evaluation_end_at"] = datetime.fromtimestamp(candidate_time+60,timezone.utc).isoformat()
    baseline["baseline_observed_at"] = baseline["evaluation_end_at"]
    baseline.pop("baseline_evidence_sha256", None)
    baseline["baseline_evidence_sha256"] = hashlib.sha256(
        json.dumps(baseline,sort_keys=True,separators=(",",":"),ensure_ascii=True,allow_nan=False).encode("utf-8")
    ).hexdigest()
    candidate.update(assign_family_oos_candidate(
        candidate,{protocol["preregistration_id"]:protocol},{candidate_id:baseline}
    ))
    candidate["source_record_sha256"]=_indicator_row_sha(candidate)
    outcome={
        "schema":"hes_indicator_strategy_forward_outcome_v1",
        "event_id":"outcome-"+candidate_id,"candidate_event_id":candidate_id,
        "family_id":"indicator_strategy","family_version":"hes-indicator-strategy-family-v1.0.0",
        "strategy_variant_id":"trend_confirmation","direction":"LONG",
        "candidate_time":candidate_time,"observed_candidate_at":observed,
        "observed_at":baseline["evaluation_end_at"],
        "input_sha256_by_timeframe":candidate["input_sha256_by_timeframe"],
        "entry_candle_open_time":candidate_time,"exit_candle_close_time":candidate_time+60,
        "entry_1m_candle_sha256":entry_bar_sha,"exit_1m_candle_sha256":entry_bar_sha,
        "one_minute_path_sha256":entry_bar_sha,"one_minute_candle_count":1,
        "path_provenance_status":"VERIFIED_CHAIN_V1","hold_minutes":0,
        "max_hold_minutes":1440,"entry":100.0,"stop_loss":99.0,"take_profit":103.0,
        "exit_price":103.0,
        "cost_assumption_round_trip_bps":20,
        "economics_status":"ASSUMPTION_BASED_SPOT_REFERENCE",
        "outcome":"TAKE_PROFIT","outcome_semantics":"INDICATOR_1M_BAR_OHLC_RESEARCH_PROXY_NOT_PAPER_FILL",
        "research_only":True,"performance_eligible":False,"paper_fill_confirmed":False,
        "training_label_eligible":False,"costs_verified":True,"short_economics_validated":False,
        "decision_authority":False,"execution_enabled":False,"orders_placed":False,
        "run_id":manifest["run_id"],"service_name":manifest["service_name"],
        "policy_version":manifest["policy_version"],"code_release_id":manifest["code_release_id"],
        "source_hashes":manifest["source_hashes"],
        "source_manifest_sha256":source_sha,"run_manifest_sha256":manifest["run_manifest_sha256"],
        "candidate_source_sha256":candidate["source_record_sha256"],
    }
    for key in (
        "preregistration_id","preregistration_sha256","hypothesis_id","multiple_testing_family",
        "sample_role","independent_oos","chronological_purged","preregistered","hypothesis_status",
        "oos_assignment_status","baseline_evidence_status","baseline_match_id","baseline_observed_at",
        "baseline_net_R","baseline_source_sha256","baseline_policy_id","baseline_evidence_sha256",
    ):
        outcome[key]=candidate[key]
    outcome["source_record_sha256"]=_indicator_row_sha(outcome)
    decisions=base/"indicator_strategy_forward_paper_journal_v1.jsonl"
    outcomes=base/"indicator_strategy_forward_paper_outcomes_v1.jsonl"
    decisions.write_text(json.dumps(candidate,sort_keys=True)+ "\n")
    outcomes.write_text(json.dumps(outcome,sort_keys=True)+ "\n")
    (base/"strategy_family_oos_preregistrations_v1.jsonl").write_text(json.dumps(protocol,sort_keys=True)+ "\n")
    (base/"strategy_family_matched_baseline_v1.jsonl").write_text(json.dumps(baseline,sort_keys=True)+ "\n")
    (base/"strategy_policy_v2_run_manifests_v2.jsonl").write_text(json.dumps(manifest,sort_keys=True)+ "\n")

    result=run_competition_cycle(tmp_path)
    family=result["family_evidence_audit"]["families"]["indicator_strategy"]
    assert family["validated_shadow_oos_observation_count"]==1
    assert family["variants"]["trend_confirmation"]["validated_shadow_oos_observation_count"]==1
    assert family["economics_ready_oos_observation_count"] == 0
    assert family["cost_verification_status"] == "NOT_AVAILABLE"
    assert "INDICATOR_COST_MODEL_OR_SHORT_ECONOMICS_NOT_VERIFIED" in family["blockers"]
    assert family["performance_eligible_outcome_count"]==0
    assert family["shadow_oos_status"]=="OBSERVATION_ONLY_NOT_PERFORMANCE_ELIGIBLE"
    assert "INDICATOR_SHADOW_LANE_CANNOT_SATISFY_PAPER_PERFORMANCE_GATE" in family["blockers"]
    assert any(item.startswith("indicator_strategy:") for item in result["family_evidence_audit"]["blockers"])
    assert result["family_evidence_audit"]["eligible_outcomes"]==0
    assert result["hypotheses_tested"]==0
    assert result["safety"]["execution_enabled"] is False
    assert result["safety"]["policy_mutation_enabled"] is False

    # A self-consistent outcome hash cannot hide a semantically broken 1m path chain.
    outcome["one_minute_path_sha256"]="9"*64
    outcome["source_record_sha256"]=_indicator_row_sha(outcome)
    outcomes.write_text(json.dumps(outcome,sort_keys=True)+"\n")
    tampered=run_competition_cycle(tmp_path)
    tampered_family=tampered["family_evidence_audit"]["families"]["indicator_strategy"]
    assert tampered_family["validated_shadow_oos_observation_count"]==0
    assert tampered_family["rejection_reason_counts"]["INDICATOR_OUTCOME_1M_PATH_PROVENANCE_INVALID"]==1

    # Restore the outcome digest, then tamper with the raw 1m source itself.
    outcome["one_minute_path_sha256"]=entry_bar_sha
    outcome["source_record_sha256"]=_indicator_row_sha(outcome)
    outcomes.write_text(json.dumps(outcome,sort_keys=True)+"\n")
    raw_entry_bar["high"]=102.5
    raw_entry_bar["close"]=102.0
    raw_entry_bar["quote_volume"]=102.0
    (base/"global_market_candles_1m_v1.jsonl").write_text(json.dumps(raw_entry_bar,sort_keys=True)+"\n")
    source_tampered=run_competition_cycle(tmp_path)
    source_family=source_tampered["family_evidence_audit"]["families"]["indicator_strategy"]
    assert source_family["validated_shadow_oos_observation_count"]==0
    assert source_family["rejection_reason_counts"]["INDICATOR_1M_RAW_PATH_HASH_MISMATCH"]==1
    assert source_family["rejection_reason_counts"]["INDICATOR_1M_REPLAY_DID_NOT_RESOLVE"]==1


def test_mother_family_projection_requires_exact_witnessed_source_event():
    selected = {
        "event_id": "family-paper:source-proof-001",
        "candidate_observed_at": 1_700_000_000,
        "parent_family_id": "trend_breakout",
        "variant_id": "trend_confirmation",
        "direction": "SHORT",
        "reference_price": 100.0,
        "stop_loss": 110.0,
        "take_profit": 70.0,
        "rr": 3.0,
        "entry_semantics": "CLOSED_15M_REFERENCE_NOT_EXECUTION_FILL",
        "strategy_family_route": {"family_id": "trend_breakout", "family_version": "hes-btcusdt-mtf-confirmed-breakout-v2.0.0"},
    }
    mother_event = {
        "schema": "hes_mother_decision_journal_event_v1",
        "event_id": "hes-mother:source-proof-001",
        "witness_verified": True,
        "execution_enabled": False,
        "orders_placed": False,
        "outcomes_inferred": False,
        "source_hashes": {
            "mother_audit_sha256": "a" * 64,
            "mother_snapshot_sha256": "b" * 64,
            "mother_trace_id": "c" * 64,
        },
        "gate_evidence": {"strategy_family_paper_lane": {"selected_candidate": selected}},
    }
    candidate = {
        "attribution_source": "MOTHER_FAMILY_PAPER_SHADOW",
        "mother_event_id": mother_event["event_id"],
        "mother_event_sha256": canonical_sha256(mother_event),
        "mother_source_hashes": mother_event["source_hashes"],
        "candidate_event_id": selected["event_id"],
        "candidate_time": selected["candidate_observed_at"],
        "strategy_family_id": selected["parent_family_id"],
        "family_id": selected["parent_family_id"],
        "family_version": selected["strategy_family_route"]["family_version"],
        "strategy_variant_id": selected["variant_id"],
        "direction": selected["direction"],
        "entry": selected["reference_price"],
        "stop_loss": selected["stop_loss"],
        "take_profit": selected["take_profit"],
        "rr": selected["rr"],
        "entry_semantics": selected["entry_semantics"],
    }
    assert runtime._mother_projection_source_error(
        candidate, {mother_event["event_id"]: mother_event},
    ) is None
    tampered = dict(mother_event)
    tampered["decision"] = "LONG"
    assert runtime._mother_projection_source_error(
        candidate, {mother_event["event_id"]: tampered},
    ) == "MOTHER_SOURCE_EVENT_PROVENANCE_INVALID"
    wrong_variant = dict(candidate)
    wrong_variant["strategy_variant_id"] = "momentum_breakout"
    assert runtime._mother_projection_source_error(
        wrong_variant, {mother_event["event_id"]: mother_event},
    ) == "MOTHER_SOURCE_EVENT_PROVENANCE_INVALID"
    assert runtime._mother_projection_source_error(candidate, {}) == "MOTHER_SOURCE_EVENT_MISSING"
