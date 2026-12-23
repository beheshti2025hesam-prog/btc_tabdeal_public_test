from __future__ import annotations
import json
import pytest
from research.sde_strategy_research_cycle_v1 import HashChainQueue, blackbox_research_packet, build_shared_replay_hypothesis, enqueue_hypothesis, freeze_intake, generate_bounded_variants, ingest_discovered_hypotheses, run_queued_hypotheses, score_research_evidence
H = "a"*64
BASE = {"hypothesis_id":"SDE-RANGE-001","hypothesis_version":"1","intake_source":"MANUAL","adapter_id":"sde_wave02_v2","definition":{"family_id":"range","threshold":0.5},"source_hashes":{"dataset":H,"strategy":"b"*64}}

def test_manual_and_auto_share_one_frozen_contract():
    manual=freeze_intake(BASE); auto=freeze_intake({**BASE,"intake_source":"AUTO_EXTERNAL","hypothesis_id":"AUTO-001"})
    assert manual["status"]==auto["status"]=="PREREGISTERED" and manual["preregistration_sha256"]
    assert manual["research_only"] and not manual["execution_enabled"]

def test_rejects_outcome_label_leakage():
    with pytest.raises(ValueError,match="LABEL_LEAKAGE"): freeze_intake({**BASE,"definition":{"threshold":1,"win_rate":0.99}})

def test_variants_are_bounded_immutable_and_linked():
    parent=freeze_intake(BASE); variants=generate_bounded_variants(parent,{"threshold":[0.4,0.5,0.6]})
    assert len(variants)==3 and all(v["parent_hypothesis_sha256"]==parent["hypothesis_sha256"] for v in variants)
    assert parent["definition"]["threshold"]==0.5
    with pytest.raises(ValueError,match="CAP_EXCEEDED"): generate_bounded_variants(parent,{"threshold":list(range(9))},max_variants=8)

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


def _valid_sde_dataset():
    from research.historical_hypothesis_replay_v1 import ChronologicalSplit, DatasetManifest
    start = 1_609_459_200
    rows = [{"open_time": start + i * 14_400, "timestamp": start + i * 14_400, "closed": True} for i in range(4)]
    manifest = DatasetManifest(
        schema="hes_historical_dataset_manifest_v1", dataset_id="tiny-sde-4h",
        venue="gateio", market="SPOT", symbol="BTC_USDT", timeframe="4h",
        timeframe_seconds=14_400, access_class="DEVELOPMENT",
        first_open_time=start, last_open_time=start + 43_200, row_count=4, closed_rows=4,
        duplicate_count=0, gap_count=0, invalid_ohlcv_count=0,
        authorized_prefix_rows_only=True, source_prefix_sha256="b" * 64,
        manifest_sha256="c" * 64,
    )
    split = ChronologicalSplit("development", start, start + 57_600, "DEVELOPMENT", 0)
    return rows, manifest, split


def test_queue_dispatches_sde_journal_to_blackbox_and_resumes_idempotently(tmp_path, monkeypatch):
    import hashlib
    import research.sde_journal_replay_run_v1 as journal_runner
    from pathlib import Path

    checked_disk_paths = []
    import research.sde_strategy_research_cycle_v1 as sde_cycle
    real_available_disk_bytes = sde_cycle._available_disk_bytes
    def track_disk_path(path):
        checked_disk_paths.append(Path(path))
        return real_available_disk_bytes(path)
    monkeypatch.setattr(sde_cycle, "_available_disk_bytes", track_disk_path)

    def fake_journal_run(**kwargs):
        path = Path(kwargs["output_path"])
        path.parent.mkdir(parents=True, exist_ok=True)
        data = b"immutable-fixture-journal-v1"
        if path.exists():
            assert path.read_bytes() == data
            idempotent = True
        else:
            path.write_bytes(data)
            idempotent = False
        return {
            "run_id": kwargs["run_id"], "journal_path": str(path),
            "journal_sha256": hashlib.sha256(data).hexdigest(),
            "journal_bytes": len(data), "record_count": 3,
            "selection_manifest_sha256": "d" * 64,
            "adapter_event_count": 4,
            "summary": {"selected_decisions": 2, "no_trade": 1, "rejected": 0,
                        "entered": 1, "resolved": 1, "censored": 0},
            "validation": {"valid": True}, "idempotent_replay": idempotent,
        }
    monkeypatch.setattr(journal_runner, "run_sde_wave02_journal_replay_v1", fake_journal_run)

    queue = HashChainQueue(tmp_path / "dispatch.jsonl", minimum_free_bytes=0)
    record = {**BASE, "hypothesis_id": "SDE-JOURNAL-QUEUE-1",
              "definition": {"sde_hypothesis_id": "BULL-VOLATILITY-01"}}
    hypothesis = freeze_intake(record)
    enqueue_hypothesis(queue, hypothesis)
    rows, manifest, split = _valid_sde_dataset()
    output_dir = tmp_path / "runs"
    memory_path = tmp_path / "data" / "forward" / "blackbox_experience_memory_v1.jsonl"

    first = run_queued_hypotheses(
        queue, rows=rows, manifest=manifest, splits=[split], adapters={},
        output_dir=output_dir, minimum_free_bytes=0,
        blackbox_memory_path=memory_path, repository_root=tmp_path,
        confirm_research_only=True,
    )
    assert output_dir in checked_disk_paths
    assert len(first) == 1
    assert first[0]["evidence_class"] == "HISTORICAL_RESEARCH_SIMULATION"
    assert first[0]["performance_eligible"] is False
    assert first[0]["blackbox_memory_append"]["appended"] == 1
    assert [row["event_type"] for row in queue.read()] == [
        "HYPOTHESIS_ENQUEUED", "JOURNAL_REPLAY_STARTED", "JOURNAL_REPLAY_COMPLETED"]

    second = run_queued_hypotheses(
        queue, rows=rows, manifest=manifest, splits=[split], adapters={},
        output_dir=output_dir, minimum_free_bytes=0,
        blackbox_memory_path=memory_path, repository_root=tmp_path,
        confirm_research_only=True,
    )
    assert second == []
    from forward.blackbox_experience_memory_v1 import read_jsonl_records
    memory = read_jsonl_records(memory_path)
    assert len(memory) == 1
    assert memory[0]["research_origin"] == "SDE_STRATEGY_RESEARCH_EVOLUTION_V1"
    assert memory[0]["training_eligible"] is False
    assert len(queue.read()) == 3


def test_queue_blocks_range_until_a_canonical_journal_runner_exists(tmp_path):
    queue = HashChainQueue(tmp_path / "range-blocked.jsonl", minimum_free_bytes=0)
    record = {**BASE, "hypothesis_id": "BB-RANGE-QUEUE-1", "adapter_id": "blackbox_range_v2",
              "definition": {"family_id": "range_mean_reversion", "regime": "RANGE",
                             "feature": "choppiness_14", "operator": "gte", "value": 0.3}}
    enqueue_hypothesis(queue, freeze_intake(record))
    rows, manifest, split = _valid_sde_dataset()
    memory_path = tmp_path / "data" / "forward" / "blackbox_experience_memory_v1.jsonl"
    result = run_queued_hypotheses(
        queue, rows=rows, manifest=manifest, splits=[split], adapters={},
        output_dir=tmp_path / "runs", minimum_free_bytes=0,
        blackbox_memory_path=memory_path, repository_root=tmp_path,
        confirm_research_only=True,
    )
    assert result == []
    events = queue.read()
    assert [row["event_type"] for row in events] == ["HYPOTHESIS_ENQUEUED", "HYPOTHESIS_BLOCKED"]
    assert events[-1]["payload"]["reason_code"] == "SDE_QUEUE_JOURNAL_RUNNER_UNAVAILABLE"
    assert not memory_path.exists()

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


def test_replay_output_budget_blocks_before_starting_the_next_split(tmp_path):
    queue = HashChainQueue(tmp_path / "output-budget.jsonl", minimum_free_bytes=0)
    hypothesis = freeze_intake({**BASE, "hypothesis_id": "SDE-OUTPUT-BUDGET",
        "definition": {"sde_hypothesis_id": "BULL-VOLATILITY-01"}})
    enqueue_hypothesis(queue, hypothesis)
    rows, manifest, split = _valid_sde_dataset()
    output = tmp_path / "runs"
    output.mkdir()
    (output / "existing.bin").write_bytes(b"x" * 20)
    memory = tmp_path / "data" / "forward" / "blackbox_experience_memory_v1.jsonl"
    with pytest.raises(ValueError, match="OUTPUT_STORAGE_LIMIT"):
        run_queued_hypotheses(
            queue, rows=rows, manifest=manifest, splits=[split], adapters={},
            output_dir=output, minimum_free_bytes=0, max_output_bytes=10,
            blackbox_memory_path=memory, repository_root=tmp_path,
            confirm_research_only=True,
        )
    assert [row["event_type"] for row in queue.read()] == [
        "HYPOTHESIS_ENQUEUED", "JOURNAL_REPLAY_STARTED", "HYPOTHESIS_BLOCKED"]
    assert queue.read()[-1]["payload"]["reason_code"] == "SDE_REPLAY_OUTPUT_STORAGE_LIMIT_EXCEEDED"
    assert not memory.exists()


def test_replay_event_volume_is_bounded_before_journal_creation(tmp_path, monkeypatch):
    import research.sde_journal_replay_run_v1 as journal_runner
    from pathlib import Path

    queue = HashChainQueue(tmp_path / "event-limit.jsonl", minimum_free_bytes=0)
    hypothesis = freeze_intake({**BASE, "hypothesis_id": "SDE-EVENT-LIMIT",
        "definition": {"sde_hypothesis_id": "BULL-VOLATILITY-01"}})
    enqueue_hypothesis(queue, hypothesis)
    rows, manifest, split = _valid_sde_dataset()
    def over_limit(**kwargs):
        raise ValueError("SDE_REPLAY_EVENT_COUNT_LIMIT_EXCEEDED")
    monkeypatch.setattr(journal_runner, "run_sde_wave02_journal_replay_v1", over_limit)
    output = tmp_path / "limited-runs"
    memory = tmp_path / "data" / "forward" / "blackbox_experience_memory_v1.jsonl"
    with pytest.raises(ValueError, match="EVENT_COUNT_LIMIT"):
        run_queued_hypotheses(
            queue, rows=rows, manifest=manifest, splits=[split], adapters={},
            output_dir=output, minimum_free_bytes=0, max_events_per_run=2,
            blackbox_memory_path=memory, repository_root=tmp_path,
            confirm_research_only=True,
        )
    events = queue.read()
    assert [row["event_type"] for row in events] == [
        "HYPOTHESIS_ENQUEUED", "JOURNAL_REPLAY_STARTED", "HYPOTHESIS_BLOCKED"]
    assert events[-1]["payload"]["reason_code"] == "SDE_REPLAY_EVENT_COUNT_LIMIT_EXCEEDED"
    assert not memory.exists()



def test_queue_refuses_symlinked_queue_file(tmp_path):
    target = tmp_path / "real-queue.jsonl"
    target.write_text("immutable\n", encoding="utf-8")
    link = tmp_path / "queue-link.jsonl"
    link.symlink_to(target)
    with pytest.raises(ValueError, match="SYMLINK"):
        HashChainQueue(link, minimum_free_bytes=0)


def test_queue_refuses_symlinked_lock_file(tmp_path):
    path = tmp_path / "queue.jsonl"
    queue = HashChainQueue(path, minimum_free_bytes=0)
    target = tmp_path / "lock-target"
    target.write_text("", encoding="utf-8")
    queue.lock_path.symlink_to(target)
    with pytest.raises(ValueError, match="LOCK_SYMLINK"):
        queue.append("HYPOTHESIS_BLOCKED", {"reason_code": "FIXTURE"})


def test_replay_output_size_scan_is_bounded_and_rejects_symlinks(tmp_path):
    from research.sde_strategy_research_cycle_v1 import _tree_size_bytes
    output = tmp_path / "output"
    output.mkdir()
    (output / "one.bin").write_bytes(b"1")
    (output / "two.bin").write_bytes(b"22")
    with pytest.raises(ValueError, match="FILE_COUNT_LIMIT"):
        _tree_size_bytes(output, max_files=1)
    target = tmp_path / "outside.bin"
    target.write_bytes(b"outside")
    (output / "link.bin").symlink_to(target)
    with pytest.raises(ValueError, match="SYMLINK"):
        _tree_size_bytes(output)


def test_sde_wave02_bridge_blocks_unconsumed_parameter_variants():
    from research.sde_strategy_research_cycle_v1 import build_shared_replay_hypothesis
    unknown = freeze_intake({**BASE, "adapter_id": "sde_wave02_v2",
        "definition": {"sde_hypothesis_id": "BULL-VOLATILITY-01", "lookback": 12}})
    with pytest.raises(ValueError, match="UNCONSUMED_PARAMETER"):
        build_shared_replay_hypothesis(unknown)
    explicit = freeze_intake({**BASE, "adapter_id": "sde_wave02_v2",
        "definition": {"sde_hypothesis_id": "BULL-VOLATILITY-01", "parameter_changes": ["lookback"]}})
    with pytest.raises(ValueError, match="PARAMETER_VARIANTS_NOT_WIRED"):
        build_shared_replay_hypothesis(explicit)


def test_freeze_intake_rejects_nonhex_parent_hash():
    with pytest.raises(ValueError, match="PARENT_HASH_INVALID"):
        freeze_intake({**BASE, "parent_hypothesis_sha256": "z" * 64})


def test_queue_dispatcher_refuses_symlinked_dispatch_lock(tmp_path):
    queue = HashChainQueue(tmp_path / "dispatch.jsonl", minimum_free_bytes=0)
    lock_path = queue.path.with_suffix(queue.path.suffix + ".dispatch.lock")
    target = tmp_path / "dispatch-lock-target"
    target.write_text("", encoding="utf-8")
    lock_path.symlink_to(target)
    rows, manifest, split = _valid_sde_dataset()
    with pytest.raises(ValueError, match="DISPATCH_LOCK_SYMLINK"):
        run_queued_hypotheses(
            queue, rows=rows, manifest=manifest, splits=[split], output_dir=tmp_path / "runs",
            minimum_free_bytes=0,
            blackbox_memory_path=tmp_path / "data" / "forward" / "memory.jsonl",
            repository_root=tmp_path, confirm_research_only=True,
        )
