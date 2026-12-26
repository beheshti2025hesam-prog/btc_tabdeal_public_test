import json
import random

import pytest

from research.historical_hypothesis_replay_v1 import (
    HYPOTHESIS_SCHEMA, ChronologicalSplit, freeze_hypothesis,
    inventory_candle_jsonl, run_historical_replay,
)
from research.sde_blackbox_replay_adapter_v1 import build_sde_wave02_adapter
from research.sde_wave02_evaluator_v2 import TF, HYP
from research.historical_replay_journal_validator_v1 import candidate_occurrence_key_v1
from research.historical_replay_journal_writer_v1 import (
    ReplayJournalWriterV2, build_journal_v2_run_manifest,
)
from research.sde_replay_gate_manifests_v1 import WAVE02_V2_GATE_MANIFEST, gate_manifest_digest
from research.sde_replay_gate_reconciler_v1 import CONTRACT_ID, reconcile_source_events
from sde_replay_journal_v2_test_support import validate_reconciled_gate_rows_with_journal_v2
from research.historical_replay_journal_validator_v2 import (
    GENESIS_SHA256, SCHEMA_VERSION as JOURNAL_V2_SCHEMA_VERSION,
    VALIDATOR_ID as JOURNAL_V2_VALIDATOR_ID, canonical_sha256,
    occurrence_key_v2, validate_journal_v2,
)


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


def test_adapter_regime_veto_applicability_reconciles_into_journal_v2():
    rows = []
    price = 120.0
    for i in range(100):
        op = price
        close = price - 0.4
        rows.append({
            "open_time": 1_609_459_200 + i * TF, "closed": True,
            "open": op, "high": op + 0.2, "low": close - 0.2, "close": close,
            "quote_volume": 1000.0, "volume": 10.0,
        })
        price = close
    adapter = build_sde_wave02_adapter(authorized_context_rows=rows, trace_enabled=True)
    split = ChronologicalSplit(
        "dev", rows[63]["open_time"], rows[-1]["open_time"] + TF, "DEVELOPMENT", 0,
    )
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
    events = adapter(rows[63:], hypothesis, split)
    assert events and events[0]["evaluation_ordinal"] == 0
    event = events[0]
    assert event["event_type"] == "NO_TRADE"
    assert event["reason_code"] == "REGIME_NOT_MATCHED:BEAR"
    source_events = event["source_events"]
    adapter_entries = [
        dict(row) for row in WAVE02_V2_GATE_MANIFEST["entries"]
        if row["source_function"] == "sde_wave02_adapter" and row["flow_order"] <= 80
    ]
    for ordinal, entry in enumerate(adapter_entries):
        entry["ordinal"] = ordinal
    adapter_manifest = {
        "schema": WAVE02_V2_GATE_MANIFEST["schema"],
        "adapter_id": WAVE02_V2_GATE_MANIFEST["adapter_id"],
        "adapter_version": WAVE02_V2_GATE_MANIFEST["adapter_version"],
        "manifest_version": WAVE02_V2_GATE_MANIFEST["manifest_version"] + "::ADAPTER_EARLY",
        "entries": adapter_entries,
    }
    entry_ids = {row["check_id"] for row in adapter_entries}
    adapter_events = [
        row for row in source_events
        if row["source_function"] == "sde_wave02_adapter" and (
            row.get("check_id") in entry_ids
            or row.get("branch_id") in {"RANGE_HYPOTHESIS", "BULL_OR_BEAR_HYPOTHESIS"}
        )
    ]
    envelope = {
        "reconciliation_contract": CONTRACT_ID,
        "adapter_id": adapter_manifest["adapter_id"],
        "adapter_version": adapter_manifest["adapter_version"],
        "manifest_version": adapter_manifest["manifest_version"],
        "manifest_sha256": gate_manifest_digest(adapter_manifest),
        "occurrence_key": event["candidate_occurrence_key"],
        "decision_candle_id": event["decision_candle_id"],
        "evaluation_ordinal": event["evaluation_ordinal"],
        "source_event_time_s": adapter_events[0]["source_event_time_s"],
    }
    reconciled = reconcile_source_events(adapter_events, manifest=adapter_manifest, envelope=envelope)
    gate_rows = {row["check_id"]: row for row in reconciled["journal_gate_rows"]}
    assert gate_rows["SIGNAL_WARMUP"]["status"] == "NOT_APPLICABLE"
    journal = validate_reconciled_gate_rows_with_journal_v2(
        event, adapter_manifest, reconciled["journal_gate_rows"], adapter_events,
    )
    assert journal["valid"] is True
    assert journal["gate_record_count"] == len(adapter_entries)
    assert any(row["status"] == "NOT_APPLICABLE" for row in reconciled["journal_gate_rows"])



def test_bull_regime_signal_warmup_and_reference_loop_short_circuits_reconcile():
    rows = []
    price = 100.0
    for i in range(100):
        opening = price
        close = price + 0.45
        rows.append({
            "open_time": 1_609_459_200 + i * TF, "closed": True,
            "open": opening, "high": close + 0.12, "low": opening - 0.12,
            "close": close, "quote_volume": 1500.0, "volume": 12.0,
        })
        price = close
    adapter = build_sde_wave02_adapter(authorized_context_rows=rows, trace_enabled=True)
    split = ChronologicalSplit(
        "dev", rows[55]["open_time"], rows[-1]["open_time"] + TF, "DEVELOPMENT", 0,
    )
    hypothesis = {
        "adapter_id": "sde_wave02_v2",
        "definition": {"sde_hypothesis_id": "BULL-VOLATILITY-01"},
        "_replay_context": {
            "run_id": "HES-TEST-BULL-WARMUP",
            "dataset_manifest_sha256": "b" * 64,
            "selection_policy": {
                "selection_mode": "ALL_CHRONOLOGICAL_SPLIT_ROWS_AFTER_ADAPTER_STRIDE_AND_DECISION_CLOSE_FILTER",
                "decision_timeframe": "4h", "stride_bars": 1,
                "ordinal_order": "CHRONOLOGICAL",
                "ordinal_scope": "BEFORE_REGIME_SIGNAL_CANDIDATE_OR_OUTCOME_FILTERING",
                "decision_candle_id": "SOURCE_OPEN_TIME_EPOCH_SECONDS",
                "decision_close_policy": "STRICTLY_BEFORE_SPLIT_END",
            },
        },
    }
    events = adapter(rows[55:64], hypothesis, split)
    assert len(events) == 9
    for event in events:
        source_events = event["source_events"]
        envelope = {
            "reconciliation_contract": CONTRACT_ID,
            "adapter_id": WAVE02_V2_GATE_MANIFEST["adapter_id"],
            "adapter_version": WAVE02_V2_GATE_MANIFEST["adapter_version"],
            "manifest_version": WAVE02_V2_GATE_MANIFEST["manifest_version"],
            "manifest_sha256": gate_manifest_digest(WAVE02_V2_GATE_MANIFEST),
            "occurrence_key": event["candidate_occurrence_key"],
            "decision_candle_id": event["decision_candle_id"],
            "evaluation_ordinal": event["evaluation_ordinal"],
            "source_event_time_s": source_events[0]["source_event_time_s"],
        }
        reconciled = reconcile_source_events(
            source_events, manifest=WAVE02_V2_GATE_MANIFEST, envelope=envelope,
        )
        assert reconciled["valid"] is True
        statuses = {row["check_id"]: row["status"] for row in reconciled["journal_gate_rows"]}
        if event["evaluation_ordinal"] < 8:
            assert statuses["EXPECTED_REGIME"] == "NOT_APPLICABLE"
            assert statuses["SIGNAL_WARMUP"] == "FAIL"
        else:
            assert statuses["REFERENCE_WINDOWS_COMPLETE"] == "FAIL"
            for check_id in (
                "BULL_HYPOTHESIS_SELECTED", "BEAR_HYPOTHESIS_SELECTED",
                "QUOTE_VOLUME_SPIKE", "BULL_BREAKOUT", "BEAR_BREAKDOWN",
            ):
                assert statuses[check_id] == "NOT_APPLICABLE"


def test_wave02_full_manifest_reconciles_one_real_adapter_occurrence_and_journal_v2():
    rows = []
    previous_close = 100.0
    for i in range(100):
        opening = previous_close
        close = 100.0 + i * 0.15 if i < 70 else 110.5 + (i - 70) * 0.15
        high = max(opening, close) + (0.01 if 62 <= i <= 69 else 0.1)
        low = min(opening, close) - (0.01 if 62 <= i <= 69 else 0.1)
        rows.append({
            "open_time": 1_609_459_200 + i * TF, "closed": True,
            "open": opening, "high": high, "low": low, "close": close,
            "quote_volume": 200.0 if i == 70 else 100.0, "volume": 10.0,
        })
        previous_close = close
    adapter = build_sde_wave02_adapter(authorized_context_rows=rows, trace_enabled=True)
    split = ChronologicalSplit(
        "dev", rows[0]["open_time"], rows[-1]["open_time"] + TF, "DEVELOPMENT", 0,
    )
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
    events = adapter(rows[70:71], hypothesis, split)
    event = next(
        (row for row in events if row.get("predicate_trace")
         and any(item.get("check_id") == "CANDIDATE_CONSTRUCTION_ATTEMPTED"
                 for item in row["predicate_trace"])),
        None,
    )
    plain_events = build_sde_wave02_adapter(
        authorized_context_rows=rows, trace_enabled=False,
    )(rows[70:71], hypothesis, split)
    assert [
        {key: value for key, value in row.items()
         if key not in {"predicate_trace", "control_flow_trace", "source_events"}}
        for row in events
    ] == plain_events
    diagnostic = [
        (
            row["event_type"],
            row.get("reason_code"),
            [item.get("check_id") + ":" + item.get("result", "")
             for item in row.get("predicate_trace", [])],
        )
        for row in events
    ]
    assert event is not None, f"fixture must reach candidate builder; events={diagnostic}"
    source_events = event["source_events"]
    envelope = {
        "reconciliation_contract": CONTRACT_ID,
        "adapter_id": WAVE02_V2_GATE_MANIFEST["adapter_id"],
        "adapter_version": WAVE02_V2_GATE_MANIFEST["adapter_version"],
        "manifest_version": WAVE02_V2_GATE_MANIFEST["manifest_version"],
        "manifest_sha256": gate_manifest_digest(WAVE02_V2_GATE_MANIFEST),
        "occurrence_key": event["candidate_occurrence_key"],
        "decision_candle_id": event["decision_candle_id"],
        "evaluation_ordinal": event["evaluation_ordinal"],
        "source_event_time_s": source_events[0]["source_event_time_s"],
    }
    try:
        reconciled = reconcile_source_events(
            source_events, manifest=WAVE02_V2_GATE_MANIFEST, envelope=envelope,
        )
    except Exception as exc:
        branch_diagnostics = []
        for source in source_events:
            if source.get("event_type") != "BRANCH_DECIDED":
                continue
            witnesses = source.get("controller_witnesses")
            identities = (
                [row["identity"] for row in witnesses]
                if witnesses else [source.get("controller_identity")]
            )
            expected = [
                entry for entry in WAVE02_V2_GATE_MANIFEST["entries"]
                if entry["branch_id"] == source.get("branch_id")
            ]
            branch_diagnostics.append({
                "branch_id": source.get("branch_id"),
                "source_function": source.get("source_function"),
                "controllers": [
                    (row or {}).get("source_function", "") + ":" + (row or {}).get("check_id", "")
                    for row in identities
                ],
                "manifest_controllers": [
                    [controller.get("source_function", "") + ":" + controller.get("check_id", "")
                     for controller in (
                         entry.get("branch_controller", {}).get("controllers", [])
                         and [row["identity"] for row in entry["branch_controller"]["controllers"]]
                         or [entry.get("branch_controller", {})]
                     )]
                    for entry in expected
                ],
            })
        raise AssertionError(f"full Wave02 reconciliation failed: {exc}; branches={branch_diagnostics}") from exc
    assert reconciled["valid"] is True
    assert len(reconciled["journal_gate_rows"]) >= len(WAVE02_V2_GATE_MANIFEST["entries"])

    # The real compression reference-window MANY trace is descending and lossless
    # from source events through Reconciler rows and the Journal v2 validator.
    many_check = "REFERENCE_WINDOW_COMPLETE"
    many_source = [
        row for row in source_events
        if row["event_type"] == "PREDICATE_EVALUATED"
        and row["check_id"] == many_check
    ]
    many_rows = [
        row for row in reconciled["journal_gate_rows"]
        if row["check_id"] == many_check and "source_loop_index" in row
    ]
    assert many_source
    source_indexes = [row["loop_index"] for row in many_source]
    journal_indexes = [row["source_loop_index"] for row in many_rows]
    assert source_indexes == journal_indexes
    assert source_indexes == sorted(source_indexes, reverse=True)
    loop_boundaries = [
        row for row in source_events
        if row["event_type"] == "LOOP_BOUNDARY" and row["check_id"] == many_check
    ]
    start = next(row for row in loop_boundaries if row["marker"] == "START")
    end = next(row for row in loop_boundaries if row["marker"] == "END")
    assert start["source_event_ordinal"] < many_source[0]["source_event_ordinal"]
    assert many_source[-1]["source_event_ordinal"] < end["source_event_ordinal"]
    assert end["declared_iteration_count"] == len(source_indexes)
    assert end["iteration_indexes"] == source_indexes

    # A hostile mutation of one actual loop index must be rejected by the same
    # Reconciler; it must not be repaired, sorted, or silently deduplicated.
    tampered_events = [dict(row) for row in source_events]
    tampered_many = next(
        row for row in tampered_events
        if row["event_type"] == "PREDICATE_EVALUATED"
        and row["check_id"] == many_check
    )
    tampered_many["loop_index"] += 1
    with pytest.raises(ValueError, match="LOOP_INDEX_COVERAGE_MISMATCH"):
        reconcile_source_events(
            tampered_events, manifest=WAVE02_V2_GATE_MANIFEST, envelope=envelope,
        )

    journal = validate_reconciled_gate_rows_with_journal_v2(
        event, WAVE02_V2_GATE_MANIFEST, reconciled["journal_gate_rows"], source_events,
    )
    assert journal["valid"] is True
    assert journal["scope"] == "STRUCTURAL_JOURNAL_V2_ONLY"


def test_sde_adapter_emits_full_no_trade_funnel_inside_split():
    rows = _rows(100)
    adapter = build_sde_wave02_adapter(authorized_context_rows=rows, trace_enabled=True)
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
    plain_events = build_sde_wave02_adapter(authorized_context_rows=rows)(rows, hypothesis, split)
    events = adapter(rows, hypothesis, split)
    assert [{k: v for k, v in event.items() if k not in {"predicate_trace", "control_flow_trace", "source_events"}} for event in events] == plain_events
    assert events
    no_trade_reasons = [event.get("reason_code", "") for event in events if event["event_type"] == "NO_TRADE"]
    assert any(reason.startswith("REGIME_WARMUP_INSUFFICIENT") for reason in no_trade_reasons)
    assert any(reason.startswith("REGIME_NOT_MATCHED:") for reason in no_trade_reasons)
    assert all(event["event_time"] < end for event in events)
    assert all(event.get("decision_window_sha256") for event in events)
    decision_events = [event for event in events if event["event_type"] in {"NO_TRADE", "REJECTED", "CANDIDATE"}]
    assert decision_events
    for event in decision_events:
        from research.sde_replay_gate_manifests_v1 import WAVE02_V2_GATE_MANIFEST, validate_predicate_trace
        trace = event.get("predicate_trace")
        control = event.get("control_flow_trace")
        assert isinstance(control, list)
        assert any(row.get("event_type") == "BRANCH_DECIDED" for row in control)
        adapter_branches = {
            row["branch_id"]: row for row in control
            if row.get("event_type") == "BRANCH_DECIDED"
            and row.get("source_function") == "sde_wave02_adapter"
        }
        assert {"RANGE_HYPOTHESIS", "BULL_OR_BEAR_HYPOTHESIS"} <= set(adapter_branches)
        expected_controllers = {
            "RANGE_HYPOTHESIS": ("HYPOTHESIS_IS_RANGE", "REGIME_LABEL_AVAILABLE"),
            "BULL_OR_BEAR_HYPOTHESIS": ("HYPOTHESIS_IS_BULL_OR_BEAR", "REGIME_LABEL_AVAILABLE"),
        }
        for branch_id, controller_ids in expected_controllers.items():
            branch = adapter_branches[branch_id]
            assert [row["identity"]["check_id"] for row in branch["controller_witnesses"]] == list(controller_ids)
            assert branch["selected"] is all(
                row["result"] == "PASS" for row in branch["controller_witnesses"]
            )
        by_check = {row["check_id"]: row for row in trace}
        if "CANDIDATE_CONSTRUCTION_ATTEMPTED" in by_check:
            candidate_branch = adapter_branches["CANDIDATE_CONSTRUCTED"]
            assert candidate_branch["controller_witnesses"][0]["identity"]["check_id"] == "CANDIDATE_CONSTRUCTION_ATTEMPTED"
            assert candidate_branch["selected"] is (by_check["CANDIDATE_CONSTRUCTION_ATTEMPTED"]["result"] == "PASS")
        if "ADAPTER_OVERLAP_LOCK_CLEAR" in by_check:
            overlap_branch = adapter_branches["OVERLAP_LOCK_CLEAR"]
            assert overlap_branch["controller_witnesses"][0]["identity"]["check_id"] == "ADAPTER_OVERLAP_LOCK_CLEAR"
            assert overlap_branch["selected"] is (by_check["ADAPTER_OVERLAP_LOCK_CLEAR"]["result"] == "PASS")
        if any(row.get("event_type") == "APPLICABILITY_DECIDED" and row.get("check_id") == "ADAPTER_NEXT_OPEN_RISK_POSITIVE" for row in control):
            applicability = next(row for row in control if row.get("event_type") == "APPLICABILITY_DECIDED" and row.get("check_id") == "ADAPTER_NEXT_OPEN_RISK_POSITIVE")
            assert "ADAPTER_NEXT_OPEN_RISK_POSITIVE" not in by_check
            assert applicability["controller_identity"]["check_id"] in {
                "SIGNAL_AVAILABLE", "CANDIDATE_CONSTRUCTION_ATTEMPTED",
            }
            assert applicability["controller_result"] == "FAIL"
            if applicability["controller_identity"]["check_id"] == "SIGNAL_AVAILABLE":
                assert "CANDIDATE_CONSTRUCTION_ATTEMPTED" not in by_check
        if "ADAPTER_NEXT_OPEN_RISK_POSITIVE" in by_check:
            risk_branch = adapter_branches["NEXT_OPEN_RISK_POSITIVE"]
            assert risk_branch["controller_witnesses"][0]["identity"]["check_id"] == "ADAPTER_NEXT_OPEN_RISK_POSITIVE"
            assert risk_branch["selected"] is (by_check["ADAPTER_NEXT_OPEN_RISK_POSITIVE"]["result"] == "PASS")
        assert validate_predicate_trace(trace, manifest=WAVE02_V2_GATE_MANIFEST)["valid"] is True
        assert trace and all(row["schema"] == "hes_sde_wave02_predicate_trace_v1" for row in trace)
        source_events = event.get("source_events")
        assert source_events
        adapter_entries = [
            dict(row) for row in WAVE02_V2_GATE_MANIFEST["entries"]
            if row["source_function"] == "sde_wave02_adapter" and row["flow_order"] <= 80
        ]
        for ordinal, entry in enumerate(adapter_entries):
            entry["ordinal"] = ordinal
        adapter_manifest = {
            "schema": WAVE02_V2_GATE_MANIFEST["schema"],
            "adapter_id": WAVE02_V2_GATE_MANIFEST["adapter_id"],
            "adapter_version": WAVE02_V2_GATE_MANIFEST["adapter_version"],
            "manifest_version": WAVE02_V2_GATE_MANIFEST["manifest_version"] + "::ADAPTER_EARLY",
            "entries": adapter_entries,
        }
        adapter_events = [
            row for row in source_events
            if row["source_function"] == "sde_wave02_adapter"
            and row.get("check_id") in {entry["check_id"] for entry in adapter_entries}
                or row["source_function"] == "sde_wave02_adapter"
                and row.get("branch_id") in {"RANGE_HYPOTHESIS", "BULL_OR_BEAR_HYPOTHESIS"}
        ]
        envelope = {
            "reconciliation_contract": CONTRACT_ID,
            "adapter_id": adapter_manifest["adapter_id"],
            "adapter_version": adapter_manifest["adapter_version"],
            "manifest_version": adapter_manifest["manifest_version"],
            "manifest_sha256": gate_manifest_digest(adapter_manifest),
            "occurrence_key": event["candidate_occurrence_key"],
            "decision_candle_id": event["decision_candle_id"],
            "evaluation_ordinal": event["evaluation_ordinal"],
            "source_event_time_s": adapter_events[0]["source_event_time_s"],
        }
        reconciled = reconcile_source_events(
            adapter_events, manifest=adapter_manifest, envelope=envelope,
        )
        assert reconciled["valid"] is True
        assert reconciled["source_event_count"] == len(adapter_events)
        assert reconciled["journal_gate_rows"]
        assert [row["source_event_ordinal"] for row in source_events] == list(range(len(source_events)))
        if event is decision_events[0]:
            journal_result = validate_reconciled_gate_rows_with_journal_v2(
                event, adapter_manifest, reconciled["journal_gate_rows"], adapter_events,
            )
            assert journal_result["valid"] is True
            assert journal_result["scope"] == "STRUCTURAL_JOURNAL_V2_ONLY"
        assert all(row["occurrence_key"] == event["candidate_occurrence_key"] for row in source_events)
        assert all(row["decision_candle_id"] == event["decision_candle_id"] for row in source_events)
        assert all(row["evaluation_ordinal"] == event["evaluation_ordinal"] for row in source_events)
        assert [row["source_event_time_s"] for row in source_events] == sorted(row["source_event_time_s"] for row in source_events)
        assert [row["evaluation_order"] for row in trace] == list(range(len(trace)))
        assert all(row["input_evidence_sha256"] and row["evaluated_at"] == event["event_time"] for row in trace)
        assert all(row["provenance"] in {"STRATEGY_LOCAL_CHECK", "ADAPTER_EXECUTION_CHECK"} for row in trace)
        assert not any(row["provenance"] in {"MOTHER_GATE", "RISK_GATE"} for row in trace)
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



def test_wave02_range_volume_profile_full_manifest_many_scan_reconciles_to_journal_v2():
    # Alternating closed candles form a bounded value area; the final three bars
    # create a real upper-cross then re-entry without future-data dependence.
    rows = []
    previous_close = 100.0
    for i in range(100):
        opening = previous_close
        close = 99.9 if i % 2 == 0 else 100.1
        high = max(opening, close) + 0.2
        low = min(opening, close) - 0.2
        if i == 79:
            close = 102.0
            high = 102.2
            low = 99.8
        elif i == 80:
            close = 100.0
            high = 102.2
            low = 99.8
        rows.append({
            "open_time": 1_609_459_200 + i * TF, "closed": True,
            "open": opening, "high": high, "low": low, "close": close,
            "quote_volume": 100.0, "volume": 10.0,
        })
        previous_close = close

    split = ChronologicalSplit(
        "dev", rows[0]["open_time"], rows[-1]["open_time"] + TF, "DEVELOPMENT", 0,
    )
    hypothesis = {
        "adapter_id": "sde_wave02_v2",
        "definition": {"sde_hypothesis_id": "RANGE-VOLUME-PROFILE-01"},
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

    traced_adapter = build_sde_wave02_adapter(
        authorized_context_rows=rows, trace_enabled=True,
    )
    events = traced_adapter(rows[80:81], hypothesis, split)
    event = next((row for row in events if row["event_type"] == "CANDIDATE"), None)
    assert event is not None, [(row.get("event_type"), row.get("reason_code")) for row in events]
    assert event["market_regime"] == "RANGE"
    source_events = event["source_events"]

    plain_events = build_sde_wave02_adapter(
        authorized_context_rows=rows, trace_enabled=False,
    )(rows[80:81], hypothesis, split)
    trace_free_events = [
        {key: value for key, value in row.items()
         if key not in {"predicate_trace", "control_flow_trace", "source_events"}}
        for row in events
    ]
    assert trace_free_events == plain_events

    # Assert that every conditional ONE gate has its source branch witness
    # (or explicit applicability proof) before invoking the reconciler.
    branch_events = [row for row in source_events if row["event_type"] == "BRANCH_DECIDED"]
    applicability_ids = {row.get("check_id") for row in source_events if row["event_type"] == "APPLICABILITY_DECIDED"}
    observed_branch_signatures = set()
    for branch_event in branch_events:
        witnesses = branch_event.get("controller_witnesses")
        if witnesses is None:
            witnesses = [{"identity": branch_event["controller_identity"]}]
        observed_branch_signatures.add((
            branch_event["branch_id"],
            tuple(tuple(witness["identity"][key] for key in (
                "provenance_namespace", "source_function", "check_id", "check_version"
            )) for witness in witnesses),
        ))
    missing_branch_entries = []
    for entry in WAVE02_V2_GATE_MANIFEST["entries"]:
        controller = entry.get("branch_controller")
        if entry["cardinality"] != "ONE" or entry["branch_id"] == "ALWAYS" or entry["check_id"] in applicability_ids or not controller:
            continue
        if "provenance_namespace" in controller:
            identities = [tuple(controller[key] for key in (
                "provenance_namespace", "source_function", "check_id", "check_version"
            ))]
        else:
            identities = [tuple(item["identity"][key] for key in (
                "provenance_namespace", "source_function", "check_id", "check_version"
            )) for item in controller["controllers"]]
        signature = (entry["branch_id"], tuple(identities))
        if signature not in observed_branch_signatures:
            missing_branch_entries.append({"check_id": entry["check_id"], "expected": signature})
    assert not missing_branch_entries, {
        "missing_branch_entries": missing_branch_entries,
        "observed_branch_signatures": sorted(observed_branch_signatures),
    }

    reconciled = reconcile_source_events(
        source_events,
        manifest=WAVE02_V2_GATE_MANIFEST,
        envelope={
            "reconciliation_contract": CONTRACT_ID,
            "adapter_id": WAVE02_V2_GATE_MANIFEST["adapter_id"],
            "adapter_version": WAVE02_V2_GATE_MANIFEST["adapter_version"],
            "manifest_version": WAVE02_V2_GATE_MANIFEST["manifest_version"],
            "manifest_sha256": gate_manifest_digest(WAVE02_V2_GATE_MANIFEST),
            "occurrence_key": event["candidate_occurrence_key"],
            "decision_candle_id": event["decision_candle_id"],
            "evaluation_ordinal": event["evaluation_ordinal"],
            "source_event_time_s": source_events[0]["source_event_time_s"],
        },
    )
    assert reconciled["valid"] is True
    assert len(reconciled["journal_gate_rows"]) >= len(WAVE02_V2_GATE_MANIFEST["entries"])

    compression_gate_ids = {
        entry["check_id"] for entry in WAVE02_V2_GATE_MANIFEST["entries"]
        if entry["source_function"] == "compression_signal"
    }
    compression_journal_rows = [
        row for row in reconciled["journal_gate_rows"]
        if row["check_id"] in compression_gate_ids
    ]
    assert {row["check_id"] for row in compression_journal_rows} == compression_gate_ids
    assert all(
        row["status"] == "NOT_APPLICABLE"
        and row["not_applicable_reason"] == "SOURCE_APPLICABILITY_WITNESS"
        and row.get("applicability_witness_ref")
        for row in compression_journal_rows
    )

    # Both value-area scans are genuine MANY loops; source order and indexes
    # must survive the existing Reconciler and Journal v2 without repair.
    for check_id in ("VALUE_AREA_UPPER_CROSS", "VALUE_AREA_LOWER_CROSS"):
        source_rows = [
            row for row in source_events
            if row["event_type"] == "PREDICATE_EVALUATED" and row["check_id"] == check_id
        ]
        journal_rows = [
            row for row in reconciled["journal_gate_rows"]
            if row["check_id"] == check_id and "source_loop_index" in row
        ]
        assert [row["loop_index"] for row in source_rows] == [77, 78, 79]
        assert [row["source_loop_index"] for row in journal_rows] == [77, 78, 79]
        boundaries = [
            row for row in source_events
            if row["event_type"] == "LOOP_BOUNDARY" and row["check_id"] == check_id
        ]
        start = next(row for row in boundaries if row["marker"] == "START")
        end = next(row for row in boundaries if row["marker"] == "END")
        assert start["source_event_ordinal"] < source_rows[0]["source_event_ordinal"]
        assert source_rows[-1]["source_event_ordinal"] < end["source_event_ordinal"]
        assert end["declared_iteration_count"] == 3
        assert end["iteration_indexes"] == [77, 78, 79]

    tampered_events = [dict(row) for row in source_events]
    tampered = next(
        row for row in tampered_events
        if row["event_type"] == "PREDICATE_EVALUATED"
        and row["check_id"] == "VALUE_AREA_UPPER_CROSS"
    )
    tampered["loop_index"] += 1
    with pytest.raises(ValueError, match="LOOP_INDEX_COVERAGE_MISMATCH"):
        reconcile_source_events(
            tampered_events, manifest=WAVE02_V2_GATE_MANIFEST,
            envelope={
                "reconciliation_contract": CONTRACT_ID,
                "adapter_id": WAVE02_V2_GATE_MANIFEST["adapter_id"],
                "adapter_version": WAVE02_V2_GATE_MANIFEST["adapter_version"],
                "manifest_version": WAVE02_V2_GATE_MANIFEST["manifest_version"],
                "manifest_sha256": gate_manifest_digest(WAVE02_V2_GATE_MANIFEST),
                "occurrence_key": event["candidate_occurrence_key"],
                "decision_candle_id": event["decision_candle_id"],
                "evaluation_ordinal": event["evaluation_ordinal"],
                "source_event_time_s": source_events[0]["source_event_time_s"],
            },
        )

    journal = validate_reconciled_gate_rows_with_journal_v2(
        event, WAVE02_V2_GATE_MANIFEST, reconciled["journal_gate_rows"], source_events,
    )
    assert journal["valid"] is True
    assert journal["scope"] == "STRUCTURAL_JOURNAL_V2_ONLY"


def test_shared_replay_runner_persists_reconciled_journal_v2(tmp_path):
    rows = [
        {**row, "source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "4h"}
        for row in _rows(100)
    ]
    dataset_path = tmp_path / "sde-4h.jsonl"
    dataset_path.write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows),
        encoding="utf-8",
    )
    selected, dataset_manifest = inventory_candle_jsonl(
        tmp_path, "sde-4h.jsonl", dataset_id="sde-writer-v2-test",
        venue="gateio_public_spot", market="SPOT", symbol="BTC_USDT",
        timeframe="4h", timeframe_seconds=TF, access_class="DEVELOPMENT",
        max_rows=len(rows),
    )
    split = ChronologicalSplit(
        "dev", selected[63]["open_time"], selected[-1]["open_time"] + TF,
        "DEVELOPMENT", 0,
    )
    frozen = freeze_hypothesis({
        "schema": HYPOTHESIS_SCHEMA,
        "hypothesis_id": "SDE-WRITER-V2-TEST",
        "hypothesis_version": "test-v1",
        "source_system": "SDE",
        "adapter_id": "sde_wave02_v2",
        "status": "DISCOVERED",
        "definition": {"sde_hypothesis_id": "BULL-VOLATILITY-01"},
        "source_hashes": {"test_fixture": "a" * 64},
    })
    adapter = build_sde_wave02_adapter(
        authorized_context_rows=selected, trace_enabled=True,
    )
    output_dir = tmp_path / "sde-runs"
    report = run_historical_replay(
        frozen_hypothesis=frozen, rows=selected, manifest=dataset_manifest,
        splits=[split], adapters={"sde_wave02_v2": adapter},
        output_dir=output_dir, write_journal_v2=True,
    )
    journal_info = report["journal_v2_by_split"]["dev"]
    journal_path = output_dir / journal_info["path"]
    decision_ids = [str(row["open_time"]) for row in selected[63:-1]]
    v2_manifest = build_journal_v2_run_manifest(
        run_id=report["run_id"],
        adapter_gate_manifest=WAVE02_V2_GATE_MANIFEST,
        selection_manifest_sha256=report["evaluation_selection_manifest_sha256_by_split"]["dev"],
        selected_decision_candle_ids=decision_ids,
    )
    verified = ReplayJournalWriterV2.read_back_validate(
        journal_path, run_manifest=v2_manifest,
    )
    assert verified["valid"] is True
    assert verified["occurrence_count"] == len(decision_ids)
    assert journal_info["integrity_root_sha256"] == verified["integrity_root_sha256"]
    assert verified["gate_record_count"] > verified["occurrence_count"]
