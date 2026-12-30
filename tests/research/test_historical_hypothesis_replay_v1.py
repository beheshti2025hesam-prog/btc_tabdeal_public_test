import json
from pathlib import Path

import pytest

from research.historical_replay_journal_validator_v1 import (
    build_evaluation_selection_manifest_v1,
    candidate_occurrence_key_v1,
    evaluation_ordinal_map_v1,
)

from research.historical_hypothesis_replay_v1 import (
    ALLOWED_ADAPTERS, ChronologicalSplit, HYPOTHESIS_SCHEMA,
    canonical_sha256, freeze_hypothesis, inventory_candle_jsonl, run_historical_replay,
    validate_splits, verify_event_chain,
)


def _hyp(adapter="blackbox_range_v2"):
    return freeze_hypothesis({
        "schema": HYPOTHESIS_SCHEMA, "hypothesis_id": "RANGE-MOTIF-001",
        "hypothesis_version": "1", "source_system": "BLACKBOX",
        "adapter_id": adapter, "status": "DISCOVERED",
        "definition": {"regime": "RANGE", "feature": "choppiness_14", "operator": "gte", "value": 58},
        "source_hashes": {"range_snapshots": "a" * 64},
    })


def _write_dataset(root, rows):
    path = root / "candles.jsonl"
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return path


def _rows(n=8):
    return [{
        "schema": "hes_global_candle_v1", "source": "gateio_public_spot",
        "symbol": "BTC_USDT", "timeframe": "15m", "closed": True,
        "open_time": 1_700_000_000 + i * 900,
        "open": 100.0, "high": 102.0, "low": 99.0, "close": 101.0, "volume": 10.0,
    } for i in range(n)]


def _manifest(tmp_path, rows, max_rows=8, access_class="DEVELOPMENT"):
    _write_dataset(tmp_path, rows)
    return inventory_candle_jsonl(
        tmp_path, "candles.jsonl", dataset_id="gateio-btc-15m-test",
        venue="gateio_public_spot", market="SPOT", symbol="BTC_USDT",
        timeframe="15m", timeframe_seconds=900, access_class=access_class,
        max_rows=max_rows,
    )


def _range_occurrence_adapter(selected, frozen, split):
    context = frozen["_replay_context"]
    policy = context["selection_policy"]
    stride = policy["stride_bars"]
    decision_open_times = [
        int(row.get("open_time", row.get("timestamp")))
        for offset, row in enumerate(selected)
        if offset % stride == 0
        and int(row.get("open_time", row.get("timestamp"))) + 900 < split.end_open_time_exclusive
    ]
    selection = build_evaluation_selection_manifest_v1(
        dataset_manifest_sha256=context["dataset_manifest_sha256"],
        split_id=split.split_id,
        split_start_open_time_inclusive=split.start_open_time,
        split_end_open_time_exclusive=split.end_open_time_exclusive,
        timeframe="15m",
        timeframe_seconds=900,
        selection_policy=policy,
        selected_decision_candle_ids=[str(stamp) for stamp in decision_open_times],
    )
    ordinals = evaluation_ordinal_map_v1([str(stamp) for stamp in decision_open_times])
    return [
        {
            "event_type": "NO_TRADE",
            "event_time": stamp + 900,
            "reason_code": "FIXTURE_NO_TRADE",
            "decision_candle_id": str(stamp),
            "evaluation_ordinal": ordinal,
            "candidate_occurrence_key": candidate_occurrence_key_v1(
                run_id=context["run_id"],
                adapter_id="blackbox_range_v2",
                adapter_version="blackbox_range_v2",
                decision_candle_id=str(stamp),
                evaluation_ordinal=ordinal,
            ),
            "evaluation_selection_manifest_sha256": selection["manifest_sha256"],
        }
        for stamp in decision_open_times
        for ordinal in [ordinals[str(stamp)]]
    ]


def test_inventory_hashes_only_authorized_prefix_and_preserves_sealed_tail(tmp_path):
    rows = _rows(9)
    rows[8]["open_time"] = 1_735_689_600
    _write_dataset(tmp_path, rows)
    selected, manifest = inventory_candle_jsonl(
        tmp_path, "candles.jsonl", dataset_id="prefix-only",
        venue="gateio_public_spot", market="SPOT", symbol="BTC_USDT",
        timeframe="15m", timeframe_seconds=900, access_class="DEVELOPMENT", max_rows=8,
    )
    assert len(selected) == manifest.row_count == 8
    assert manifest.last_open_time == rows[7]["open_time"]
    assert manifest.authorized_prefix_rows_only is True


@pytest.mark.parametrize("mutation,expected", [
    ("closed", "DATASET_UNCLOSED_CANDLE"),
    ("gap", "DATASET_GAP_OR_NONCHRONOLOGICAL_ORDER"),
    ("duplicate", "DATASET_DUPLICATE_CANDLE"),
    ("bad_ohlc", "DATASET_OHLCV_INVALID"),
])
def test_inventory_fails_closed_on_bad_candles(tmp_path, mutation, expected):
    rows = _rows()
    if mutation == "closed": rows[3]["closed"] = False
    if mutation == "gap": rows[3]["open_time"] += 900
    if mutation == "duplicate": rows[3]["open_time"] = rows[2]["open_time"]
    if mutation == "bad_ohlc": rows[3]["high"] = 90
    _write_dataset(tmp_path, rows)
    with pytest.raises(ValueError, match=expected):
        inventory_candle_jsonl(
            tmp_path, "candles.jsonl", dataset_id="bad",
            venue="gateio_public_spot", market="SPOT", symbol="BTC_USDT",
            timeframe="15m", timeframe_seconds=900, access_class="DEVELOPMENT", max_rows=8,
        )


def test_hypothesis_freeze_rejects_outcome_leakage_and_unknown_adapter():
    raw = {
        "schema": HYPOTHESIS_SCHEMA, "hypothesis_id": "RANGE-MOTIF-001",
        "status": "DISCOVERED", "adapter_id": "blackbox_range_v2",
        "definition": {"feature": "x", "net_r": 2},
        "source_hashes": {"source": "a" * 64},
    }
    with pytest.raises(ValueError, match="HYPOTHESIS_OUTCOME_LABEL_LEAKAGE"):
        freeze_hypothesis(raw)
    with pytest.raises(ValueError, match="HYPOTHESIS_ID_OR_ADAPTER_INVALID"):
        freeze_hypothesis({**raw, "definition": {"feature": "x"}, "adapter_id": "python:arbitrary.import"})


def test_adapter_allowlist_is_closed():
    assert ALLOWED_ADAPTERS == {"sde_wave02_v2", "blackbox_range_v2", "blackbox_indicator_v1", "dst01_donchian_trend_v1"}


def test_split_purge_rejects_overlap():
    with pytest.raises(ValueError, match="REPLAY_SPLIT_PURGE_OVERLAP"):
        validate_splits([
            ChronologicalSplit("dev", 0, 100, "DEVELOPMENT", 20),
            ChronologicalSplit("val", 110, 200, "VALIDATION", 0),
        ])


def test_replay_logs_no_trade_and_is_idempotent(tmp_path):
    rows, manifest = _manifest(tmp_path, _rows())
    hypothesis = _hyp("blackbox_indicator_v1")
    splits = [ChronologicalSplit("dev", rows[0]["open_time"], rows[-1]["open_time"] + 900, "DEVELOPMENT", 0)]

    adapter_calls = []
    def adapter(selected, frozen, split):
        adapter_calls.append(1)
        return [
            {"event_type": "NO_TRADE", "event_time": selected[0]["open_time"], "reason_code": "REGIME_MISMATCH"},
            {"event_type": "CANDIDATE", "event_time": selected[1]["open_time"]},
            {"event_type": "REJECTED", "event_time": selected[2]["open_time"], "reason_code": "COST_STRESS_FAIL"},
        ]

    adapters = {"blackbox_indicator_v1": adapter}
    first = run_historical_replay(
        frozen_hypothesis=hypothesis, rows=rows, manifest=manifest,
        splits=splits, adapters=adapters, output_dir=tmp_path / "runs",
    )
    second = run_historical_replay(
        frozen_hypothesis=hypothesis, rows=rows, manifest=manifest,
        splits=splits, adapters={"blackbox_indicator_v1": lambda *_: pytest.fail("adapter must not rerun for verified immutable output")},
        output_dir=tmp_path / "runs",
    )
    assert first["event_counts"] == {"CANDIDATE": 1, "NO_TRADE": 1, "REJECTED": 1}
    assert first["split_exit_close_policy"] == "ALLOW_EXIT_CANDLE_CLOSE_EQUAL_TO_SPLIT_END_V1"
    assert second["idempotent_replay"] is True
    assert adapter_calls == [1]
    ledger_path = tmp_path / "runs" / f"{first['run_id']}.events.jsonl"
    events = [json.loads(line) for line in ledger_path.read_text().splitlines()]
    assert verify_event_chain(events)[0] == 3
    assert all(e["risk_gate_bypass"] is False and e["execution_enabled"] is False for e in events)
    tampered_events = [json.loads(line) for line in ledger_path.read_text().splitlines()]
    tampered_events[0]["reason_code"] = "TAMPERED_AFTER_COMMIT"
    ledger_path.write_text("".join(json.dumps(event) + "\n" for event in tampered_events), encoding="utf-8")
    with pytest.raises(ValueError, match="REPLAY_LEDGER_EVENT_HASH_MISMATCH"):
        run_historical_replay(
            frozen_hypothesis=hypothesis, rows=rows, manifest=manifest,
            splits=splits, adapters={"blackbox_indicator_v1": lambda *_: pytest.fail("corrupt ledger must fail closed")},
            output_dir=tmp_path / "runs",
        )


def test_replay_rejects_authority_escalation(tmp_path):
    rows, manifest = _manifest(tmp_path, _rows())
    with pytest.raises(ValueError, match="REPLAY_AUTHORITY_ESCALATION"):
        run_historical_replay(
            frozen_hypothesis=_hyp("blackbox_indicator_v1"), rows=rows, manifest=manifest,
            splits=[ChronologicalSplit("dev", rows[0]["open_time"], rows[-1]["open_time"] + 900, "DEVELOPMENT", 0)],
            adapters={"blackbox_indicator_v1": lambda *_: [{
                "event_type": "CANDIDATE", "event_time": rows[0]["open_time"], "execution_enabled": True,
            }]}, output_dir=tmp_path / "runs",
        )


def test_mixed_dataset_authorization_keeps_development_and_exploratory_splits_distinct(tmp_path):
    rows, manifest = _manifest(
        tmp_path, _rows(), access_class="MIXED_DEVELOPMENT_EXPLORATORY",
    )
    hypothesis = _hyp("blackbox_indicator_v1")
    splits = [
        ChronologicalSplit("dev", rows[0]["open_time"], rows[4]["open_time"], "DEVELOPMENT", 0),
        ChronologicalSplit("explore", rows[4]["open_time"], rows[-1]["open_time"] + 900, "EXPLORATORY", 0),
    ]
    result = run_historical_replay(
        frozen_hypothesis=hypothesis, rows=rows, manifest=manifest, splits=splits,
        adapters={"blackbox_indicator_v1": lambda *_: []}, output_dir=tmp_path / "mixed-runs",
    )
    assert result["event_count"] == 0
    assert result["evidence_class"] == "HISTORICAL_RESEARCH_SIMULATION"


def test_development_manifest_cannot_be_relabelled_as_exploratory(tmp_path):
    rows, manifest = _manifest(tmp_path, _rows(), access_class="DEVELOPMENT")
    split = ChronologicalSplit("explore", rows[0]["open_time"], rows[-1]["open_time"] + 900, "EXPLORATORY", 0)
    with pytest.raises(ValueError, match="REPLAY_SPLIT_ROLE_EXCEEDS_DATASET_AUTHORIZATION"):
        run_historical_replay(
            frozen_hypothesis=_hyp("blackbox_indicator_v1"), rows=rows, manifest=manifest, splits=[split],
            adapters={"blackbox_indicator_v1": lambda *_: []}, output_dir=tmp_path / "invalid-role",
        )


def test_runner_accepts_resolved_exit_close_equal_to_split_end(tmp_path):
    rows, manifest = _manifest(tmp_path, _rows())
    split_end = rows[-1]["open_time"] + manifest.timeframe_seconds
    split = ChronologicalSplit("dev", rows[0]["open_time"], split_end, "DEVELOPMENT", 0)

    def adapter(selected, frozen, selected_split):
        return [
            {"event_type": "CANDIDATE", "event_time": rows[5]["open_time"]},
            {"event_type": "ENTRY", "event_time": rows[6]["open_time"]},
            {
                "event_type": "RESOLVED", "event_time": rows[7]["open_time"],
                "exit_time": split_end, "exit_reason": "TIME",
            },
        ]

    result = run_historical_replay(
        frozen_hypothesis=_hyp("blackbox_indicator_v1"), rows=rows, manifest=manifest,
        splits=[split], adapters={"blackbox_indicator_v1": adapter},
        output_dir=tmp_path / "option-a-accepted",
    )
    ledger = tmp_path / "option-a-accepted" / f"{result['run_id']}.events.jsonl"
    events = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines()]
    resolved = [event for event in events if event["event_type"] == "RESOLVED"]
    assert len(resolved) == 1
    assert resolved[0]["event_time"] < split_end
    assert resolved[0]["exit_time"] == split_end


def test_runner_rejects_resolved_exit_close_after_split_end(tmp_path):
    rows, manifest = _manifest(tmp_path, _rows())
    split_end = rows[-1]["open_time"] + manifest.timeframe_seconds
    split = ChronologicalSplit("dev", rows[0]["open_time"], split_end, "DEVELOPMENT", 0)

    def adapter(selected, frozen, selected_split):
        return [
            {"event_type": "RESOLVED", "event_time": rows[7]["open_time"],
             "exit_time": split_end + manifest.timeframe_seconds, "exit_reason": "TIME"},
        ]

    with pytest.raises(ValueError, match="REPLAY_RESOLVED_EXIT_CLOSE_OUTSIDE_SPLIT"):
        run_historical_replay(
            frozen_hypothesis=_hyp("blackbox_indicator_v1"), rows=rows, manifest=manifest,
            splits=[split], adapters={"blackbox_indicator_v1": adapter},
            output_dir=tmp_path / "option-a-reject-after-end",
        )

def test_replay_report_binds_dataset_identity_to_immutable_run_id(tmp_path):
    rows, manifest = _manifest(tmp_path, _rows())
    hypothesis = _hyp("blackbox_indicator_v1")
    split = ChronologicalSplit(
        "dev", rows[0]["open_time"], rows[-1]["open_time"] + 900, "DEVELOPMENT", 0
    )
    report = run_historical_replay(
        frozen_hypothesis=hypothesis, rows=rows, manifest=manifest,
        splits=[split], adapters={"blackbox_indicator_v1": lambda *_: []},
        output_dir=tmp_path / "dataset-identity-runs",
    )
    identity = {
        "venue": manifest.venue,
        "market": manifest.market,
        "symbol": manifest.symbol,
        "timeframe": manifest.timeframe,
        "timeframe_seconds": manifest.timeframe_seconds,
    }
    assert report["dataset_identity"] == identity
    run_material = {
        "schema": report["schema"],
        "hypothesis_sha256": hypothesis["hypothesis_sha256"],
        "dataset_manifest_sha256": manifest.manifest_sha256,
        "dataset_identity": identity,
        "splits": [{
            "split_id": split.split_id,
            "start_open_time": split.start_open_time,
            "end_open_time_exclusive": split.end_open_time_exclusive,
            "role": split.role,
            "purge_seconds": split.purge_seconds,
        }],
        "adapter_id": "blackbox_indicator_v1",
        "split_exit_close_policy": report["split_exit_close_policy"],
        "evaluation_selection_policy": report["evaluation_selection_policy"],
    }
    assert report["run_id"] == "HES-REPLAY-" + canonical_sha256(run_material)[:24]



def test_range_runner_recomputes_occurrence_keys_and_selection_manifest(tmp_path):
    rows, manifest = _manifest(tmp_path, _rows())
    split = ChronologicalSplit(
        "dev", rows[0]["open_time"], rows[-1]["open_time"] + 900, "DEVELOPMENT", 0
    )
    report = run_historical_replay(
        frozen_hypothesis=_hyp(), rows=rows, manifest=manifest,
        splits=[split], adapters={"blackbox_range_v2": _range_occurrence_adapter},
        output_dir=tmp_path / "range-occurrence-runs",
    )
    ledger = tmp_path / "range-occurrence-runs" / f"{report['run_id']}.events.jsonl"
    events = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines()]
    assert report["evaluation_selection_row_count_by_split"] == {"dev": len(rows) - 1}
    selection_hash = report["evaluation_selection_manifest_sha256_by_split"]["dev"]
    assert [event["decision_candle_id"] for event in events] == [
        str(row["open_time"]) for row in rows[:-1]
    ]
    assert [event["evaluation_ordinal"] for event in events] == list(range(len(rows) - 1))
    assert all(event["evaluation_selection_manifest_sha256"] == selection_hash for event in events)
    assert all(
        event["candidate_occurrence_key"] == candidate_occurrence_key_v1(
            run_id=report["run_id"],
            adapter_id="blackbox_range_v2",
            adapter_version="blackbox_range_v2",
            decision_candle_id=event["decision_candle_id"],
            evaluation_ordinal=event["evaluation_ordinal"],
        )
        for event in events
    )


@pytest.mark.parametrize(("mutation", "expected"), [
    ("occurrence_key", "RANGE_REPLAY_OCCURRENCE_KEY_MISMATCH"),
    ("selection_hash", "RANGE_REPLAY_SELECTION_MANIFEST_HASH_MISMATCH"),
    ("missing_row", "RANGE_REPLAY_DECISION_SELECTION_COVERAGE_MISMATCH"),
])
def test_range_runner_rejects_tampered_or_incomplete_occurrence_provenance(
    tmp_path, mutation, expected,
):
    rows, manifest = _manifest(tmp_path, _rows())
    split = ChronologicalSplit(
        "dev", rows[0]["open_time"], rows[-1]["open_time"] + 900, "DEVELOPMENT", 0
    )

    def tampered_adapter(selected, frozen, current_split):
        events = _range_occurrence_adapter(selected, frozen, current_split)
        if mutation == "occurrence_key":
            events[0]["candidate_occurrence_key"] = "0" * 64
        elif mutation == "selection_hash":
            events[0]["evaluation_selection_manifest_sha256"] = "0" * 64
        else:
            events.pop()
        return events

    with pytest.raises(ValueError, match=expected):
        run_historical_replay(
            frozen_hypothesis=_hyp(), rows=rows, manifest=manifest,
            splits=[split], adapters={"blackbox_range_v2": tampered_adapter},
            output_dir=tmp_path / "tampered-range-occurrence",
        )
    assert not list((tmp_path / "tampered-range-occurrence").glob("*.events.jsonl"))

