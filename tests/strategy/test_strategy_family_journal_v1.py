import json
from datetime import datetime, timezone

import pytest

from forward.strategy_family_journal_v1 import (
    FAMILY_FILES,
    _no_trade_counterfactual_result,
    sync_strategy_family_result_journals,
)
from forward.strategy_family_oos_preregistration_v1 import (
    NO_TRADE_BASELINE_POLICY_ID,
    NO_TRADE_BASELINE_SOURCE_SHA256,
    append_matched_baseline_event,
    build_matched_baseline_event,
)
from forward.strategy_family_router_v1 import route_strategy_family
from forward.strategy_family_context_v1 import build_strategy_family_context
from forward.strategy_entry_context_v1 import build_entry_context


def _candidate(candidate_id, family_regime=None):
    payload = {
        "candidate_event_id": candidate_id,
        "event_id": candidate_id,
        "observed_at": "2026-11-08T08:00:00+00:00",
        "candidate_time": 1_794_123_600,
        "source": "gateio_public_spot",
        "symbol": "BTC_USDT",
        "direction": "LONG",
        "entry": 100.0,
        "stop_loss": 99.0,
        "take_profit": 103.0,
        "rr": 3.0,
        "final_gate_decision": "NO_TRADE",
        "preapproval_paper_eligible": True,
        "execution_enabled": False,
        "orders_placed": False,
    }
    if family_regime is not None:
        route = route_strategy_family(
            source="gateio_public_spot",
            symbol="BTC_USDT",
            timeframe="15m",
            regime=family_regime,
        ).as_dict()
        payload["gate_evidence"] = {
            "strategy_family_route": route,
            "structure": {"status": "OBSERVED", "regime": family_regime},
        }
        direction = "SHORT" if family_regime == "DOWNTREND" else "LONG"
        payload["direction"] = direction
        observed = datetime.fromisoformat(payload["observed_at"])
        context = build_strategy_family_context(
            source="gateio_public_spot",
            symbol="BTC_USDT",
            timeframe="15m",
            regime=family_regime,
            direction=direction,
            observed_at=observed,
            candidate={
                "direction": direction,
                "observed_at": payload["observed_at"],
                "symbol": "BTC_USDT",
                "timeframe": "15m",
                "regime": family_regime,
            },
            gate_evidence=payload["gate_evidence"],
        )
        payload["strategy_family_context"] = context
        payload["strategy_family_id"] = context["family_id"]
        payload["strategy_family_version"] = context["family_version"]
        payload["strategy_family_activation_state"] = context["family_activation_state"]
    return payload


def _outcome(event_id, candidate_id, outcome):
    return {
        "event_id": event_id,
        "candidate_event_id": candidate_id,
        "resolved_at": "2026-11-08T09:00:00+00:00",
        "candidate_time": 1_794_123_600,
        "direction": "LONG",
        "entry": 100.0,
        "stop_loss": 99.0,
        "take_profit": 103.0,
        "outcome": outcome,
        "reason": "TEST_FIXTURE",
        "performance_eligible": False,
        "paper_fill_confirmed": True,
        "preapproval_paper_eligible": True,
        "execution_enabled": False,
        "orders_placed": False,
    }


def _write(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def _read(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]




def test_no_trade_counterfactual_distinguishes_avoided_losses_and_missed_profits():
    candidate_id = "candidate-no-trade-baseline"
    candidate_time = 1_794_123_600
    baseline = build_matched_baseline_event(
        candidate_event_id=candidate_id,
        family_id="trend_breakout",
        family_version="trend-breakout-v2",
        candidate_time=candidate_time,
        baseline_net_R=0.0,
        baseline_source_sha256=NO_TRADE_BASELINE_SOURCE_SHA256,
        baseline_observed_at=datetime.fromtimestamp(candidate_time, tz=timezone.utc).isoformat(),
        strategy_variant_id="trend_confirmation",
    )
    candidate = {
        "event_id": candidate_id,
        "candidate_event_id": candidate_id,
        "candidate_time": candidate_time,
        "strategy_family_id": "trend_breakout",
        "strategy_family_version": "trend-breakout-v2",
        "strategy_variant_id": "trend_confirmation",
        "baseline_evidence_status": "MATCHED",
        "baseline_match_id": baseline["baseline_match_id"],
        "baseline_observed_at": baseline["baseline_observed_at"],
        "baseline_policy_id": NO_TRADE_BASELINE_POLICY_ID,
        "baseline_source_sha256": NO_TRADE_BASELINE_SOURCE_SHA256,
        "baseline_net_R": 0.0,
        "baseline_evidence_sha256": baseline["baseline_evidence_sha256"],
    }
    loss = {
        "paper_fill_confirmed": True,
        "performance_eligible": True,
        "costs_verified": True,
        "net_R": -1.25,
        "baseline_evidence_status": "MATCHED",
        "baseline_match_id": baseline["baseline_match_id"],
        "baseline_observed_at": baseline["baseline_observed_at"],
        "baseline_policy_id": NO_TRADE_BASELINE_POLICY_ID,
        "baseline_source_sha256": NO_TRADE_BASELINE_SOURCE_SHA256,
        "baseline_net_R": 0.0,
        "baseline_evidence_sha256": baseline["baseline_evidence_sha256"],
    }
    profit = {**loss, "net_R": 2.0}
    # Even forged caller flags/hashes cannot promote unverified economics.
    assert _no_trade_counterfactual_result(loss, candidate, baseline) == {
        "status": "NOT_ECONOMICALLY_VERIFIED", "delta_R": None,
    }
    assert _no_trade_counterfactual_result(profit, candidate, baseline) == {
        "status": "NOT_ECONOMICALLY_VERIFIED", "delta_R": None,
    }
    assert _no_trade_counterfactual_result(
        {**loss, "costs_verified": False}, candidate, baseline,
    )["status"] == "NOT_ECONOMICALLY_VERIFIED"
    assert _no_trade_counterfactual_result(
        loss, {**candidate, "baseline_evidence_sha256": "invalid"}, baseline,
    )["status"] == "BASELINE_NOT_MATCHED"


def test_family_journal_reports_no_trade_counterfactual_counts(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    outcomes = tmp_path / "outcomes.jsonl"
    baseline_path = tmp_path / "strategy_family_matched_baseline_v1.jsonl"
    trend = _candidate("trend-no-trade-loss", "UPTREND")
    trend["strategy_variant_id"] = "trend_confirmation"
    range_candidate = _candidate("range-no-trade-profit", "RANGE")
    baseline_events = []
    for candidate in (trend, range_candidate):
        family_id = candidate["strategy_family_id"]
        family_version = candidate["strategy_family_version"]
        baseline = build_matched_baseline_event(
            candidate_event_id=candidate["candidate_event_id"],
            family_id=family_id,
            family_version=family_version,
            candidate_time=candidate["candidate_time"],
            baseline_net_R=0.0,
            baseline_source_sha256=NO_TRADE_BASELINE_SOURCE_SHA256,
            baseline_observed_at=datetime.fromtimestamp(
                candidate["candidate_time"], tz=timezone.utc
            ).isoformat(),
            strategy_variant_id=candidate.get("strategy_variant_id"),
        )
        baseline_events.append(baseline)
        candidate.update({
            "baseline_evidence_status": "MATCHED",
            "baseline_match_id": baseline["baseline_match_id"],
            "baseline_observed_at": baseline["baseline_observed_at"],
            "baseline_net_R": baseline["baseline_net_R"],
            "baseline_source_sha256": baseline["baseline_source_sha256"],
            "baseline_policy_id": baseline["baseline_policy_id"],
            "baseline_evidence_sha256": baseline["baseline_evidence_sha256"],
        })
    _write(candidates, [trend, range_candidate])
    loss = _outcome("trend-loss-outcome", "trend-no-trade-loss", "losses")
    profit = _outcome("range-profit-outcome", "range-no-trade-profit", "wins")
    for row, net_r, baseline in (
        (loss, -1.0, baseline_events[0]),
        (profit, 1.5, baseline_events[1]),
    ):
        row.update({
            "performance_eligible": True,
            "paper_fill_confirmed": True,
            "costs_verified": True,
            "net_R": net_r,
            "baseline_evidence_status": "MATCHED",
            "baseline_match_id": baseline["baseline_match_id"],
            "baseline_observed_at": baseline["baseline_observed_at"],
            "baseline_policy_id": baseline["baseline_policy_id"],
            "baseline_source_sha256": baseline["baseline_source_sha256"],
            "baseline_net_R": baseline["baseline_net_R"],
            "baseline_evidence_sha256": baseline["baseline_evidence_sha256"],
        })
    _write(outcomes, [loss, profit])
    for baseline in baseline_events:
        append_matched_baseline_event(baseline_path, baseline)
    report = sync_strategy_family_result_journals(
        candidates_path=candidates,
        outcomes_path=outcomes,
        output_dir=tmp_path / "family-results",
        baseline_events_path=baseline_path,
    )
    trend_summary = report["families"]["trend_breakout"]
    range_summary = report["families"]["range_mean_reversion"]
    # These fixtures deliberately contain forged VERIFIED booleans/hashes.
    # Until independent cost verification exists, none may count as verified.
    assert trend_summary["losses_avoided_by_no_trade"] == 0
    assert trend_summary["profits_missed_by_no_trade"] == 0
    assert range_summary["losses_avoided_by_no_trade"] == 0
    assert range_summary["profits_missed_by_no_trade"] == 0
    assert trend_summary["verified_no_trade_counterfactual_count"] == 0
    assert range_summary["verified_no_trade_counterfactual_count"] == 0


def test_trend_and_range_results_are_projected_to_separate_idempotent_journals(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    outcomes = tmp_path / "outcomes.jsonl"
    _write(candidates, [
        _candidate("trend-candidate", "UPTREND"),
        _candidate("range-candidate", "RANGE"),
        _candidate("legacy-candidate"),
    ])
    _write(outcomes, [
        _outcome("trend-outcome", "trend-candidate", "losses"),
        _outcome("range-outcome", "range-candidate", "wins"),
        _outcome("legacy-outcome", "legacy-candidate", "wins"),
        _outcome("unmatched-outcome", "missing-candidate", "wins"),
    ])

    first = sync_strategy_family_result_journals(
        candidates_path=candidates,
        outcomes_path=outcomes,
        output_dir=tmp_path / "family-results",
    )
    trend_path = tmp_path / "family-results" / FAMILY_FILES["trend_breakout"]
    range_path = tmp_path / "family-results" / FAMILY_FILES["range_mean_reversion"]
    trend_rows, range_rows = _read(trend_path), _read(range_path)

    assert [row["event_type"] for row in trend_rows] == ["PAPER_CANDIDATE", "PAPER_OUTCOME"]
    assert [row["event_type"] for row in range_rows] == ["PAPER_CANDIDATE", "PAPER_OUTCOME"]
    assert {row["family_id"] for row in trend_rows} == {"trend_breakout"}
    assert {row["family_id"] for row in range_rows} == {"range_mean_reversion"}
    assert trend_rows[1]["outcome"] == "losses"
    assert range_rows[1]["outcome"] == "wins"
    # Historical rows without explicit evidence stay unqualified; projection never infers it.
    assert trend_rows[1]["costs_verified"] is None
    assert trend_rows[1]["fee_schedule_sha256"] is None
    assert trend_rows[1]["slippage_evidence_sha256"] is None
    assert trend_rows[1]["preregistered"] is None
    assert trend_rows[1]["sample_role"] is None
    assert len(trend_rows[1]["candidate_source_sha256"]) == 64
    assert len(range_rows[1]["source_record_sha256"]) == 64
    assert all(row["execution_enabled"] is False and row["orders_placed"] is False
               for row in trend_rows + range_rows)
    assert first["unattributed_candidate_count"] == 1
    assert first["unattributed_outcome_count"] == 1
    assert first["unmatched_outcome_count"] == 1
    assert first["families"]["trend_breakout"]["performance_eligible_resolved"] == 0
    assert first["families"]["range_mean_reversion"]["performance_eligible_resolved"] == 0

    second = sync_strategy_family_result_journals(
        candidates_path=candidates,
        outcomes_path=outcomes,
        output_dir=tmp_path / "family-results",
    )
    assert second["new_records_appended"] == {"trend_breakout": 0, "range_mean_reversion": 0}
    assert len(_read(trend_path)) == 2
    assert len(_read(range_path)) == 2


def test_family_journal_rejects_profile_version_mismatch(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    candidate = _candidate("trend-candidate", "UPTREND")
    candidate["gate_evidence"]["strategy_family_route"]["family_version"] = "unverified-version"
    _write(candidates, [candidate])
    _write(tmp_path / "outcomes.jsonl", [])

    with pytest.raises(ValueError, match="ROUTE_IDENTITY_MISMATCH"):
        sync_strategy_family_result_journals(
            candidates_path=candidates,
            outcomes_path=tmp_path / "outcomes.jsonl",
            output_dir=tmp_path / "family-results",
        )


def test_family_journal_rejects_non_paper_candidate_or_outcome(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    candidate = _candidate("trend-candidate", "UPTREND")
    candidate["execution_enabled"] = True
    _write(candidates, [candidate])
    _write(tmp_path / "outcomes.jsonl", [])

    with pytest.raises(ValueError, match="CANDIDATE_NOT_PAPER_ONLY"):
        sync_strategy_family_result_journals(
            candidates_path=candidates,
            outcomes_path=tmp_path / "outcomes.jsonl",
            output_dir=tmp_path / "family-results",
        )


def test_family_journal_rejects_mutated_canonical_source_event(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    outcomes = tmp_path / "outcomes.jsonl"
    candidate = _candidate("trend-candidate", "UPTREND")
    _write(candidates, [candidate])
    _write(outcomes, [_outcome("trend-outcome", "trend-candidate", "losses")])
    output = tmp_path / "family-results"
    sync_strategy_family_result_journals(
        candidates_path=candidates, outcomes_path=outcomes, output_dir=output
    )
    candidate["entry"] = 101.0
    _write(candidates, [candidate])
    with pytest.raises(ValueError, match="SOURCE_EVENT_MUTATED"):
        sync_strategy_family_result_journals(
            candidates_path=candidates, outcomes_path=outcomes, output_dir=output
        )


def test_family_journal_rejects_conflicting_top_level_and_route_family_identity(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    candidate = _candidate("trend-candidate", "UPTREND")
    candidate["strategy_family_id"] = "trend_breakout"
    candidate["gate_evidence"]["strategy_family_route"]["family_id"] = "range_mean_reversion"
    _write(candidates, [candidate])
    _write(tmp_path / "outcomes.jsonl", [])

    with pytest.raises(ValueError, match="ROUTE_IDENTITY_MISMATCH"):
        sync_strategy_family_result_journals(
            candidates_path=candidates,
            outcomes_path=tmp_path / "outcomes.jsonl",
            output_dir=tmp_path / "family-results",
        )


def test_legacy_range_route_version_is_accepted_and_preserved(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    outcomes = tmp_path / "outcomes.jsonl"
    candidate = _candidate("family-paper:legacy-range-candidate", "RANGE")
    candidate["family_candidate_origin"] = "MOTHER_STRATEGY_FAMILY_PAPER_LANE"
    route = candidate["gate_evidence"]["strategy_family_route"]
    route["paper_candidate_generation_authorized"] = True
    route["router_version"] = "hes-strategy-family-router-v1.0.0"
    route["family_version"] = "hes-range-mean-reversion-research-v1.1"
    candidate["strategy_family_id"] = "range_mean_reversion"
    candidate["strategy_family_version"] = "hes-range-mean-reversion-research-v1.1"
    candidate["strategy_family_activation_state"] = "RESEARCH_ONLY_NOT_ACTIVE"
    outcome = _outcome("legacy-range-outcome", "family-paper:legacy-range-candidate", "wins")
    outcome["strategy_family_id"] = "range_mean_reversion"
    outcome["strategy_family_version"] = "hes-range-mean-reversion-research-v1.1"
    outcome["strategy_family_activation_state"] = "RESEARCH_ONLY_NOT_ACTIVE"
    _write(candidates, [candidate])
    _write(outcomes, [outcome])

    output = tmp_path / "family-results"
    first = sync_strategy_family_result_journals(
        candidates_path=candidates, outcomes_path=outcomes, output_dir=output
    )
    rows = _read(output / FAMILY_FILES["range_mean_reversion"])
    assert [row["event_type"] for row in rows] == ["PAPER_CANDIDATE", "PAPER_OUTCOME"]
    assert {row["family_version"] for row in rows} == {"hes-range-mean-reversion-v2.0.0-research"}
    assert {row["source_family_version"] for row in rows} == {"hes-range-mean-reversion-research-v1.1"}
    assert {row["source_router_version"] for row in rows} == {"hes-strategy-family-router-v1.0.0"}
    assert all(row["execution_enabled"] is False and row["orders_placed"] is False for row in rows)
    assert first["families"]["range_mean_reversion"]["candidate_count"] == 1
    assert first["families"]["range_mean_reversion"]["outcome_count"] == 1

    second = sync_strategy_family_result_journals(
        candidates_path=candidates, outcomes_path=outcomes, output_dir=output
    )
    assert second["new_records_appended"]["range_mean_reversion"] == 0
    assert len(_read(output / FAMILY_FILES["range_mean_reversion"])) == 2


def test_legacy_range_route_alias_rejects_unrecognized_router_version(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    candidate = _candidate("legacy-range-candidate", "RANGE")
    route = candidate["gate_evidence"]["strategy_family_route"]
    route["router_version"] = "unrecognized-router"
    route["family_version"] = "hes-range-mean-reversion-research-v1.1"
    candidate["strategy_family_id"] = "range_mean_reversion"
    candidate["strategy_family_version"] = "hes-range-mean-reversion-research-v1.1"
    _write(candidates, [candidate])
    _write(tmp_path / "outcomes.jsonl", [])

    with pytest.raises(ValueError, match="ROUTE_IDENTITY_MISMATCH"):
        sync_strategy_family_result_journals(
            candidates_path=candidates,
            outcomes_path=tmp_path / "outcomes.jsonl",
            output_dir=tmp_path / "family-results",
        )


def test_existing_legacy_range_journal_rows_replay_without_rewrite(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    outcomes = tmp_path / "outcomes.jsonl"
    candidate = _candidate("family-paper:legacy-range-candidate", "RANGE")
    candidate["family_candidate_origin"] = "MOTHER_STRATEGY_FAMILY_PAPER_LANE"
    route = candidate["gate_evidence"]["strategy_family_route"]
    route["paper_candidate_generation_authorized"] = True
    route["router_version"] = "hes-strategy-family-router-v1.0.0"
    route["family_version"] = "hes-range-mean-reversion-research-v1.1"
    candidate["strategy_family_id"] = "range_mean_reversion"
    candidate["strategy_family_version"] = "hes-range-mean-reversion-research-v1.1"
    candidate["strategy_family_activation_state"] = "RESEARCH_ONLY_NOT_ACTIVE"
    outcome = _outcome("legacy-range-outcome", "family-paper:legacy-range-candidate", "wins")
    outcome["strategy_family_id"] = "range_mean_reversion"
    outcome["strategy_family_version"] = "hes-range-mean-reversion-research-v1.1"
    outcome["strategy_family_activation_state"] = "RESEARCH_ONLY_NOT_ACTIVE"
    _write(candidates, [candidate])
    _write(outcomes, [outcome])

    output = tmp_path / "family-results"
    sync_strategy_family_result_journals(
        candidates_path=candidates, outcomes_path=outcomes, output_dir=output
    )
    path = output / FAMILY_FILES["range_mean_reversion"]
    rows = _read(path)
    for row in rows:
        row["family_version"] = "hes-range-mean-reversion-research-v1.1"
        row.pop("source_family_version", None)
        row.pop("source_router_version", None)
    _write(path, rows)

    replay = sync_strategy_family_result_journals(
        candidates_path=candidates, outcomes_path=outcomes, output_dir=output
    )
    assert replay["new_records_appended"]["range_mean_reversion"] == 0
    assert len(_read(path)) == 2
    assert {row["family_version"] for row in _read(path)} == {
        "hes-range-mean-reversion-research-v1.1"
    }


def test_route_only_no_trade_is_not_attributed_as_a_family_candidate(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    outcomes = tmp_path / "outcomes.jsonl"
    route_only = _candidate("route-only-range", "RANGE")
    route_only.pop("strategy_family_context")
    route_only.pop("strategy_family_id")
    route_only.pop("strategy_family_version")
    route_only.pop("strategy_family_activation_state")
    route_only["preapproval_paper_eligible"] = False
    _write(candidates, [route_only])
    _write(outcomes, [_outcome("route-only-outcome", "route-only-range", "losses")])

    result = sync_strategy_family_result_journals(
        candidates_path=candidates,
        outcomes_path=outcomes,
        output_dir=tmp_path / "family-results",
    )
    family = result["families"]["range_mean_reversion"]
    assert family["candidate_count"] == 0
    assert family["outcome_count"] == 0
    assert family["journal_candidate_event_count"] == 0
    assert family["journal_outcome_event_count"] == 0
    assert result["unattributed_candidate_count"] == 1
    assert result["unattributed_outcome_count"] == 1
    assert not (tmp_path / "family-results" / FAMILY_FILES["range_mean_reversion"]).exists()


def test_explicit_mother_family_paper_projection_is_attributed_without_precision_context(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    outcomes = tmp_path / "outcomes.jsonl"
    candidate = _candidate("family-paper:mother-trend-001", "UPTREND")
    candidate.pop("strategy_family_context")
    candidate["family_candidate_origin"] = "MOTHER_STRATEGY_FAMILY_PAPER_LANE"
    candidate["strategy_variant_id"] = "trend_confirmation"
    candidate["mother_event_id"] = "hes-mother:variant-test"
    candidate["mother_event_sha256"] = "a" * 64
    candidate["mother_source_hashes"] = {"mother_audit_sha256": "b" * 64}
    candidate["run_id"] = "run-mother-projector-test"
    candidate["code_release_id"] = "c" * 40
    candidate["run_manifest_sha256"] = "d" * 64
    candidate["source_manifest_sha256"] = "e" * 64
    candidate["source_hashes"] = {"strategy_source_sha256": "f" * 64}
    candidate["baseline_policy_id"] = "HES_NO_TRADE_ZERO_R_V1"
    candidate["gate_evidence"]["strategy_family_route"]["paper_candidate_generation_authorized"] = True
    _write(candidates, [candidate])
    _write(outcomes, [_outcome("mother-trend-outcome", candidate["candidate_event_id"], "losses")])

    result = sync_strategy_family_result_journals(
        candidates_path=candidates,
        outcomes_path=outcomes,
        output_dir=tmp_path / "family-results",
    )
    family = result["families"]["trend_breakout"]
    assert family["candidate_count"] == 1
    assert family["outcome_count"] == 1
    rows = _read(tmp_path / "family-results" / FAMILY_FILES["trend_breakout"])
    assert rows[0]["attribution_source"] == "MOTHER_FAMILY_PAPER_SHADOW"
    assert rows[0]["strategy_variant_id"] == "trend_confirmation"
    assert rows[0]["mother_event_id"] == "hes-mother:variant-test"
    assert rows[0]["mother_event_sha256"] == "a" * 64
    assert rows[0]["mother_source_hashes"] == {"mother_audit_sha256": "b" * 64}
    assert rows[0]["run_id"] == "run-mother-projector-test"
    assert rows[0]["run_manifest_sha256"] == "d" * 64
    assert rows[0]["baseline_policy_id"] == "HES_NO_TRADE_ZERO_R_V1"
    assert rows[1]["baseline_policy_id"] == "HES_NO_TRADE_ZERO_R_V1"


def test_canonical_preapproval_setup_requires_immutable_15m_context(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    outcomes = tmp_path / "outcomes.jsonl"
    candidate_time = 1_794_123_600
    route = route_strategy_family(
        source="gateio_public_spot", symbol="BTC_USDT", timeframe="15m", regime="UPTREND"
    ).as_dict()
    gate = {
        "strategy_family_route": route,
        "structure": {"status": "OBSERVED", "regime": "UPTREND"},
        "confirmation": {"state": "CONFIRMED_LONG"},
        "risk": {"state": "RISK_APPROVED"},
        "strategy_run_provenance": {
            "run_id": "HESV2-TEST-RUN",
            "service_name": "test-paper-evaluator",
            "code_release_id": "test-release",
            "run_manifest_sha256": "a" * 64,
        },
    }
    context = build_entry_context(
        source="gateio_public_spot",
        symbol="BTC_USDT",
        candidate_time=candidate_time,
        policy_version="test-policy-v1",
        direction="LONG",
        entry=100.0,
        stop=99.0,
        target=103.0,
        gate_evidence=gate,
    )
    gate["entry_context"] = context
    candidate_id = f"hes-v2-candidate-BTC_USDT-15m-{candidate_time}"
    candidate = {
        "schema": "hes_strategy_policy_v2_paper_candidate",
        "event_id": candidate_id,
        "candidate_event_id": candidate_id,
        "candidate_time": candidate_time,
        "observed_at": "2026-11-08T08:00:00+00:00",
        "evaluation_mode": "PREAPPROVAL_PAPER_ONLY",
        "preapproval_paper_eligible": True,
        "entry_context": context,
        "gate_evidence": gate,
        "source": "gateio_public_spot",
        "symbol": "BTC_USDT",
        "direction": "LONG",
        "entry": 100.0,
        "stop_loss": 99.0,
        "take_profit": 103.0,
        "strategy_family_id": route["family_id"],
        "strategy_family_version": route["family_version"],
        "strategy_family_activation_state": route["activation_state"],
        "final_gate_decision": "NO_TRADE",
        "execution_enabled": False,
        "orders_placed": False,
    }
    outcome = _outcome("canonical-preapproval-outcome", candidate_id, "losses")
    outcome["preapproval_paper_eligible"] = True
    _write(candidates, [candidate])
    _write(outcomes, [outcome])

    result = sync_strategy_family_result_journals(
        candidates_path=candidates,
        outcomes_path=outcomes,
        output_dir=tmp_path / "family-results",
    )
    family = result["families"]["trend_breakout"]
    assert family["candidate_count"] == 1
    assert family["outcome_count"] == 1
    assert family["preapproval_paper_eligible_outcomes"] == 1
    row = _read(tmp_path / "family-results" / FAMILY_FILES["trend_breakout"])[0]
    assert row["attribution_source"] == "CANONICAL_PREAPPROVAL_15M_SETUP"


def test_unprovenanced_legacy_family_paper_projection_is_not_attributed(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    outcomes = tmp_path / "outcomes.jsonl"
    candidate = _candidate("family-paper:legacy-unprovenanced-001", "UPTREND")
    candidate.pop("strategy_family_context")
    candidate.pop("family_candidate_origin", None)
    candidate["entry_context"] = {
        "entry_semantics": "legacy_compact_projection",
        "fill_model": "unknown",
        "precision_entry_1m_feed_ready": True,
    }
    _write(candidates, [candidate])
    _write(outcomes, [
        _outcome("legacy-unprovenanced-outcome", candidate["candidate_event_id"], "losses")
    ])

    result = sync_strategy_family_result_journals(
        candidates_path=candidates,
        outcomes_path=outcomes,
        output_dir=tmp_path / "family-results",
    )

    assert result["unattributed_candidate_count"] == 1
    assert result["unattributed_outcome_count"] == 1
    assert result["unmatched_outcome_count"] == 0
    assert result["families"]["trend_breakout"]["candidate_count"] == 0
    assert result["families"]["trend_breakout"]["outcome_count"] == 0
    assert not (tmp_path / "family-results" / FAMILY_FILES["trend_breakout"]).exists()


def test_shadow_candidates_and_unconfirmed_outcomes_never_enter_paper_journal(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    outcomes = tmp_path / "outcomes.jsonl"
    candidate = _candidate("shadow-candidate", "UPTREND")
    candidate["preapproval_paper_eligible"] = False
    outcome = _outcome("shadow-outcome", "shadow-candidate", "losses")
    outcome["paper_fill_confirmed"] = False
    outcome["performance_eligible"] = True
    _write(candidates, [candidate])
    _write(outcomes, [outcome])

    output = tmp_path / "family-results"
    first = sync_strategy_family_result_journals(
        candidates_path=candidates, outcomes_path=outcomes, output_dir=output
    )
    rows = _read(output / FAMILY_FILES["trend_breakout"])
    assert [row["event_type"] for row in rows] == ["SHADOW_CANDIDATE", "SHADOW_OUTCOME"]
    assert rows[1]["paper_fill_confirmed"] is False
    assert rows[1]["performance_eligible"] is False
    family = first["families"]["trend_breakout"]
    assert family["candidate_count"] == 0
    assert family["shadow_candidate_count"] == 1
    assert family["outcome_count"] == 0
    assert family["shadow_outcome_count"] == 1
    second = sync_strategy_family_result_journals(
        candidates_path=candidates, outcomes_path=outcomes, output_dir=output
    )
    assert second["new_records_appended"]["trend_breakout"] == 0
    assert len(_read(output / FAMILY_FILES["trend_breakout"])) == 2


def test_missing_paper_fill_confirmation_defaults_to_shadow_outcome(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    outcomes = tmp_path / "outcomes.jsonl"
    candidate = _candidate("paper-candidate", "UPTREND")
    outcome = _outcome("unconfirmed-outcome", "paper-candidate", "wins")
    outcome.pop("paper_fill_confirmed")
    _write(candidates, [candidate])
    _write(outcomes, [outcome])
    report = sync_strategy_family_result_journals(
        candidates_path=candidates, outcomes_path=outcomes,
        output_dir=tmp_path / "family-results",
    )
    rows = _read(tmp_path / "family-results" / FAMILY_FILES["trend_breakout"])
    assert rows[-1]["event_type"] == "SHADOW_OUTCOME"
    assert report["families"]["trend_breakout"]["outcome_count"] == 0
    assert report["families"]["trend_breakout"]["shadow_outcome_count"] == 1


def test_outcome_projection_preserves_explicit_cost_and_train_oos_provenance(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    outcomes = tmp_path / "outcomes.jsonl"
    candidate = _candidate("trend-candidate-with-evidence", "UPTREND")
    outcome = _outcome("trend-outcome-with-evidence", "trend-candidate-with-evidence", "wins")
    evidence = {
        "costs_verified": True,
        "fee_schedule_sha256": "a" * 64,
        "slippage_evidence_sha256": "b" * 64,
        "preregistered": True,
        "preregistration_sha256": "c" * 64,
        "source_manifest_sha256": "d" * 64,
        "hypothesis_status": "TESTING",
        "sample_role": "OOS",
        "independent_oos": True,
        "chronological_purged": True,
        "net_R": 0.25,
        "baseline_net_R": 0.10,
        "baseline_source_sha256": "e" * 64,
        "multiple_testing_family": "trend-breakout-family-v1",
        "short_economics_validated": True,
        "provenance_complete": True,
        "unmatched": 0,
        "unscorable": 0,
    }
    outcome.update(evidence)
    _write(candidates, [candidate])
    _write(outcomes, [outcome])
    output = tmp_path / "family-results"
    sync_strategy_family_result_journals(
        candidates_path=candidates,
        outcomes_path=outcomes,
        output_dir=output,
    )
    row = _read(output / FAMILY_FILES["trend_breakout"])[1]
    for key, value in evidence.items():
        assert row[key] == value
