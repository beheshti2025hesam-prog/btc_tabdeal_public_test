import importlib.util
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "sde_wave02_funnel",
    ROOT / "scripts" / "analyze_sde_wave02_opportunity_funnel_v1.py",
)
funnel = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = funnel
SPEC.loader.exec_module(funnel)


def _event(kind, timestamp, **fields):
    event = {
        "schema": "hes.sde_wave02_event.v2",
        "event_type": kind,
        "hypothesis_id": "BULL-VOLATILITY-01",
        "split": "development_2021_2023",
        "data_manifest_sha256": funnel.EXPECTED_MANIFEST_SHA256,
        "research_only": True,
        "candidate_generation_authorized": False,
        "decision_authority": False,
        "execution_enabled": False,
        "orders_placed": False,
        "paper_activation": False,
        "risk_gate_bypass": False,
    }
    event.update(fields)
    if kind in ("NO_TRADE", "SIGNAL", "REJECTED"):
        event["signal_time"] = timestamp
    elif kind == "ENTRY":
        event["candidate_record"] = {"entry_timestamp": timestamp, "candidate_event_id": fields["candidate_event_id"]}
    elif kind == "RESOLVED":
        event["outcome"] = {"exit_timestamp": timestamp, "candidate_event_id": fields["candidate_event_id"]}
    elif kind == "OVERLAP_EXCLUDED":
        event["candidate_record"] = {"entry_timestamp": timestamp, "candidate_event_id": fields["candidate_event_id"]}
    return event


def _write_journal(path, market_events, hypothesis="BULL-VOLATILITY-01", split="development_2021_2023"):
    previous = funnel.ZERO_HASH
    written = []
    for source in market_events:
        event = dict(source)
        event["hypothesis_id"] = hypothesis
        event["split"] = split
        event["previous_event_sha256"] = previous
        event["event_sha256"] = funnel._event_hash(event)
        previous = event["event_sha256"]
        written.append(event)
    counts = Counter(event["event_type"] for event in written)
    terminal = {
        "schema": "hes.sde_wave02_event.v2",
        "event_type": "RUN_COMPLETED",
        "hypothesis_id": hypothesis,
        "split": split,
        "run_status": "COMPLETED",
        "completed_market_event_count": len(written),
        "market_event_type_counts": dict(counts),
        "completed_market_event_sha256": previous,
        "rows_2025_read": False,
        "candidate_generation_authorized": False,
        "decision_authority": False,
        "execution_enabled": False,
        "orders_placed": False,
        "paper_activation": False,
        "risk_gate_bypass": False,
        "previous_event_sha256": previous,
    }
    terminal["event_sha256"] = funnel._event_hash(terminal)
    written.append(terminal)
    path.write_text(
        "".join(json.dumps(event, sort_keys=True, separators=(",", ":")) + "\n" for event in written),
        encoding="utf-8",
    )


def test_regime_or_warmup_is_decomposed_by_actual_regime(tmp_path):
    events = [
        _event("NO_TRADE", 100, market_regime="BULL", reason="REGIME_OR_WARMUP"),
        _event("NO_TRADE", 200, market_regime="TRANSITION", reason="REGIME_OR_WARMUP"),
        _event("NO_TRADE", 300, market_regime="INSUFFICIENT_DATA", reason="REGIME_OR_WARMUP"),
        _event("NO_TRADE", 400, market_regime="BEAR", reason="REGIME_OR_WARMUP"),
        _event("NO_TRADE", 500, market_regime="BULL", reason="COMPRESSION_NOT_LOW"),
    ]
    path = tmp_path / "development_2021_2023__BULL-VOLATILITY-01__journal_v2.jsonl"
    _write_journal(path, events)
    report = funnel.analyze_journal(path, "BULL-VOLATILITY-01", "development_2021_2023")
    assert report["passed"] is True
    assert report["regime_or_warmup_decomposition"] == {
        "insufficient_data": 1,
        "other_regime": 1,
        "target_regime_flagged": 1,
        "transition": 1,
    }
    assert report["target_regime_reason_counts"] == {
        "COMPRESSION_NOT_LOW": 1,
        "REGIME_OR_WARMUP": 1,
    }


def test_candidate_lifecycle_links_signal_entry_resolution_and_overlap(tmp_path):
    events = [
        _event("SIGNAL", 100, candidate_event_id="c1", market_regime="BULL"),
        _event("ENTRY", 100, candidate_event_id="c1"),
        _event("RESOLVED", 200, candidate_event_id="c1"),
        _event("SIGNAL", 300, candidate_event_id="c2", market_regime="BULL"),
        _event("OVERLAP_EXCLUDED", 300, candidate_event_id="c2"),
        _event("REJECTED", 400, market_regime="BULL", reason="ENTRY_GAP_THROUGH_TARGET",
               proposal_event_id="a1b2c3d4e5f60718293a4b5c",
               proposal_identity_schema="hes.sde_wave02_proposal_identity.v1"),
    ]
    path = tmp_path / "development_2021_2023__BULL-VOLATILITY-01__journal_v2.jsonl"
    _write_journal(path, events)
    report = funnel.analyze_journal(path, "BULL-VOLATILITY-01", "development_2021_2023")
    lifecycle = report["lifecycle"]
    assert report["passed"] is True
    assert lifecycle["event_counts"]["SIGNAL"] == 2
    assert lifecycle["event_counts"]["ENTRY"] == 1
    assert lifecycle["event_counts"]["RESOLVED"] == 1
    assert lifecycle["event_counts"]["OVERLAP_EXCLUDED"] == 1
    assert lifecycle["missing_candidate_id_counts"] == {}
    assert lifecycle["proposal_identity"] == {
        "unique_proposal_ids": 1,
        "missing_proposal_id_count_legacy": 0,
        "duplicate_proposal_id_count": 0,
        "malformed_proposal_id_count": 0,
        "invalid_proposal_identity_schema_count": 0,
    }
    assert lifecycle["signal_without_disposition"] == []
    assert lifecycle["entry_without_resolution"] == []


def test_exact_2025_boundary_no_trade_is_recorded_but_not_treated_as_2025_data(tmp_path):
    path = tmp_path / "exploratory_2024__BULL-VOLATILITY-01__journal_v2.jsonl"
    event = _event(
        "NO_TRADE",
        funnel.BOUNDARY_2025_UTC,
        hypothesis_id="BULL-VOLATILITY-01",
        split="exploratory_2024",
        market_regime="BULL",
        reason="NO_BREAKOUT",
    )
    _write_journal(path, [event], split="exploratory_2024")
    report = funnel.analyze_journal(path, "BULL-VOLATILITY-01", "exploratory_2024")
    assert report["passed"] is True
    assert report["boundary_2025_no_trade_count"] == 1
    assert report["events_after_2025_boundary"] == 0
    assert report["checks"]["2025_holdout_sealed"] is True


def test_event_after_2025_boundary_fails_closed(tmp_path):
    path = tmp_path / "exploratory_2024__BULL-VOLATILITY-01__journal_v2.jsonl"
    event = _event(
        "NO_TRADE",
        funnel.BOUNDARY_2025_UTC + 14400,
        hypothesis_id="BULL-VOLATILITY-01",
        split="exploratory_2024",
        market_regime="BULL",
        reason="NO_BREAKOUT",
    )
    _write_journal(path, [event], split="exploratory_2024")
    report = funnel.analyze_journal(path, "BULL-VOLATILITY-01", "exploratory_2024")
    assert report["passed"] is False
    assert report["events_after_2025_boundary"] == 1


def test_hash_tampering_is_detected(tmp_path):
    path = tmp_path / "development_2021_2023__BULL-VOLATILITY-01__journal_v2.jsonl"
    _write_journal(path, [_event("NO_TRADE", 100, market_regime="BULL", reason="NO_BREAKOUT")])
    lines = path.read_text(encoding="utf-8").splitlines()
    event = json.loads(lines[0])
    event["reason"] = "CHANGED_AFTER_HASH"
    lines[0] = json.dumps(event, sort_keys=True, separators=(",", ":"))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    report = funnel.analyze_journal(path, "BULL-VOLATILITY-01", "development_2021_2023")
    assert report["passed"] is False
    assert report["checks"]["hash_chain_valid"] is False


def test_directory_requires_exact_six_journals_and_aggregates_counts(tmp_path):
    for hypothesis, split in funnel.EXPECTED_ORDER:
        name = f"{split}__{hypothesis}__journal_v2.jsonl"
        target = funnel.EXPECTED_REGIMES[hypothesis]
        _write_journal(
            tmp_path / name,
            [_event("NO_TRADE", 100, market_regime=target, reason="NO_TRADE")],
            hypothesis=hypothesis,
            split=split,
        )
    report = funnel.analyze_directory(tmp_path)
    assert report["all_passed"] is True
    assert report["journals_audited"] == 6
    assert report["aggregate_event_type_counts"] == {"NO_TRADE": 6}
    (tmp_path / "unexpected__journal_v2.jsonl").write_text("{}\n", encoding="utf-8")
    report = funnel.analyze_directory(tmp_path)
    assert report["all_passed"] is False
    assert report["unexpected_journals"] == ["unexpected__journal_v2.jsonl"]



def test_legacy_rejected_event_without_proposal_id_is_a_warning_not_candidate():
    event = _event("REJECTED", 400, market_regime="BULL",
                   reason="ENTRY_GAP_THROUGH_TARGET")
    lifecycle = funnel._lifecycle_report([event])
    assert lifecycle["event_counts"]["REJECTED"] == 1
    assert lifecycle["unique_candidate_ids"].get("REJECTED") is None
    assert lifecycle["proposal_identity"]["missing_proposal_id_count_legacy"] == 1
    assert lifecycle["missing_candidate_id_counts"] == {}


def test_duplicate_proposal_ids_fail_journal_audit(tmp_path):
    proposal_id = "a1b2c3d4e5f60718293a4b5c"
    events = [
        _event("REJECTED", 400, market_regime="BULL",
               reason="ENTRY_GAP_THROUGH_TARGET", proposal_event_id=proposal_id,
               proposal_identity_schema="hes.sde_wave02_proposal_identity.v1"),
        _event("REJECTED", 500, market_regime="BULL",
               reason="ENTRY_GAP_THROUGH_TARGET", proposal_event_id=proposal_id),
    ]
    path = tmp_path / "development_2021_2023__BULL-VOLATILITY-01__journal_v2.jsonl"
    _write_journal(path, events)
    report = funnel.analyze_journal(path, "BULL-VOLATILITY-01", "development_2021_2023")
    assert report["passed"] is False
    assert "duplicate proposal_event_id detected" in report["errors"]
