import random

import pytest

from research.historical_hypothesis_replay_v1 import (
    HYPOTHESIS_SCHEMA, ChronologicalSplit, freeze_hypothesis,
    inventory_candle_jsonl, run_historical_replay,
)
from research.sde_blackbox_replay_adapter_v1 import build_sde_wave02_adapter
from research.sde_wave02_evaluator_v2 import TF, HYP
from research.historical_replay_journal_validator_v1 import candidate_occurrence_key_v1
from research.sde_replay_gate_manifests_v1 import WAVE02_V2_GATE_MANIFEST, gate_manifest_digest
from research.sde_replay_gate_reconciler_v1 import CONTRACT_ID, reconcile_source_events
from research.historical_replay_journal_validator_v2 import (
    GENESIS_SHA256, SCHEMA_VERSION as JOURNAL_V2_SCHEMA_VERSION,
    VALIDATOR_ID as JOURNAL_V2_VALIDATOR_ID, canonical_sha256,
    occurrence_key_v2, validate_journal_v2,
)


def _journal_v2_row(run_id, record_type, sequence_no, payload, event_time_s, candidate_event_id=None):
    return {
        "journal_schema_version": JOURNAL_V2_SCHEMA_VERSION,
        "record_id": f"record-{sequence_no}",
        "run_id": run_id,
        "candidate_event_id": candidate_event_id,
        "record_type": record_type,
        "event_time_ms": event_time_s * 1000,
        "recorded_at_ms": 1_800_000_000_000 + sequence_no * 1000,
        "sequence_no": sequence_no,
        "identity_refs": {
            "identity_status": "UNRESOLVED",
            "market_structure_id": None,
            "structural_opportunity_id": None,
        },
        "provenance": {},
        "payload": payload,
        "integrity": {},
    }


def _seal_journal_v2(records):
    previous = GENESIS_SHA256
    for sequence_no, row in enumerate(records):
        row["sequence_no"] = sequence_no
        row["record_id"] = f"record-{sequence_no}"
        row["recorded_at_ms"] = 1_800_000_000_000 + sequence_no * 1000
        if row["record_type"] == "RUN_COMPLETED":
            row["payload"]["integrity_root_sha256"] = previous
        row["integrity"] = {
            "canonical_payload_sha256": canonical_sha256(row["payload"]),
            "previous_record_sha256": previous,
        }
        row["integrity"]["record_sha256"] = canonical_sha256(row)
        previous = row["integrity"]["record_sha256"]
    return records


def _validate_reconciled_gate_rows_with_journal_v2(event, manifest, gate_rows, source_events):
    run_id = "HES-TEST-RUN"
    decision_candle_id = event["decision_candle_id"]
    evaluation_ordinal = event["evaluation_ordinal"]
    occurrence_key = occurrence_key_v2(
        run_id=run_id, adapter_id=manifest["adapter_id"],
        adapter_version=manifest["adapter_version"],
        decision_candle_id=decision_candle_id,
        evaluation_ordinal=evaluation_ordinal,
    )
    assert occurrence_key == event["candidate_occurrence_key"]
    selection_hash = event["evaluation_selection_manifest_sha256"]
    gate_manifest = []
    for entry in manifest["entries"]:
        gate = {
            "check_id": entry["check_id"],
            "check_version": entry["check_version"],
            "ordinal": entry["ordinal"],
            "provenance_namespace": entry["provenance_namespace"],
            "conditional": entry["conditional"],
            "cardinality": entry["cardinality"],
        }
        if entry["cardinality"] == "MANY":
            gate["loop_id"] = entry["loop_id"]
            gate["loop_index_order"] = entry["loop_index_order"]
        gate_manifest.append(gate)
    body = {
        "run_id": run_id,
        "journal_schema_version": JOURNAL_V2_SCHEMA_VERSION,
        "validator_id": JOURNAL_V2_VALIDATOR_ID,
        "adapter_id": manifest["adapter_id"],
        "adapter_version": manifest["adapter_version"],
        "source_timestamp_unit": "UNIX_EPOCH_SECONDS_INTEGER",
        "selection_manifest_sha256": selection_hash,
        "selected_occurrences": [{
            "decision_candle_id": decision_candle_id,
            "evaluation_ordinal": evaluation_ordinal,
            "occurrence_key": occurrence_key,
        }],
        "gate_manifest": gate_manifest,
    }
    run_manifest = {**body, "manifest_sha256": canonical_sha256(body)}
    source_time = source_events[0]["source_event_time_s"]
    records = [_journal_v2_row(run_id, "RUN_STARTED", 0, {
        "run_manifest_sha256": canonical_sha256(run_manifest),
    }, source_time)]
    records.append(_journal_v2_row(run_id, "OCCURRENCE_OBSERVED", len(records), {
        "occurrence_key": occurrence_key,
        "evaluation_ordinal": evaluation_ordinal,
        "decision_candle_id": decision_candle_id,
        "selection_manifest_sha256": selection_hash,
        "candidate_event_id": None,
        "source_event_time_s": source_time,
    }, source_time))
    source_by_id = {row["event_id"]: row for row in source_events}
    for gate in gate_rows:
        payload = {
            "occurrence_key": occurrence_key,
            "check_id": gate["check_id"],
            "check_version": gate["check_version"],
            "ordinal": gate["ordinal"],
            "provenance_namespace": gate["provenance_namespace"],
            "status": gate["status"],
            "source_trace_ref": gate["source_trace_ref"],
            "source_evaluation_ordinal": gate["source_evaluation_ordinal"],
            "input_evidence_sha256": gate["input_evidence_sha256"],
            "source_event_time_s": gate["source_event_time_s"],
        }
        if "source_loop_index" in gate:
            payload["source_loop_index"] = gate["source_loop_index"]
        if gate["status"] == "NOT_EVALUATED":
            proof = source_by_id[gate["source_trace_ref"]]
            if proof["event_type"] == "BRANCH_DECIDED":
                payload["not_evaluated_reason"] = "BRANCH_NOT_ENTERED:" + proof["branch_id"]
            else:
                payload["not_evaluated_reason"] = "SHORT_CIRCUITED_BY:" + proof.get("loop_id", "SOURCE_LOOP")
        if gate["status"] == "NOT_APPLICABLE":
            payload["not_applicable_reason"] = gate["not_applicable_reason"]
        records.append(_journal_v2_row(
            run_id, "GATE_EVALUATED", len(records), payload, gate["source_event_time_s"],
        ))
    disposition = {
        "NO_TRADE": "NO_TRADE",
        "REJECTED": "REJECTED",
        "CANDIDATE": "CANDIDATE_EMITTED",
    }[event["event_type"]]
    candidate_event_id = None
    if event["event_type"] == "CANDIDATE":
        candidate_event_id = event.get("candidate_event_id")
        assert isinstance(candidate_event_id, str) and candidate_event_id
        records.append(_journal_v2_row(
            run_id, "CANDIDATE_OBSERVED", len(records), {
                "occurrence_key": occurrence_key,
                "source_event_time_s": event["event_time"],
            }, event["event_time"], candidate_event_id=candidate_event_id,
        ))
    records.append(_journal_v2_row(run_id, "OCCURRENCE_FINALIZED", len(records), {
        "occurrence_key": occurrence_key,
        "disposition": disposition,
        "decision_authority": "ADAPTER_REPLAY_SIMULATION",
        "mother_decision": "NOT_PRESENT",
        "candidate_event_id": candidate_event_id,
        "source_event_type": event["event_type"],
        "source_reason_code": event.get("reason_code") or "SOURCE_EVENT_NO_REASON",
        "source_event_time_s": event["event_time"],
    }, event["event_time"]))
    records.append(_journal_v2_row(run_id, "RUN_COMPLETED", len(records), {
        "occurrence_count": 1,
        "candidate_count": 1 if event["event_type"] == "CANDIDATE" else 0,
        "gate_record_count": len(gate_rows),
        "integrity_root_sha256": "",
    }, event["event_time"]))
    return validate_journal_v2(_seal_journal_v2(records), run_manifest=run_manifest)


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
    journal = _validate_reconciled_gate_rows_with_journal_v2(
        event, adapter_manifest, reconciled["journal_gate_rows"], adapter_events,
    )
    assert journal["valid"] is True
    assert journal["gate_record_count"] == len(adapter_entries)
    assert any(row["status"] == "NOT_APPLICABLE" for row in reconciled["journal_gate_rows"])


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
    journal = _validate_reconciled_gate_rows_with_journal_v2(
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
            assert applicability["controller_identity"]["check_id"] == "CANDIDATE_CONSTRUCTION_ATTEMPTED"
            assert applicability["controller_result"] == "FAIL"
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
            journal_result = _validate_reconciled_gate_rows_with_journal_v2(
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
