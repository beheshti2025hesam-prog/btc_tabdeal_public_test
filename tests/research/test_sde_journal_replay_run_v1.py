from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from research.historical_replay_journal_validator_v1 import candidate_occurrence_key_v1
from research.sde_blackbox_replay_adapter_v1 import SDE_JOURNAL_GATE_MANIFEST_V1
from research.sde_journal_replay_run_v1 import run_sde_wave02_journal_replay_v1
from research.sde_strategy_research_cycle_v1 import freeze_intake


RUN_ID = "HES-SDE-JOURNAL-IDEMPOTENCY-TEST"
START = 1_672_531_200
TF = 14_400
SPLIT_ID = "development-fixture"


def _gate_trace(fail_at=None):
    rows = []
    stopped = False
    for gate in SDE_JOURNAL_GATE_MANIFEST_V1:
        if stopped:
            rows.append({
                "gate_id": gate["gate_id"], "gate_version": gate["gate_version"],
                "ordinal": gate["ordinal"], "status": "NOT_EVALUATED",
                "reason_codes": ["UPSTREAM_GATE_FAILED"],
                "evidence_refs": ["sha256:fixture"],
                "not_evaluated_reason": "UPSTREAM_GATE_FAILED:FIXTURE",
            })
        elif fail_at == gate["gate_id"]:
            rows.append({
                "gate_id": gate["gate_id"], "gate_version": gate["gate_version"],
                "ordinal": gate["ordinal"], "status": "FAIL",
                "reason_codes": ["FIXTURE_GATE_FAIL"], "evidence_refs": ["sha256:fixture"],
            })
            stopped = True
        else:
            rows.append({
                "gate_id": gate["gate_id"], "gate_version": gate["gate_version"],
                "ordinal": gate["ordinal"], "status": "PASS",
                "reason_codes": [], "evidence_refs": ["sha256:fixture"],
            })
    return rows


def _events(run_id):
    selection_sha = "b" * 64
    no_trade_open = START
    trade_open = START + TF
    no_trade_key = candidate_occurrence_key_v1(
        run_id=run_id, adapter_id="sde_wave02_v2",
        adapter_version="sde_wave02_v2",
        decision_candle_id=str(no_trade_open), evaluation_ordinal=0,
    )
    trade_key = candidate_occurrence_key_v1(
        run_id=run_id, adapter_id="sde_wave02_v2",
        adapter_version="sde_wave02_v2",
        decision_candle_id=str(trade_open), evaluation_ordinal=1,
    )
    trace = _gate_trace()
    return [
        {
            "event_type": "NO_TRADE", "event_time": no_trade_open + TF,
            "reason_code": "REGIME_NOT_MATCHED:RANGE", "market_regime": "RANGE",
            "hypothesis_id": "BULL-VOLATILITY-01",
            "decision_candle_id": str(no_trade_open), "evaluation_ordinal": 0,
            "candidate_occurrence_key": no_trade_key,
            "evaluation_selection_manifest_sha256": selection_sha,
            "decision_window_sha256": "c" * 64, "split_id": SPLIT_ID,
            "gate_trace": _gate_trace(fail_at="HYPOTHESIS_REGIME_MATCH"),
        },
        {
            "event_type": "CANDIDATE", "event_time": trade_open + TF,
            "candidate_event_id": "legacy-candidate-1", "direction": "LONG",
            "market_regime": "BULL", "entry_reference": 100.0,
            "stop_loss": 99.0, "take_profit": 102.0,
            "hypothesis_id": "BULL-VOLATILITY-01",
            "decision_candle_id": str(trade_open), "evaluation_ordinal": 1,
            "candidate_occurrence_key": trade_key,
            "evaluation_selection_manifest_sha256": selection_sha,
            "decision_window_sha256": "d" * 64, "split_id": SPLIT_ID,
            "gate_trace": trace,
        },
        {
            "event_type": "ENTRY", "event_time": trade_open + TF,
            "candidate_event_id": "legacy-candidate-1", "direction": "LONG",
            "entry_price": 100.0, "stop_loss": 99.0, "take_profit": 102.0,
            "hypothesis_id": "BULL-VOLATILITY-01",
            "decision_candle_id": str(trade_open), "evaluation_ordinal": 1,
            "candidate_occurrence_key": trade_key,
            "evaluation_selection_manifest_sha256": selection_sha,
            "decision_window_sha256": "d" * 64, "split_id": SPLIT_ID,
            "gate_trace": trace,
        },
        {
            "event_type": "RESOLVED", "event_time": trade_open + TF,
            "exit_time": trade_open + 2 * TF,
            "candidate_event_id": "legacy-candidate-1", "exit_reason": "TARGET",
            "exit_price": 102.0, "gross_r": 2.0, "costs_verified": False,
            "hypothesis_id": "BULL-VOLATILITY-01",
            "decision_candle_id": str(trade_open), "evaluation_ordinal": 1,
            "candidate_occurrence_key": trade_key,
            "evaluation_selection_manifest_sha256": selection_sha,
            "decision_window_sha256": "d" * 64, "split_id": SPLIT_ID,
            "gate_trace": trace,
        },
    ]


def _run(path, monkeypatch, *, max_events_per_run=250_000):
    import research.sde_journal_replay_run_v1 as runner

    monkeypatch.setattr(
        runner,
        "build_sde_wave02_adapter",
        lambda **kwargs: (lambda rows, hypothesis, split: _events(hypothesis["_replay_context"]["run_id"])),
    )
    rows = [
        {"open_time": START, "timestamp": START},
        {"open_time": START + TF, "timestamp": START + TF},
    ]
    split = SimpleNamespace(
        split_id=SPLIT_ID,
        start_open_time=START,
        end_open_time_exclusive=START + 3 * TF,
    )
    hypothesis = freeze_intake({
        "hypothesis_id": "SDE-JOURNAL-TEST",
        "intake_source": "MANUAL",
        "adapter_id": "sde_wave02_v2",
        "definition": {"sde_hypothesis_id": "BULL-VOLATILITY-01"},
        "source_hashes": {"dataset": "a" * 64},
    })
    return run_sde_wave02_journal_replay_v1(
        authorized_context_rows=rows,
        selected_split_rows=rows,
        frozen_hypothesis=hypothesis,
        split=split,
        run_id=RUN_ID,
        dataset_manifest_sha256="e" * 64,
        output_path=path,
        max_events_per_run=max_events_per_run,
    )


def test_sde_journal_run_is_deterministic_and_idempotent(tmp_path, monkeypatch):
    path = tmp_path / "run.jsonl"
    first = _run(path, monkeypatch)
    original = path.read_bytes()
    second = _run(path, monkeypatch)

    assert first["validation"]["valid"] is True
    assert first["summary"]["no_trade"] == 1
    assert first["summary"]["resolved"] == 1
    assert first["idempotent_replay"] is False
    assert second["idempotent_replay"] is True
    assert second["journal_sha256"] == first["journal_sha256"]
    assert path.read_bytes() == original


def test_sde_journal_run_refuses_existing_incomplete_output(tmp_path, monkeypatch):
    path = tmp_path / "partial.jsonl"
    path.write_text(json.dumps({"record_type": "RUN_STARTED"}) + "\n", encoding="utf-8")
    original = path.read_bytes()

    with pytest.raises(ValueError, match="EXISTING_INCOMPLETE"):
        _run(path, monkeypatch)
    assert path.read_bytes() == original


def test_sde_journal_event_cap_blocks_before_output_creation(tmp_path, monkeypatch):
    path = tmp_path / "over-cap.jsonl"

    with pytest.raises(ValueError, match="EVENT_COUNT_LIMIT"):
        _run(path, monkeypatch, max_events_per_run=1)
    assert not path.exists()
