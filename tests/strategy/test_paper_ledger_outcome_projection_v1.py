import hashlib
import json
from datetime import datetime, timezone

import pytest

from forward.paper_ledger_outcome_projection_v1 import (
    PaperOutcomeProjectionError,
    project_closed_paper_positions,
)
from forward.strategy_v2_run_provenance_v1 import (
    SOURCE_PATHS,
    canonical_sha256,
    create_run_manifest,
    source_manifest_sha256,
    validate_run_manifest,
)


WATERMARK = 1_699_999_999
OPEN_EPOCH = 1_700_000_000
RELEASE_ID = "a" * 40


def _iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()


def _candidate(*, candidate_id="candidate-1", side="LONG", candidate_time=OPEN_EPOCH, eligible=True):
    return {
        "schema": "hes_strategy_policy_v2_paper_candidate",
        "event_id": candidate_id,
        "candidate_event_id": candidate_id,
        "candidate_time": candidate_time,
        "observed_at": _iso(candidate_time),
        "policy_version": "test-policy-v1",
        "source": "gateio_public_spot",
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "direction": side,
        "entry": "100",
        "stop_loss": "99" if side == "LONG" else "101",
        "take_profit": "105" if side == "LONG" else "95",
        "preapproval_paper_eligible": eligible,
        "final_gate_decision": "NO_TRADE",
        "strategy_family_id": "trend_breakout",
        "strategy_family_version": "family-v1",
        "strategy_family_activation_state": "CANDIDATE_LOCKED_NOT_ACTIVE",
        "execution_enabled": False,
        "orders_placed": False,
        "run_id": "run-test",
        "code_release_id": "release-test",
        "run_manifest_sha256": "c" * 64,
        "source_hashes": {"market_data": "a" * 64, "strategy_code": "b" * 64},
    }


def _run_manifest(tmp_path):
    release_root = tmp_path / RELEASE_ID
    for relative in SOURCE_PATHS.values():
        path = release_root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(relative, encoding="utf-8")
    return create_run_manifest(
        root=release_root,
        service_name="strategy_policy_v2_forward_evaluator",
        policy_version="test-policy-v1",
        run_id="HESV2-run-test-0001",
    )


def _candidate_with_manifest(manifest):
    candidate = _candidate()
    candidate.update({
        "run_id": manifest["run_id"],
        "service_name": manifest["service_name"],
        "code_release_id": manifest["code_release_id"],
        "source_hashes": dict(manifest["source_hashes"]),
        "source_manifest_sha256": manifest["source_manifest_sha256"],
        "run_manifest_sha256": manifest["run_manifest_sha256"],
    })
    candidate.update(manifest["source_hashes"])
    return candidate


def _entries(*, side="LONG", candidate_id="candidate-1", opened_epoch=OPEN_EPOCH, close_epoch=OPEN_EPOCH + 900):
    stop = "99" if side == "LONG" else "101"
    target = "105" if side == "LONG" else "95"
    entry = "100.05" if side == "LONG" else "99.95"
    exit_price = "104.95" if side == "LONG" else "95.05"
    open_row = {
        "schema": "hes_paper_position_event_v1",
        "event_type": "PAPER_POSITION_OPENED",
        "event_id": "open-event-1",
        "position_id": "position-1",
        "opened_at": _iso(opened_epoch),
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "side": side,
        "quantity": "10",
        "entry_price": entry,
        "stop_price": stop,
        "take_profit": target,
        "entry_fee": "1.10055",
        "estimated_exit_cost": "1.584",
        "source_event_id": candidate_id,
    }
    close_row = {
        "schema": "hes_paper_position_event_v1",
        "event_type": "PAPER_POSITION_CLOSED",
        "event_id": "close-event-1",
        "position_id": "position-1",
        "closed_at": _iso(close_epoch),
        "exit_price": exit_price,
        "exit_fee": "1.15445",
        "reason": "TAKE_PROFIT",
    }
    def raw(row):
        return json.dumps(row, sort_keys=True, separators=(",", ":")).encode() + b"\n"
    return [(open_row, raw(open_row)), (close_row, raw(close_row))]


def _project(*, entries=None, candidate=None, watermark=WATERMARK, **kwargs):
    return project_closed_paper_positions(
        ledger_entries=_entries() if entries is None else entries,
        candidate_rows=[_candidate() if candidate is None else candidate],
        activation_watermark_epoch=watermark,
        expected_source="gateio_public_spot",
        expected_symbol="BTC_USDT",
        expected_timeframe="15m",
        fee_fraction_per_side="0.0011",
        slippage_fraction_per_side="0.0005",
        cost_model_evidence={
            "status": "CONSERVATIVE_STRESS_NOT_VERIFIED",
            "costs_verified": False,
            "symbol": "BTC_USDT",
            "fee_stress_bps_per_side": 11,
            "slippage_stress_bps_per_side": 5,
            "fee_schedule_sha256": None,
            "slippage_evidence_sha256": None,
        },
        **kwargs,
    )


def test_only_confirmed_open_close_pair_becomes_paper_outcome():
    row = _project()[0]
    assert row["paper_fill_confirmed"] is True
    assert row["outcome_semantics"] == "PAPER_NEXT_BAR_LEDGER_FILL"
    assert row["performance_eligible"] is False
    assert row["performance_eligibility_rejection_reason"] == "EXECUTION_COSTS_UNVERIFIED"
    assert row["preapproval_paper_eligible"] is True
    assert row["costs_verified"] is False
    assert row["cost_model_status"] == "CONSERVATIVE_STRESS_NOT_VERIFIED"
    assert row["fee_schedule_sha256"] is None
    assert row["slippage_evidence_sha256"] is None
    assert row["training_label_eligible"] is False
    assert row["net_R"] > 0
    assert row["net_pnl_usdt"] > 0
    assert row["source_hashes"]["paper_open_event_sha256"] == hashlib.sha256(_entries()[0][1]).hexdigest()
    assert row["source_hashes"]["paper_close_event_sha256"] == hashlib.sha256(_entries()[1][1]).hexdigest()
    assert row["execution_enabled"] is False and row["orders_placed"] is False


def test_provenance_requires_exact_verified_run_manifest(tmp_path):
    manifest = _run_manifest(tmp_path)
    candidate = _candidate_with_manifest(manifest)

    verified = _project(
        candidate=candidate,
        run_manifest_rows=[manifest],
        run_manifest_roots={manifest["code_release_id"]: tmp_path / RELEASE_ID},
    )[0]
    assert verified["run_manifest_verified"] is True
    assert verified["provenance_complete"] is True
    # A valid immutable release manifest does not compensate for unverified execution costs.
    assert verified["performance_eligible"] is False
    assert verified["performance_eligibility_rejection_reason"] == "EXECUTION_COSTS_UNVERIFIED"
    assert verified["source_manifest_sha256"] == manifest["source_manifest_sha256"]

    tampered = dict(candidate)
    tampered["strategy_source_sha256"] = "f" * 64
    rejected = _project(
        candidate=tampered,
        run_manifest_rows=[manifest],
        run_manifest_roots={manifest["code_release_id"]: tmp_path / RELEASE_ID},
    )[0]
    assert rejected["run_manifest_verified"] is False
    assert rejected["provenance_complete"] is False
    assert rejected["provenance_rejection_reason"] == "RUN_MANIFEST_NOT_VERIFIED"


def test_forged_cost_flags_and_hashes_cannot_make_outcome_performance_eligible(tmp_path):
    manifest = _run_manifest(tmp_path)
    candidate = _candidate_with_manifest(manifest)
    cost_evidence = {
        "status": "VERIFIED", "costs_verified": True,
        "execution_venue": "tabdeal_fapi", "market_type": "futures",
        "symbol": "BTC_USDT", "fee_stress_bps_per_side": 11,
        "slippage_stress_bps_per_side": 5,
        "fee_schedule_sha256": "d" * 64, "slippage_evidence_sha256": "e" * 64,
    }
    row = project_closed_paper_positions(
        ledger_entries=_entries(), candidate_rows=[candidate],
        activation_watermark_epoch=WATERMARK, expected_source="gateio_public_spot",
        expected_symbol="BTC_USDT", expected_timeframe="15m",
        fee_fraction_per_side="0.0011", slippage_fraction_per_side="0.0005",
        cost_model_evidence=cost_evidence,
        run_manifest_rows=[manifest],
        run_manifest_roots={manifest["code_release_id"]: tmp_path / RELEASE_ID},
        expected_execution_venue="tabdeal_fapi", expected_market_type="futures",
    )[0]
    assert row["run_manifest_verified"] is True
    assert row["provenance_complete"] is True
    assert row["costs_verified"] is False
    assert row["cost_model_status"] == "CONSERVATIVE_STRESS_NOT_VERIFIED"
    assert row["fee_schedule_sha256"] is None
    assert row["slippage_evidence_sha256"] is None
    assert row["performance_eligible"] is False
    assert row["performance_eligibility_rejection_reason"] == "EXECUTION_COSTS_UNVERIFIED"


def test_duplicate_run_manifest_identity_is_ambiguous_and_rejected(tmp_path):
    manifest = _run_manifest(tmp_path)
    candidate = _candidate_with_manifest(manifest)
    row = _project(
        candidate=candidate,
        run_manifest_rows=[manifest, manifest],
        run_manifest_roots={manifest["code_release_id"]: tmp_path / RELEASE_ID},
    )[0]
    assert row["run_manifest_verified"] is False
    assert row["provenance_complete"] is False


def test_provenance_rejects_release_source_file_tampering(tmp_path):
    manifest = _run_manifest(tmp_path)
    candidate = _candidate_with_manifest(manifest)
    relative = next(iter(SOURCE_PATHS.values()))
    (tmp_path / RELEASE_ID / relative).write_text("tampered source", encoding="utf-8")

    row = _project(
        candidate=candidate,
        run_manifest_rows=[manifest],
        run_manifest_roots={manifest["code_release_id"]: tmp_path / RELEASE_ID},
    )[0]
    assert row["run_manifest_verified"] is False
    assert row["provenance_complete"] is False


def test_provenance_rejects_source_symlink_escape(tmp_path):
    manifest = _run_manifest(tmp_path)
    candidate = _candidate_with_manifest(manifest)
    relative = next(iter(SOURCE_PATHS.values()))
    source = tmp_path / RELEASE_ID / relative
    outside = tmp_path / "hes-outside-source-fixture"
    outside.write_text("outside release root", encoding="utf-8")
    source.unlink()
    source.symlink_to(outside)

    row = _project(
        candidate=candidate,
        run_manifest_rows=[manifest],
        run_manifest_roots={manifest["code_release_id"]: tmp_path / RELEASE_ID},
    )[0]
    assert row["run_manifest_verified"] is False
    assert row["provenance_complete"] is False



def test_manifest_rejects_path_like_release_identity_even_with_recomputed_hashes(tmp_path):
    manifest = _run_manifest(tmp_path)
    tampered = dict(manifest)
    tampered["code_release_id"] = "nested/release"
    tampered["source_manifest_sha256"] = source_manifest_sha256(tampered)
    tampered["run_manifest_sha256"] = canonical_sha256(tampered)
    assert validate_run_manifest(tampered) is False


def test_source_verifier_requires_exact_release_directory_name(tmp_path):
    manifest = _run_manifest(tmp_path)
    candidate = _candidate_with_manifest(manifest)
    row = _project(
        candidate=candidate,
        run_manifest_rows=[manifest],
        run_manifest_roots={manifest["code_release_id"]: tmp_path},
    )[0]
    assert row["run_manifest_verified"] is False
    assert row["provenance_complete"] is False


def test_run_manifest_creation_rejects_non_commit_release_directory(tmp_path):
    with pytest.raises(ValueError, match="invalid immutable code_release_id"):
        create_run_manifest(
            root=tmp_path,
            service_name="strategy_policy_v2_forward_evaluator",
            policy_version="test-policy-v1",
            run_id="HESV2-run-test-0001",
        )

def test_pre_activation_ledger_history_is_never_backfilled():
    rows = _project(watermark=OPEN_EPOCH)
    assert rows == []


def test_candidate_must_be_explicitly_paper_eligible():
    with pytest.raises(PaperOutcomeProjectionError, match="PAPER_CANDIDATE_SCOPE_OR_AUTHORITY_INVALID"):
        _project(candidate=_candidate(eligible=False))


def test_missing_candidate_fails_closed():
    with pytest.raises(PaperOutcomeProjectionError, match="PAPER_CANDIDATE_NOT_FOUND"):
        project_closed_paper_positions(
            ledger_entries=_entries(), candidate_rows=[],
            activation_watermark_epoch=WATERMARK, expected_source="gateio_public_spot",
            expected_symbol="BTC_USDT", expected_timeframe="15m",
            fee_fraction_per_side="0.0011", slippage_fraction_per_side="0.0005",
        )


def test_cost_stress_floor_cannot_be_lowered():
    with pytest.raises(PaperOutcomeProjectionError, match="PAPER_FEE_STRESS_FLOOR_NOT_MET"):
        project_closed_paper_positions(
            ledger_entries=_entries(), candidate_rows=[_candidate()],
            activation_watermark_epoch=WATERMARK, expected_source="gateio_public_spot",
            expected_symbol="BTC_USDT", expected_timeframe="15m",
            fee_fraction_per_side="0.001", slippage_fraction_per_side="0.0005",
        )
    with pytest.raises(PaperOutcomeProjectionError, match="PAPER_SLIPPAGE_STRESS_FLOOR_NOT_MET"):
        project_closed_paper_positions(
            ledger_entries=_entries(), candidate_rows=[_candidate()],
            activation_watermark_epoch=WATERMARK, expected_source="gateio_public_spot",
            expected_symbol="BTC_USDT", expected_timeframe="15m",
            fee_fraction_per_side="0.0011", slippage_fraction_per_side="0.0004",
        )


def test_caller_supplied_cost_evidence_is_not_a_source_verification():
    evidence = {
        "status": "VERIFIED", "costs_verified": True,
        "execution_venue": "tabdeal_fapi", "market_type": "futures",
        "symbol": "BTC_USDT", "fee_stress_bps_per_side": 11,
        "slippage_stress_bps_per_side": 5,
        "fee_schedule_sha256": "d" * 64, "slippage_evidence_sha256": "e" * 64,
    }
    rows = project_closed_paper_positions(
        ledger_entries=_entries(), candidate_rows=[_candidate()],
        activation_watermark_epoch=WATERMARK, expected_source="gateio_public_spot",
        expected_symbol="BTC_USDT", expected_timeframe="15m",
        fee_fraction_per_side="0.0011", slippage_fraction_per_side="0.0005",
        cost_model_evidence=evidence, expected_execution_venue="tabdeal_fapi",
        expected_market_type="futures",
    )
    assert rows[0]["costs_verified"] is False
    assert rows[0]["cost_model_status"] == "CONSERVATIVE_STRESS_NOT_VERIFIED"
    assert rows[0]["fee_schedule_sha256"] is None
    assert rows[0]["slippage_evidence_sha256"] is None
    assert rows[0]["performance_eligible"] is False
    assert rows[0]["performance_eligibility_rejection_reason"] == "EXECUTION_COSTS_UNVERIFIED"
    mismatch = project_closed_paper_positions(
        ledger_entries=_entries(), candidate_rows=[_candidate()],
        activation_watermark_epoch=WATERMARK, expected_source="gateio_public_spot",
        expected_symbol="BTC_USDT", expected_timeframe="15m",
        fee_fraction_per_side="0.0011", slippage_fraction_per_side="0.0005",
        cost_model_evidence=evidence, expected_execution_venue="other-venue",
        expected_market_type="futures",
    )
    assert mismatch[0]["costs_verified"] is False


def test_duplicate_ledger_events_and_orphan_close_are_rejected():
    entries = _entries()
    with pytest.raises(PaperOutcomeProjectionError, match="DUPLICATE_POSITION_OPEN"):
        _project(entries=entries + [entries[0]])
    with pytest.raises(PaperOutcomeProjectionError, match="CLOSE_WITHOUT_OPEN"):
        _project(entries=[entries[1]])


def test_short_paper_outcome_is_not_marked_as_short_economics_validated():
    row = _project(entries=_entries(side="SHORT"), candidate=_candidate(side="SHORT"))[0]
    assert row["direction"] == "SHORT"
    assert row["short_economics_validated"] is False
    assert row["paper_fill_confirmed"] is True

def test_confirmed_paper_outcome_preserves_exact_oos_preregistration_bindings():
    candidate = _candidate()
    candidate.update({
        "family_id": "trend_breakout",
        "family_version": "family-v1",
        "strategy_variant_id": "momentum_breakout",
        "preregistration_id": "prereg-trend-001",
        "preregistration_sha256": "1" * 64,
        "hypothesis_id": "hypothesis-trend-001",
        "multiple_testing_family": "trend-breakout-family",
        "sample_role": "OOS",
        "preregistered": True,
        "hypothesis_status": "PREREGISTERED",
        "independent_oos": True,
        "chronological_purged": True,
        "baseline_match_id": "baseline-match-001",
        "baseline_policy_id": "no-trade-baseline-v1",
        "baseline_evidence_status": "MATCHED",
        "baseline_net_R": 0.0,
        "baseline_source_sha256": "2" * 64,
        "baseline_evidence_sha256": "3" * 64,
        "oos_assignment_status": "ASSIGNED",
    })

    row = _project(candidate=candidate)[0]

    assert row["family_id"] == "trend_breakout"
    assert row["family_version"] == "family-v1"
    assert row["strategy_variant_id"] == "momentum_breakout"
    assert row["preregistration_id"] == "prereg-trend-001"
    assert row["preregistration_sha256"] == "1" * 64
    assert row["hypothesis_id"] == "hypothesis-trend-001"
    assert row["multiple_testing_family"] == "trend-breakout-family"
    assert row["sample_role"] == "OOS"
    assert row["independent_oos"] is True
    assert row["chronological_purged"] is True
    assert row["baseline_match_id"] == "baseline-match-001"
    assert row["baseline_policy_id"] == "no-trade-baseline-v1"
    assert row["baseline_evidence_status"] == "MATCHED"
    assert row["execution_enabled"] is False
    assert row["orders_placed"] is False

