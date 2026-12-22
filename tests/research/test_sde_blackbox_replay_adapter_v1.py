import random

import pytest

from research.historical_hypothesis_replay_v1 import (
    HYPOTHESIS_SCHEMA, ChronologicalSplit, freeze_hypothesis,
    inventory_candle_jsonl, run_historical_replay,
)
from research.sde_blackbox_replay_adapter_v1 import build_sde_wave02_adapter
from research.sde_wave02_evaluator_v2 import TF, HYP
from research.historical_replay_journal_validator_v1 import candidate_occurrence_key_v1


def _rows(n=100):
    rng = random.Random(31)
    rows = []
    price = 100.0
    for i in range(n):
        op = price
        close = max(1.0, op + rng.uniform(-1.5, 1.5))
        hi = max(op, close) + rng.uniform(0.1, 1.0)
        lo = max(0.1, min(op, close) - rng.uniform(0.1, 1.0))
        rows.append({
            "open_time": 1_609_459_200 + i * TF, "closed": True,
            "open": op, "high": hi, "low": lo, "close": close,
            "quote_volume": 1000.0, "volume": 10.0,
        })
        price = close
    return rows


def test_sde_adapter_requires_authorized_prefix_and_frozen_hypothesis():
    rows = _rows()
    adapter = build_sde_wave02_adapter(authorized_context_rows=rows)
    split = ChronologicalSplit("dev", rows[0]["open_time"], rows[-1]["open_time"] + TF,
                               "DEVELOPMENT", 0)
    with pytest.raises(ValueError, match="SDE_REPLAY_HYPOTHESIS_NOT_IN_FROZEN_WAVE02_REGISTRY"):
        adapter(rows, {"adapter_id": "sde_wave02_v2", "definition": {"sde_hypothesis_id": "UNKNOWN"}}, split)


def test_sde_adapter_refuses_any_2025_context_row():
    rows = _rows()
    rows[-1]["open_time"] = 1_735_689_600
    with pytest.raises(ValueError, match="SDE_REPLAY_2025_OR_OUT_OF_SCOPE_ROW_FORBIDDEN"):
        build_sde_wave02_adapter(authorized_context_rows=rows)


def test_sde_adapter_reuses_only_frozen_wave02_hypothesis_ids():
    assert set(HYP) == {
        "BULL-VOLATILITY-01", "BEAR-VOLATILITY-01", "RANGE-VOLUME-PROFILE-01",
    }


def test_sde_adapter_emits_full_no_trade_funnel_inside_split():
    rows = _rows(100)
    adapter = build_sde_wave02_adapter(authorized_context_rows=rows)
    end = rows[-1]["open_time"] + TF
    split = ChronologicalSplit("dev", rows[0]["open_time"], end, "DEVELOPMENT", 0)
    hypothesis = {
        "adapter_id": "sde_wave02_v2",
        "definition": {"sde_hypothesis_id": "BULL-VOLATILITY-01"},
        "_replay_context": {
            "run_id": "HES-TEST-RUN",
            "dataset_manifest_sha256": "a" * 64,
            "selection_policy": {
                "selection_mode": "ALL_CHRONOLOGICAL_SPLIT_ROWS_AFTER_DECISION_CLOSE_FILTER",
                "decision_timeframe": "4h", "stride_bars": 1,
                "ordinal_order": "CHRONOLOGICAL",
                "ordinal_scope": "BEFORE_REGIME_SIGNAL_CANDIDATE_OR_OUTCOME_FILTERING",
                "decision_candle_id": "SOURCE_OPEN_TIME_EPOCH_SECONDS",
                "decision_close_policy": "STRICTLY_BEFORE_SPLIT_END",
            },
        },
    }
    events = adapter(rows, hypothesis, split)
    assert events
    no_trade_reasons = [event.get("reason_code", "") for event in events if event["event_type"] == "NO_TRADE"]
    assert any(reason.startswith("REGIME_WARMUP_INSUFFICIENT") for reason in no_trade_reasons)
    assert any(reason.startswith("REGIME_NOT_MATCHED:") for reason in no_trade_reasons)
    assert all(event["event_time"] < end for event in events)
    assert all(event.get("decision_window_sha256") for event in events)
    assert [event["event_time"] for event in events] == sorted(event["event_time"] for event in events)
    assert all(
        event.get("decision_candle_id")
        and isinstance(event.get("evaluation_ordinal"), int)
        and len(event.get("candidate_occurrence_key", "")) == 64
        and len(event.get("evaluation_selection_manifest_sha256", "")) == 64
        for event in events
    )
    occurrence_rows = {}
    for event in events:
        ordinal = event["evaluation_ordinal"]
        identity = (event["decision_candle_id"], event["candidate_occurrence_key"])
        assert occurrence_rows.setdefault(ordinal, identity) == identity
        assert event["candidate_occurrence_key"] == candidate_occurrence_key_v1(
            run_id="HES-TEST-RUN", adapter_id="sde_wave02_v2",
            adapter_version="sde_wave02_v2",
            decision_candle_id=event["decision_candle_id"],
            evaluation_ordinal=ordinal,
        )
    assert sorted(occurrence_rows) == list(range(len(occurrence_rows)))
    assert len(occurrence_rows) == 99  # final candle closes exactly at split end and is excluded


def test_shared_runner_binds_sde_selection_manifest_and_occurrence_ids(tmp_path):
    rows = _rows(100)
    for row in rows:
        row.update({
            "schema": "hes_global_candle_v1",
            "source": "gateio_public_spot",
            "symbol": "BTC_USDT",
            "timeframe": "4h",
        })
    source = tmp_path / "sde-4h.jsonl"
    source.write_text(
        "".join(__import__("json").dumps(row) + "\n" for row in rows),
        encoding="utf-8",
    )
    selected, manifest = inventory_candle_jsonl(
        tmp_path, "sde-4h.jsonl", dataset_id="sde-4h-fixture",
        venue="gateio_public_spot", market="SPOT", symbol="BTC_USDT",
        timeframe="4h", timeframe_seconds=TF, access_class="DEVELOPMENT",
        max_rows=len(rows),
    )
    hypothesis = freeze_hypothesis({
        "schema": HYPOTHESIS_SCHEMA,
        "hypothesis_id": "SDE-WAVE02-BULL-VOLATILITY-01",
        "hypothesis_version": "wave02-v2-frozen",
        "source_system": "SDE", "adapter_id": "sde_wave02_v2",
        "status": "DISCOVERED",
        "definition": {"sde_hypothesis_id": "BULL-VOLATILITY-01"},
        "source_hashes": {"evaluator": "b" * 64},
    })
    split = ChronologicalSplit(
        "sde-dev", selected[0]["open_time"],
        selected[-1]["open_time"] + TF, "DEVELOPMENT", 0,
    )
    adapter = build_sde_wave02_adapter(authorized_context_rows=selected)
    report = run_historical_replay(
        frozen_hypothesis=hypothesis, rows=selected, manifest=manifest,
        splits=[split], adapters={"sde_wave02_v2": adapter},
        output_dir=tmp_path / "shared-run",
    )
    assert report["evaluation_selection_row_count_by_split"] == {"sde-dev": 99}
    selection_hash = report["evaluation_selection_manifest_sha256_by_split"]["sde-dev"]
    assert len(selection_hash) == 64
    ledger = tmp_path / "shared-run" / f"{report['run_id']}.events.jsonl"
    events = [__import__("json").loads(line) for line in ledger.read_text().splitlines()]
    assert events
    assert all(event["evaluation_selection_manifest_sha256"] == selection_hash for event in events)
    assert sorted({
        event["evaluation_ordinal"] for event in events
    }) == list(range(99))
    assert all(len(event["candidate_occurrence_key"]) == 64 for event in events)


def test_sde_adapter_emits_complete_source_site_gate_trace_for_every_occurrence():
    from research.sde_blackbox_replay_adapter_v1 import SDE_JOURNAL_GATE_MANIFEST_V1

    rows = _rows(100)
    adapter = build_sde_wave02_adapter(authorized_context_rows=rows)
    split = ChronologicalSplit(
        "gate-trace-dev", rows[0]["open_time"], rows[-1]["open_time"] + TF,
        "DEVELOPMENT", 0,
    )
    hypothesis = {
        "adapter_id": "sde_wave02_v2",
        "definition": {"sde_hypothesis_id": "RANGE-VOLUME-PROFILE-01"},
        "_replay_context": {
            "run_id": "SDE-GATE-TRACE-TEST",
            "dataset_manifest_sha256": "c" * 64,
            "selection_policy": {
                "selection_mode": "ALL_CHRONOLOGICAL_SPLIT_ROWS_AFTER_DECISION_CLOSE_FILTER",
                "decision_timeframe": "4h", "stride_bars": 1,
                "ordinal_order": "CHRONOLOGICAL",
                "ordinal_scope": "BEFORE_REGIME_SIGNAL_CANDIDATE_OR_OUTCOME_FILTERING",
                "decision_candle_id": "SOURCE_OPEN_TIME_EPOCH_SECONDS",
                "decision_close_policy": "STRICTLY_BEFORE_SPLIT_END",
            },
        },
    }

    events = adapter(rows, hypothesis, split)
    assert events
    expected_ids = [item["gate_id"] for item in SDE_JOURNAL_GATE_MANIFEST_V1]
    by_occurrence = {}
    for event in events:
        assert event["gate_trace"]
        trace = event["gate_trace"]
        assert [row["gate_id"] for row in trace] == expected_ids
        assert [row["ordinal"] for row in trace] == list(range(len(expected_ids)))
        assert all(row["gate_version"] == "sde-wave02-trace-v1" for row in trace)
        for row in trace:
            assert row["status"] in {"PASS", "FAIL", "NOT_EVALUATED"}
            assert isinstance(row["reason_codes"], list)
            assert isinstance(row["evidence_refs"], list)
            if row["status"] == "NOT_EVALUATED":
                assert row["not_evaluated_reason"]
            else:
                assert row["reason_codes"] or row["status"] == "PASS"
        key = event["candidate_occurrence_key"]
        if key in by_occurrence:
            assert by_occurrence[key] == trace
        else:
            by_occurrence[key] = trace
    assert len(by_occurrence) == 99
