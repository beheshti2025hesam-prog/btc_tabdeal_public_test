import json
from pathlib import Path

import pytest

from forward import blackbox_experience_memory_v2 as memory


def _write(path: Path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows), encoding="utf-8")


def _outcome_row(**overrides):
    hashes = {key: "a" * 64 for key in memory.OUTCOME_SOURCE_HASH_KEYS}
    row = {
        "schema": "hes_strategy_policy_v2_eval_outcome_v1",
        "event_id": "outcome-001",
        "candidate_event_id": "candidate-001",
        "candidate_time": 1790000000,
        "resolved_at": "2026-12-01T10:00:00+00:00",
        "run_id": "run-001",
        "code_release_id": "release-001",
        "run_manifest_sha256": "b" * 64,
        "source_hashes": hashes,
        "strategy_family_id": "trend-breakout",
        "direction": "LONG",
        "final_gate_decision": "LONG",
        "outcome": "wins",
        "net_R": 0.5,
        "entry": 100.0,
        "stop_loss": 99.0,
        "take_profit": 103.0,
        "exit_price": 103.0,
        "costs_verified": True,
        "performance_eligible": True,
        "execution_enabled": False,
        "orders_placed": False,
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "market_regime": "UPTREND",
    }
    row.update(overrides)
    return row


def test_v2_separates_mother_trace_from_outcome_provenance_and_preserves_lineage(tmp_path):
    base = tmp_path / "data" / "forward"
    mother = {
        "schema": "hes_mother_decision_journal_event_v1",
        "event_id": "mother-001",
        "decision": "NO_TRADE",
        "observed_at": "2026-12-01T09:00:00+00:00",
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "market_regime": "RANGE",
        "source_hashes": {
            "mother_audit_sha256": "1" * 64,
            "mother_snapshot_sha256": "2" * 64,
            "mother_trace_id": "3" * 64,
            "news_snapshot_sha256": "4" * 64,
            "news_brief_sha256": "5" * 64,
        },
        "gate_evidence": {"news_context": {"status": "READY"}},
        "execution_enabled": False,
        "orders_placed": False,
    }
    _write(base / "trade_journal_v2.jsonl", [mother])
    outcome = _outcome_row()
    _write(base / "strategy_policy_v2_eval_outcomes.jsonl", [outcome])
    before = {
        p.name: p.read_bytes()
        for p in (base / "trade_journal_v2.jsonl", base / "strategy_policy_v2_eval_outcomes.jsonl")
    }

    report = memory.build_memory_v2_projection(tmp_path)
    by_source = {event["source_event_id"]: event for event in report["events"]}
    mother_event = by_source["mother-001"]
    outcome_event = by_source["outcome-001"]

    assert mother_event["mother_trace_provenance_complete"] is True
    assert mother_event["paper_outcome_provenance_complete"] is False
    assert mother_event["training_eligible"] is False
    assert outcome_event["mother_trace_provenance_complete"] is False
    assert outcome_event["paper_outcome_provenance_complete"] is True
    assert outcome_event["family_id_raw"] == "trend-breakout"
    assert outcome_event["family_id_normalized"] == "trend_breakout"
    assert outcome_event["training_eligible"] is True
    assert outcome_event["source_hash_lineage"]["run_manifest_sha256"] == "b" * 64
    assert report["safety"]["source_ledgers_modified"] is False
    assert report["safety"]["memory_v2_appended"] is False
    assert report["training_eligible_count"] == 1
    assert before["trade_journal_v2.jsonl"] == (base / "trade_journal_v2.jsonl").read_bytes()
    assert before["strategy_policy_v2_eval_outcomes.jsonl"] == (base / "strategy_policy_v2_eval_outcomes.jsonl").read_bytes()


def test_v2_never_promotes_no_trade_counterfactual_to_training(tmp_path):
    base = tmp_path / "data" / "forward"
    row = {
        "outcome_id": "counterfactual-001",
        "decision_event_id": "decision-001",
        "observed_at": "2026-12-01T09:00:00+00:00",
        "outcome_class": "WIN",
        "horizon_complete": True,
        "strategy_family_id": "trend_breakout",
        "execution_enabled": False,
        "orders_placed": False,
    }
    _write(base / "neutral_decision_outcomes_v1.jsonl", [row])
    report = memory.build_memory_v2_projection(tmp_path)
    event = report["events"][0]

    assert event["experience_type"] == "NO_TRADE_COUNTERFACTUAL"
    assert event["counterfactual"] is True
    assert event["training_eligible"] is False
    assert "COUNTERFACTUAL_NEVER_TRAINING_ELIGIBLE" in event["eligibility_blockers"]


def test_policy_version_is_not_silently_promoted_to_family_identity(tmp_path):
    base = tmp_path / "data" / "forward"
    row = {
        "event_id": "context-001",
        "decision": "NO_TRADE",
        "observed_at": "2026-12-01T09:00:00+00:00",
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "market_regime": "RANGE",
        "policy_version": "hes-btcusdt-mtf-confirmed-breakout-v2.0.0",
    }
    _write(base / "trade_journal_v2.jsonl", [row])
    report = memory.build_memory_v2_projection(tmp_path)
    event = report["events"][0]

    assert event["family_id_raw"] is None
    assert event["family_id_normalized"] is None
    assert event["family_identity_status"] == "POLICY_VERSION_ONLY_NOT_FAMILY_ID"


def test_family_journal_events_remain_blocked_until_verified_attribution_manifest_is_consumed(tmp_path):
    base = tmp_path / "data" / "forward"
    row = {
        "event_id": "family-outcome-001",
        "event_type": "PAPER_OUTCOME",
        "observed_at": "2026-12-01T09:00:00+00:00",
        "resolved_at": "2026-12-01T10:00:00+00:00",
        "family_id": "range_mean_reversion",
        "direction": "LONG",
        "outcome": "wins",
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "execution_enabled": False,
        "orders_placed": False,
    }
    _write(base / "strategy_family_range_mean_reversion_results_v1.jsonl", [row])
    report = memory.build_memory_v2_projection(tmp_path)
    event = report["events"][0]

    assert event["family_id_normalized"] == "range_mean_reversion"
    assert event["family_attribution_status"] == "EXTERNAL_ATTRIBUTION_MANIFEST_GATE_REQUIRED"
    assert event["training_eligible"] is False
    assert "FAMILY_ATTRIBUTION_MANIFEST_NOT_CONSUMED_BY_V2" in event["eligibility_blockers"]


def test_v2_fails_closed_when_canonical_source_hash_does_not_match(tmp_path, monkeypatch):
    base = tmp_path / "data" / "forward"
    row = {
        "event_id": "context-002",
        "decision": "NO_TRADE",
        "observed_at": "2026-12-01T09:00:00+00:00",
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "market_regime": "RANGE",
    }
    _write(base / "trade_journal_v2.jsonl", [row])
    original = memory.collect_canonical_experiences

    def corrupt_source_hash(root):
        events, counts = original(root)
        events[0]["source_sha256"] = "0" * 64
        return events, counts

    monkeypatch.setattr(memory, "collect_canonical_experiences", corrupt_source_hash)
    with pytest.raises(ValueError, match="V2_SOURCE_PAYLOAD_HASH_MISMATCH"):
        memory.build_memory_v2_projection(tmp_path)


def test_family_identity_normalization_does_not_merge_distinct_aliases():
    assert memory.normalize_family_identity("Trend-Breakout") == "trend_breakout"
    assert memory.normalize_family_identity("trend_breakout") == "trend_breakout"
    assert memory.normalize_family_identity("hes-btcusdt-mtf-confirmed-breakout-v2.0.0") == (
        "hes_btcusdt_mtf_confirmed_breakout_v2_0_0"
    )
    assert memory.normalize_family_identity("hes-btcusdt-mtf-confirmed-breakout-v2.0.0") != (
        memory.normalize_family_identity("trend_breakout")
    )



def test_v2_fails_closed_if_any_source_ledger_changes_during_projection(tmp_path, monkeypatch):
    base = tmp_path / "data" / "forward"
    row = {
        "event_id": "context-003",
        "decision": "NO_TRADE",
        "observed_at": "2026-12-01T09:00:00+00:00",
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "market_regime": "RANGE",
    }
    _write(base / "trade_journal_v2.jsonl", [row])
    original = memory.logical_sha256
    calls = {"trade_journal_v2.jsonl": 0}

    def changing_hash(path):
        if path.name == "trade_journal_v2.jsonl":
            calls[path.name] += 1
            return ("a" if calls[path.name] == 1 else "b") * 64
        return original(path)

    monkeypatch.setattr(memory, "logical_sha256", changing_hash)
    with pytest.raises(ValueError, match="SOURCE_LEDGER_CHANGED_DURING_PROJECTION"):
        memory.build_memory_v2_projection(tmp_path)



def test_v2_output_is_private_derived_json_and_refuses_canonical_ledger_paths(tmp_path):
    projection = {"schema": memory.SCHEMA, "events": []}
    target = tmp_path / "derived" / "memory-v2-preview.json"
    result = memory.write_projection(target, projection)

    assert target.is_file()
    assert result["kind"] == "DERIVED_PROJECTION_REPORT_NOT_CANONICAL_MEMORY_LEDGER"
    assert target.stat().st_mode & 0o777 == 0o600
    assert json.loads(target.read_text(encoding="utf-8")) == projection

    with pytest.raises(ValueError, match="MUST_BE_JSON"):
        memory.write_projection(tmp_path / "data" / "forward" / "memory-v2.jsonl", projection)
    with pytest.raises(ValueError, match="CANONICAL_DATA_DIRECTORY"):
        memory.write_projection(tmp_path / "data" / "forward" / "memory-v2.json", projection)

def test_v2_rejects_unknown_source_ledger_even_when_file_exists(tmp_path):
    base = tmp_path / "data" / "forward"
    _write(base / "untracked_extra.jsonl", [{"event_id": "untracked-001"}])
    event = {
        "source_ref": "data/forward/untracked_extra.jsonl",
        "source_event_id": "untracked-001",
        "source_sha256": "0" * 64,
    }

    with pytest.raises(ValueError, match="V2_SOURCE_LEDGER_NOT_ALLOWLISTED"):
        memory._source_row_for_event(tmp_path, event, {})


def test_v2_rejects_symlinked_canonical_source_file(tmp_path):
    base = tmp_path / "data" / "forward"
    base.mkdir(parents=True)
    outside = tmp_path / "outside.jsonl"
    _write(outside, [{"event_id": "outside-001"}])
    linked = base / "trade_journal_v2.jsonl"
    linked.symlink_to(outside)
    event = {
        "source_ref": "data/forward/trade_journal_v2.jsonl",
        "source_event_id": "outside-001",
        "source_sha256": "0" * 64,
    }

    with pytest.raises(ValueError, match="V2_SOURCE_FILE_SYMLINK_FORBIDDEN"):
        memory._source_row_for_event(tmp_path, event, {})
