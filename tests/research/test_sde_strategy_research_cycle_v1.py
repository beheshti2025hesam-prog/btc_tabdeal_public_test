from __future__ import annotations
import json
import pytest
from research.sde_strategy_research_cycle_v1 import HashChainQueue, blackbox_research_packet, build_shared_replay_hypothesis, enqueue_hypothesis, freeze_intake, generate_bounded_variants, ingest_discovered_hypotheses, run_queued_hypotheses, score_research_evidence
from research.blackbox_range_replay_adapter_v1 import _motif_matches
from research.historical_replay_journal_validator_v1 import (
    build_evaluation_selection_manifest_v1,
    candidate_occurrence_key_v1,
    evaluation_ordinal_map_v1,
)
H = "a"*64
BASE = {"hypothesis_id":"SDE-RANGE-001","hypothesis_version":"1","intake_source":"MANUAL","adapter_id":"sde_wave02_v2","definition":{"family_id":"range","threshold":0.5},"source_hashes":{"dataset":H,"strategy":"b"*64}}

def _range_no_trade_fixture_adapter(selected, frozen, split):
    context = frozen["_replay_context"]
    policy = context["selection_policy"]
    stride = policy["stride_bars"]
    stamps = [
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
        timeframe="15m", timeframe_seconds=900,
        selection_policy=policy,
        selected_decision_candle_ids=[str(stamp) for stamp in stamps],
    )
    ordinals = evaluation_ordinal_map_v1([str(stamp) for stamp in stamps])
    return [
        {
            "event_type": "NO_TRADE", "event_time": stamp + 900,
            "reason_code": "FIXTURE_NO_SIGNAL",
            "decision_candle_id": str(stamp), "evaluation_ordinal": ordinals[str(stamp)],
            "candidate_occurrence_key": candidate_occurrence_key_v1(
                run_id=context["run_id"], adapter_id="blackbox_range_v2",
                adapter_version="blackbox_range_v2",
                decision_candle_id=str(stamp), evaluation_ordinal=ordinals[str(stamp)],
            ),
            "evaluation_selection_manifest_sha256": selection["manifest_sha256"],
        }
        for stamp in stamps
    ]

def test_manual_and_internal_auto_share_one_frozen_contract():
    manual=freeze_intake(BASE); auto=freeze_intake({**BASE,"intake_source":"AUTO_MARKET","hypothesis_id":"AUTO-001"})
    assert manual["status"]==auto["status"]=="PREREGISTERED" and manual["preregistration_sha256"]
    assert manual["research_only"] and not manual["execution_enabled"]

def test_rejects_outcome_label_leakage():
    with pytest.raises(ValueError,match="LABEL_LEAKAGE"): freeze_intake({**BASE,"definition":{"threshold":1,"win_rate":0.99}})

def test_variants_are_bounded_immutable_and_linked():
    range_parent = freeze_intake({
        **BASE,
        "adapter_id": "blackbox_range_v2",
        "definition": {
            "family_id": "range_mean_reversion", "regime": "RANGE",
            "feature": "choppiness_14", "operator": "gte", "value": 58.0,
        },
    })
    variants = generate_bounded_variants(range_parent, {"value": [56.0, 58.0, 60.0]})
    assert len(variants) == 3
    assert [v["definition"]["value"] for v in variants] == [56.0, 58.0, 60.0]
    assert all(v["parent_hypothesis_sha256"] == range_parent["hypothesis_sha256"] for v in variants)
    assert range_parent["definition"]["value"] == 58.0
    with pytest.raises(ValueError, match="CAP_EXCEEDED"):
        generate_bounded_variants(range_parent, {"value": list(range(9))}, max_variants=8)


def test_optimizer_rejects_sde_parameters_the_adapter_does_not_consume():
    parent = freeze_intake(BASE)
    with pytest.raises(ValueError, match="NOT_CONSUMED_BY_ADAPTER"):
        generate_bounded_variants(parent, {"threshold": [0.4, 0.6]})


def test_indicator_intake_is_rejected_until_native_replay_adapter_exists():
    with pytest.raises(ValueError, match="ADAPTER_INVALID"):
        freeze_intake({
            **BASE, "adapter_id": "blackbox_indicator_v1",
            "definition": {"indicator": "rsi", "threshold": 50.0},
        })


def test_range_variant_values_are_schema_bounded():
    parent = freeze_intake({
        **BASE, "adapter_id": "blackbox_range_v2",
        "definition": {
            "regime": "RANGE", "feature": "choppiness_14",
            "operator": "gte", "value": 58.0, "bucket": "Q4",
            "evaluation_stride_bars": 1,
        },
    })
    invalid_axes = [
        ("regime", "BULL"),
        ("bucket", "Q5"),
        ("operator", "python"),
        ("evaluation_stride_bars", 5),
        ("evaluation_stride_bars", True),
        ("feature", ""),
    ]
    for key, invalid in invalid_axes:
        with pytest.raises(ValueError, match="SDE_OPTIMIZER_"):
            generate_bounded_variants(parent, {key: [invalid]})


def test_each_range_variant_axis_changes_the_frozen_motif_predicate():
    base_definition = {
        "regime": "RANGE", "feature": "choppiness_14",
        "operator": "gte", "value": 58.0, "bucket": "Q4",
        "quantile_cutoffs_frozen_on_discovery_window": [40.0, 50.0, 60.0],
    }
    parent = freeze_intake({
        **BASE, "adapter_id": "blackbox_range_v2", "definition": base_definition,
    })
    features = {"choppiness_14": 61.0, "range_width_atr": 3.0}

    def variant_for(key, value):
        return generate_bounded_variants(parent, {key: [value]})[0]["definition"]

    assert _motif_matches(features, base_definition, "RANGE")
    assert not _motif_matches(features, variant_for("regime", "NO_TRADE"), "RANGE")
    assert not _motif_matches(features, variant_for("feature", "range_width_atr"), "RANGE")
    assert not _motif_matches(features, variant_for("bucket", "Q3"), "RANGE")
    assert not _motif_matches(features, variant_for("operator", "lte"), "RANGE")
    assert not _motif_matches(features, variant_for("value", 62.0), "RANGE")
    assert parent["definition"] == base_definition

def test_optimizer_cannot_add_unknown_parameter():
    with pytest.raises(ValueError,match="NOT_IN_DEFINITION"): generate_bounded_variants(freeze_intake(BASE),{"unknown":[1]})

def test_queue_idempotency_and_hash_chain(tmp_path):
    queue=HashChainQueue(tmp_path/"queue.jsonl"); hyp=freeze_intake(BASE)
    assert enqueue_hypothesis(queue,hyp)["event_sha256"]==enqueue_hypothesis(queue,hyp)["event_sha256"]
    queue.append("REPLAY_STARTED",{"hypothesis_sha256":hyp["hypothesis_sha256"]})
    assert [r["sequence"] for r in queue.read()]==[0,1]

def test_queue_detects_tampering(tmp_path):
    path=tmp_path/"queue.jsonl"; queue=HashChainQueue(path); enqueue_hypothesis(queue,freeze_intake(BASE))
    row=json.loads(path.read_text()); row["payload"]["hypothesis_id"]="tampered"; path.write_text(json.dumps(row)+"\n")
    with pytest.raises(ValueError,match="HASH_INVALID"): queue.read()

def test_rank_requires_verified_oos_costs_and_controls():
    evidence={"resolved_n":120,"wins":114,"mean_net_r":0.25,"profit_factor":1.8,"max_drawdown_r":3.0,"costs_verified":True,"independent_oos":True,"chronological_purged":True,"provenance_complete":True,"multiple_testing_adjusted":True}
    result=score_research_evidence(evidence)
    assert result["win_rate"]==pytest.approx(0.95) and result["research_eligible_for_comparison"] and not result["promotion_authorized"]
    assert "COSTS_UNVERIFIED" in score_research_evidence({**evidence,"costs_verified":False})["blockers"]

def test_win_rate_alone_does_not_make_evidence_eligible():
    evidence={"resolved_n":150,"wins":149,"mean_net_r":-0.1,"profit_factor":0.7,"max_drawdown_r":2.0,"costs_verified":True,"independent_oos":True,"chronological_purged":True,"provenance_complete":True,"multiple_testing_adjusted":True}
    result=score_research_evidence(evidence)
    assert not result["research_eligible_for_comparison"] and result["research_rank_score"] is None

def test_blackbox_packet_is_research_only_and_provenance_bound():
    hyp=freeze_intake(BASE); report={"evidence_class":"HISTORICAL_RESEARCH_SIMULATION","run_id":"run-1","report_sha256":"c"*64,"events_sha256":"d"*64}
    packet=blackbox_research_packet(hyp,report,{"screen":"development-only"})
    assert packet["blackbox_consumption_mode"]=="RESEARCH_REFERENCE_ONLY" and packet["evidence_class"]=="FAMILY_RESEARCH"
    assert not packet["training_eligible"] and not packet["execution_enabled"]


def test_frozen_intake_bridges_to_canonical_shared_replay_contract():
    from research.historical_hypothesis_replay_v1 import HYPOTHESIS_SCHEMA
    record = {**BASE, "adapter_id": "blackbox_range_v2",
              "definition": {"family_id": "range_mean_reversion", "regime": "RANGE",
                             "feature": "choppiness_14", "operator": "gte", "value": 0.2}}
    frozen = freeze_intake(record)
    replay = build_shared_replay_hypothesis(frozen)
    assert replay["schema"] == HYPOTHESIS_SCHEMA
    assert replay["adapter_id"] == "blackbox_range_v2"
    assert replay["research_only"] and not replay["execution_enabled"]


def test_sde_bridge_rejects_unregistered_strategy_identifier():
    frozen = freeze_intake({**BASE, "definition": {"sde_hypothesis_id": "UNREGISTERED"}})
    with pytest.raises(ValueError, match="NOT_IN_FROZEN_REGISTRY"):
        build_shared_replay_hypothesis(frozen)


def test_internal_discoveries_flow_through_same_queue_contract(tmp_path):
    queue = HashChainQueue(tmp_path / "discoveries.jsonl")
    rows = ingest_discovered_hypotheses(
        queue,
        [{"hypothesis_id": "BB-RANGE-MOTIF-1",
          "feature_definition": {"family_id": "range_mean_reversion", "regime": "RANGE",
                                "feature": "choppiness_14", "operator": "gte", "value": 0.4}}],
        intake_source="AUTO_MARKET", adapter_id="blackbox_range_v2",
        source_hashes={"discovery_sidecar": "e" * 64},
        multiple_testing_family="BB-RANGE-2026-12",
    )
    assert len(rows) == 1
    assert rows[0]["payload"]["intake_source"] == "AUTO_MARKET"
    assert len(queue.read()) == 1


def test_identical_intake_is_content_address_deterministic():
    assert freeze_intake(BASE)["hypothesis_sha256"] == freeze_intake(BASE)["hypothesis_sha256"]


def test_invalid_discovery_batch_does_not_partially_enqueue(tmp_path):
    queue = HashChainQueue(tmp_path / "atomic-batch.jsonl")
    discoveries = [
        {"hypothesis_id": "GOOD-1", "definition": {"family_id": "range", "value": 0.3}},
        {"hypothesis_id": "", "definition": {"family_id": "range", "value": 0.4}},
    ]
    with pytest.raises(ValueError, match="RECORD_INCOMPLETE"):
        ingest_discovered_hypotheses(
            queue, discoveries, intake_source="AUTO_MARKET",
            adapter_id="blackbox_range_v2", source_hashes={"discovery": "f" * 64},
            multiple_testing_family="range-discovery",
        )
    assert queue.read() == []


def test_queue_dispatches_to_real_shared_replay_and_resumes_idempotently(tmp_path, monkeypatch):
    import research.sde_strategy_research_cycle_v1 as sde_cycle
    from pathlib import Path
    checked_disk_paths = []
    real_available_disk_bytes = sde_cycle._available_disk_bytes

    def track_disk_path(path):
        checked_disk_paths.append(Path(path))
        return real_available_disk_bytes(path)

    monkeypatch.setattr(sde_cycle, "_available_disk_bytes", track_disk_path)
    from research.historical_hypothesis_replay_v1 import ChronologicalSplit, DatasetManifest
    queue = HashChainQueue(tmp_path / "dispatch.jsonl")
    record = {
        "hypothesis_id": "BB-RANGE-QUEUE-1", "intake_source": "MANUAL",
        "adapter_id": "blackbox_range_v2",
        "definition": {"family_id": "range_mean_reversion", "regime": "RANGE",
                       "feature": "choppiness_14", "operator": "gte", "value": 0.3},
        "source_hashes": {"dataset": "a" * 64},
    }
    hypothesis = freeze_intake(record)
    enqueue_hypothesis(queue, hypothesis)
    rows = [{"open_time": i * 900, "closed": True} for i in range(3)]
    manifest = DatasetManifest(
        schema="hes_historical_dataset_manifest_v1", dataset_id="tiny-test",
        venue="fixture", market="SPOT", symbol="BTC_TEST", timeframe="15m",
        timeframe_seconds=900, access_class="DEVELOPMENT",
        first_open_time=0, last_open_time=1800, row_count=3, closed_rows=3,
        duplicate_count=0, gap_count=0, invalid_ohlcv_count=0,
        authorized_prefix_rows_only=True, source_prefix_sha256="b" * 64,
        manifest_sha256="c" * 64,
    )
    split = ChronologicalSplit("development", 0, 10800, "DEVELOPMENT", 0)
    adapter_calls = []

    def adapter(selected, frozen, current_split):
        adapter_calls.append(frozen["hypothesis_id"])
        return _range_no_trade_fixture_adapter(selected, frozen, current_split)

    output_dir = tmp_path / "runs"
    output_dir.mkdir()
    original_append = queue.append
    fail_completion_once = {"armed": True}

    def simulate_crash_before_completion_marker(event_type, payload):
        if event_type == "REPLAY_COMPLETED" and fail_completion_once["armed"]:
            fail_completion_once["armed"] = False
            raise RuntimeError("SIMULATED_CRASH_BEFORE_QUEUE_COMPLETION")
        return original_append(event_type, payload)

    monkeypatch.setattr(queue, "append", simulate_crash_before_completion_marker)
    with pytest.raises(RuntimeError, match="SIMULATED_CRASH_BEFORE_QUEUE_COMPLETION"):
        run_queued_hypotheses(queue, rows=rows, manifest=manifest, splits=[split],
            adapters={"blackbox_range_v2": adapter}, output_dir=output_dir)

    # The immutable replay outputs exist, but the queue has no completion marker.
    assert output_dir in checked_disk_paths
    assert [row["event_type"] for row in queue.read()] == [
        "HYPOTHESIS_ENQUEUED", "REPLAY_STARTED"]
    assert len(list(output_dir.rglob("*.report.json"))) == 1
    assert len(list(output_dir.rglob("*.events.jsonl"))) == 1
    assert len(adapter_calls) == 1

    # Restart: the shared runner verifies and reuses the immutable output,
    # then the queue records completion without invoking the adapter again.
    monkeypatch.setattr(queue, "append", original_append)
    resumed = run_queued_hypotheses(queue, rows=rows, manifest=manifest, splits=[split],
        adapters={"blackbox_range_v2": adapter}, output_dir=output_dir)
    assert len(resumed) == 1
    assert resumed[0]["evidence_class"] == "HISTORICAL_RESEARCH_SIMULATION"
    assert resumed[0]["idempotent_replay"] is True
    assert resumed[0]["performance_eligible"] is False
    assert len(adapter_calls) == 1
    assert [row["event_type"] for row in queue.read()] == [
        "HYPOTHESIS_ENQUEUED", "REPLAY_STARTED", "REPLAY_STARTED", "REPLAY_COMPLETED"]

    # A subsequent retry sees the completion marker and skips the run entirely.
    third = run_queued_hypotheses(queue, rows=rows, manifest=manifest, splits=[split],
        adapters={"blackbox_range_v2": adapter}, output_dir=output_dir)
    assert third == []
    assert len(queue.read()) == 4
    assert len(adapter_calls) == 1


def test_queue_storage_limits_fail_closed_without_pruning(tmp_path):
    path = tmp_path / "bounded.jsonl"
    queue = HashChainQueue(path, max_queue_bytes=4096, max_events=1,
                           max_event_bytes=4096, minimum_free_bytes=0)
    hypothesis = freeze_intake(BASE)
    first = enqueue_hypothesis(queue, hypothesis)
    original = path.read_bytes()
    assert enqueue_hypothesis(queue, hypothesis)["event_sha256"] == first["event_sha256"]
    with pytest.raises(ValueError, match="EVENT_COUNT_LIMIT"):
        queue.append("REPLAY_STARTED", {"hypothesis_sha256": hypothesis["hypothesis_sha256"]})
    assert path.read_bytes() == original


def test_queue_rejects_oversized_event_before_write(tmp_path):
    path = tmp_path / "event-cap.jsonl"
    queue = HashChainQueue(path, max_queue_bytes=4096, max_events=10,
                           max_event_bytes=300, minimum_free_bytes=0)
    with pytest.raises(ValueError, match="EVENT_SIZE_LIMIT"):
        enqueue_hypothesis(queue, freeze_intake(BASE))
    assert not path.exists() or path.read_bytes() == b""


def test_queue_rejects_when_free_space_reserve_is_reached(tmp_path):
    queue = HashChainQueue(tmp_path / "reserve.jsonl", minimum_free_bytes=10**30)
    with pytest.raises(ValueError, match="FREE_SPACE_RESERVE"):
        enqueue_hypothesis(queue, freeze_intake(BASE))
    assert queue.read() == []


def test_replay_output_budget_blocks_additional_runs(tmp_path):
    queue = HashChainQueue(tmp_path / "output-budget.jsonl", minimum_free_bytes=0)
    hypothesis = freeze_intake({**BASE, "adapter_id": "blackbox_range_v2",
        "definition": {"family_id": "range_mean_reversion", "regime": "RANGE",
                       "feature": "choppiness_14", "operator": "gte", "value": 0.3}})
    enqueue_hypothesis(queue, hypothesis)
    output = tmp_path / "runs"
    output.mkdir()
    (output / "existing.bin").write_bytes(b"x" * 20)
    with pytest.raises(ValueError, match="OUTPUT_STORAGE_LIMIT"):
        run_queued_hypotheses(queue, rows=[], manifest=None, splits=[],
            adapters={}, output_dir=output, minimum_free_bytes=0, max_output_bytes=10)


def test_replay_event_volume_is_bounded_before_ledger_write(tmp_path):
    from research.historical_hypothesis_replay_v1 import ChronologicalSplit, DatasetManifest
    queue = HashChainQueue(tmp_path / "event-limit.jsonl", minimum_free_bytes=0)
    record = {
        "hypothesis_id": "BB-RANGE-EVENT-LIMIT",
        "intake_source": "MANUAL",
        "adapter_id": "blackbox_range_v2",
        "definition": {"family_id": "range_mean_reversion", "regime": "RANGE",
                       "feature": "choppiness_14", "operator": "gte", "value": 0.3},
        "source_hashes": {"dataset": "a" * 64},
    }
    enqueue_hypothesis(queue, freeze_intake(record))
    rows = [{"open_time": i * 900, "closed": True} for i in range(3)]
    manifest = DatasetManifest(
        schema="hes_historical_dataset_manifest_v1", dataset_id="tiny-event-cap",
        venue="fixture", market="SPOT", symbol="BTC_TEST", timeframe="15m",
        timeframe_seconds=900, access_class="DEVELOPMENT",
        first_open_time=0, last_open_time=1800, row_count=3, closed_rows=3,
        duplicate_count=0, gap_count=0, invalid_ohlcv_count=0,
        authorized_prefix_rows_only=True, source_prefix_sha256="b" * 64,
        manifest_sha256="c" * 64,
    )
    split = ChronologicalSplit("development", 0, 10800, "DEVELOPMENT", 0)

    def adapter(selected, frozen, current_split):
        return _range_no_trade_fixture_adapter(selected, frozen, current_split)

    with pytest.raises(ValueError, match="EVENT_COUNT_LIMIT"):
        run_queued_hypotheses(queue, rows=rows, manifest=manifest, splits=[split],
            adapters={"blackbox_range_v2": adapter}, output_dir=tmp_path / "limited-runs",
            minimum_free_bytes=0, max_events_per_run=2)
    events = queue.read()
    assert [row["event_type"] for row in events] == [
        "HYPOTHESIS_ENQUEUED", "REPLAY_STARTED", "HYPOTHESIS_BLOCKED"]
    assert events[-1]["payload"]["reason_code"] == "SDE_REPLAY_EVENT_COUNT_LIMIT_EXCEEDED"


def test_dst01_adapter_can_be_frozen_but_has_no_optimizer_axes():
    from research.sde_strategy_research_cycle_v1 import (
        VARIANT_PARAMETER_ALLOWLIST, build_shared_replay_hypothesis, freeze_intake,
    )
    definition = {
        "entry": "DONCHIAN55_CLOSE_BREAKOUT_NEXT_OPEN",
        "stop": "FIXED_2X_SMA_TR20_FROM_ACTUAL_ENTRY",
        "exit": "OPPOSITE_DONCHIAN20_CLOSE_NEXT_OPEN",
        "collision": "STOP_FIRST_ADVERSE_GAP_OPEN",
        "position_policy": "ONE_POSITION_PER_SYMBOL_NO_PYRAMIDING",
    }
    frozen = freeze_intake({
        "hypothesis_id": "DST01-TEST", "intake_source": "MANUAL",
        "adapter_id": "dst01_donchian_trend_v1", "definition": definition,
        "source_hashes": {"source": "a" * 64},
    })
    shared = build_shared_replay_hypothesis(frozen)
    assert shared["adapter_id"] == "dst01_donchian_trend_v1"
    assert VARIANT_PARAMETER_ALLOWLIST["dst01_donchian_trend_v1"] == frozenset()
