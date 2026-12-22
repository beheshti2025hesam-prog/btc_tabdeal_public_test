#!/usr/bin/env python3
"""Research-only exploratory 2024 replay for frozen SDE and Range hypotheses.

Uses only the exact Gate.io BTC_USDT 2021-2024 prefix. The 2024 slice is
EXPLORATORY (previously read), not independent OOS; 2025 is never copied.
Range motifs must come from the separately hashed 2021-2022 discovery sidecar.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
from typing import Any, Mapping, Sequence



ROW_CAPS_2021_2024 = {"15m": 140_256, "1h": 35_064, "4h": 8_766}
SECONDS = {"15m": 900, "1h": 3_600, "4h": 14_400}
EXPECTED_FIRST_OPEN_TIME = 1_609_459_200
EXPECTED_LAST_OPEN_TIME_2024 = {
    "15m": 1_735_688_700, "1h": 1_735_686_000, "4h": 1_735_675_200,
}
EXPLORATORY_START = 1_704_067_200
EXPLORATORY_END = 1_735_689_600
EXPECTED_DISCOVERY_SIDECAR_SHA256 = "933b1fb951cc5ef3db9c2a36dffcd0d43ecc083325d6b68d3d78bf1015741072"


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _metrics(events: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    resolved = [event for event in events if event.get("event_type") == "RESOLVED"]
    cost_metrics = {}
    for key in ("20bps_assumed", "30bps_assumed", "40bps_assumed", "50bps_assumed"):
        values = [
            event.get("cost_sensitivity", {}).get(key, {}).get("net_r")
            for event in resolved
        ]
        values = [float(value) for value in values if isinstance(value, (int, float))]
        positive = sum(value for value in values if value > 0)
        negative = -sum(value for value in values if value < 0)
        cost_metrics[key] = {
            "resolved_n": len(values),
            "win_rate": sum(value > 0 for value in values) / len(values) if values else None,
            "mean_net_r": sum(values) / len(values) if values else None,
            "profit_factor": positive / negative if negative else None,
            "costs_verified": False,
        }
    reasons = Counter(
        event.get("reason_code", "UNSPECIFIED")
        for event in events
        if event.get("event_type") in ("NO_TRADE", "REJECTED", "DATA_EXCLUDED")
    )
    return {
        "event_counts": dict(sorted(Counter(event["event_type"] for event in events).items())),
        "resolved_n": len(resolved),
        "top_rejection_reasons": reasons.most_common(12),
        "cost_sensitivity": cost_metrics,
    }


def _deduplicated_range_metrics(events: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Count shared Range outcomes once across overlapping frozen motifs.

    A hypothesis-specific candidate_event_id is intentionally not an identity
    boundary: motifs can surface the same underlying market opportunity.
    """
    def window_key(event: Mapping[str, Any]) -> tuple[Any, str]:
        hashes = event.get("input_window_sha256")
        if isinstance(hashes, Mapping):
            return event.get("event_time"), json.dumps(hashes, sort_keys=True, separators=(",", ":"))
        return "event_id", str(event.get("event_id", ""))

    candidates = [event for event in events if event.get("event_type") == "CANDIDATE"]
    entries = [event for event in events if event.get("event_type") == "ENTRY"]
    resolved = [event for event in events if event.get("event_type") == "RESOLVED"]

    unique_candidates = {window_key(event) for event in candidates}
    unique_entries = {window_key(event) for event in entries}
    resolved_groups: dict[tuple[Any, str, str], list[Mapping[str, Any]]] = {}
    for event in resolved:
        key = (*window_key(event), str(event.get("outcome_window_sha256", "")))
        resolved_groups.setdefault(key, []).append(event)

    unique_resolved = [group[0] for group in resolved_groups.values()]
    conflicting_duplicate_groups = 0
    for group in resolved_groups.values():
        signatures = {
            (
                event.get("exit_reason"),
                event.get("gross_r"),
                tuple(
                    (cost_key, event.get("cost_sensitivity", {}).get(cost_key, {}).get("net_r"))
                    for cost_key in ("20bps_assumed", "30bps_assumed", "40bps_assumed", "50bps_assumed")
                ),
            )
            for event in group
        }
        if len(signatures) > 1:
            conflicting_duplicate_groups += 1

    cost_metrics = {}
    for cost_key in ("20bps_assumed", "30bps_assumed", "40bps_assumed", "50bps_assumed"):
        values = [
            event.get("cost_sensitivity", {}).get(cost_key, {}).get("net_r")
            for event in unique_resolved
        ]
        values = [float(value) for value in values if isinstance(value, (int, float))]
        positive = sum(value for value in values if value > 0)
        negative = -sum(value for value in values if value < 0)
        cost_metrics[cost_key] = {
            "resolved_n": len(values),
            "win_rate": sum(value > 0 for value in values) / len(values) if values else None,
            "mean_net_r": sum(values) / len(values) if values else None,
            "profit_factor": positive / negative if negative else None,
            "costs_verified": False,
        }

    details = []
    for key, group in resolved_groups.items():
        event = group[0]
        details.append({
            "event_time": event.get("event_time"),
            "exit_reason": event.get("exit_reason"),
            "gross_r": event.get("gross_r"),
            "input_window_sha256": event.get("input_window_sha256"),
            "outcome_window_sha256": event.get("outcome_window_sha256"),
            "motif_event_multiplicity": len(group),
        })
    details.sort(key=lambda item: (item.get("event_time") or 0, item.get("outcome_window_sha256") or ""))

    return {
        "identity_rule": "event_time + input_window_sha256 (+ outcome_window_sha256 for resolved outcomes)",
        "raw_candidate_events": len(candidates),
        "unique_candidate_opportunities": len(unique_candidates),
        "duplicate_candidate_events": len(candidates) - len(unique_candidates),
        "raw_entry_events": len(entries),
        "unique_entry_opportunities": len(unique_entries),
        "duplicate_entry_events": len(entries) - len(unique_entries),
        "raw_resolved_events": len(resolved),
        "unique_resolved_outcomes": len(unique_resolved),
        "duplicate_resolved_events": len(resolved) - len(unique_resolved),
        "conflicting_duplicate_groups": conflicting_duplicate_groups,
        "cost_sensitivity": cost_metrics,
        "resolved_details": details,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-dir", type=Path, default=Path(os.environ.get(
        "HES_HISTORICAL_DATA_DIR",
        "/opt/hes-trade-agent/data/research/gateio_spot_BTC_USDT_2021_2025_complete_v1",
    )))
    parser.add_argument("--discovery-sidecar", type=Path, required=True)
    parser.add_argument("--keep-workdir", action="store_true")
    args = parser.parse_args()

    if _sha(args.discovery_sidecar) != EXPECTED_DISCOVERY_SIDECAR_SHA256:
        raise ValueError("RANGE_DISCOVERY_SIDECAR_HASH_MISMATCH")
    started = time.time()
    work = Path(tempfile.mkdtemp(prefix="hes-exploratory-2024-"))
    project_root = work / "project"
    input_root = project_root / "data" / "research" / "shared_replay_input"
    output_root = work / "outputs"
    project_root.mkdir(parents=True)
    output_root.mkdir(parents=True)
    counts = {}
    relpaths = {}
    try:
        import sys
        code_root = Path(__file__).resolve().parents[1]
        if str(code_root) not in sys.path:
            sys.path.insert(0, str(code_root))

        from scripts.run_shared_historical_hypothesis_replay_v1 import _copy_exact_prefix

        from forward.blackbox_experience_memory_v1 import discover_canonical_shadow_hypotheses
        from research.historical_hypothesis_replay_v1 import (
            ChronologicalSplit, HYPOTHESIS_SCHEMA, freeze_hypothesis,
            inventory_candle_jsonl, run_historical_replay,
        )
        from research.sde_blackbox_replay_adapter_v1 import build_sde_wave02_adapter
        from research.sde_wave02_evaluator_v2 import HYP as SDE_HYP
        from research.blackbox_range_replay_adapter_v1 import build_blackbox_range_v2_adapter

        for timeframe, row_cap in ROW_CAPS_2021_2024.items():
            source = args.source_dir / f"BTC_USDT_{timeframe}.jsonl"
            target = input_root / f"BTC_USDT_{timeframe}_2021_2024.jsonl"
            counts[timeframe] = _copy_exact_prefix(source, target, row_cap)
            relpaths[timeframe] = target.relative_to(project_root).as_posix()

        rows: dict[str, list[dict[str, Any]]] = {}
        manifests = {}
        for timeframe, row_cap in ROW_CAPS_2021_2024.items():
            rows[timeframe], manifests[timeframe] = inventory_candle_jsonl(
                project_root, relpaths[timeframe],
                dataset_id=f"gateio-btc-usdt-{timeframe}-2021-2024-mixed",
                venue="gateio_public_spot", market="SPOT", symbol="BTC_USDT",
                timeframe=timeframe, timeframe_seconds=SECONDS[timeframe],
                access_class="MIXED_DEVELOPMENT_EXPLORATORY", max_rows=row_cap,
            )
            if (
                manifests[timeframe].first_open_time != EXPECTED_FIRST_OPEN_TIME
                or manifests[timeframe].last_open_time != EXPECTED_LAST_OPEN_TIME_2024[timeframe]
            ):
                raise ValueError(f"AUTHORIZED_2021_2024_TIME_BOUNDARY_MISMATCH:{timeframe}")

        discovery_target = project_root / "data" / "forward" / "blackbox_range_feature_snapshots_v1.jsonl"
        discovery_target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(args.discovery_sidecar, discovery_target)
        discovered = discover_canonical_shadow_hypotheses(project_root, minimum_support=100)
        range_motifs = [
            item for item in discovered
            if item.get("feature_definition", {}).get("regime") == "RANGE"
        ]

        exploratory_split = ChronologicalSplit(
            "exploratory_2024", EXPLORATORY_START, EXPLORATORY_END, "EXPLORATORY", 0,
        )

        sde_source_hashes = {
            "dataset_manifest": manifests["4h"].manifest_sha256,
            "sde_evaluator": _sha(code_root / "research/sde_wave02_evaluator_v2.py"),
            "regime_policy": _sha(code_root / "research/sde_causal_regime_labeler_v2.py"),
            "sde_replay_adapter": _sha(code_root / "research/sde_blackbox_replay_adapter_v1.py"),
            "replay_runner": _sha(Path(__file__)),
        }
        sde_results = {}
        for hypothesis_id in sorted(SDE_HYP):
            frozen = freeze_hypothesis({
                "schema": HYPOTHESIS_SCHEMA,
                "hypothesis_id": f"SDE-WAVE02-{hypothesis_id}-EXPLORATORY-2024",
                "hypothesis_version": "wave02-v2-frozen-exploratory-2024",
                "source_system": "SDE", "adapter_id": "sde_wave02_v2",
                "status": "DISCOVERED",
                "definition": {"sde_hypothesis_id": hypothesis_id},
                "source_hashes": sde_source_hashes,
            })
            adapter = build_sde_wave02_adapter(authorized_context_rows=rows["4h"])
            report = run_historical_replay(
                frozen_hypothesis=frozen, rows=rows["4h"], manifest=manifests["4h"],
                splits=[exploratory_split], adapters={"sde_wave02_v2": adapter},
                output_dir=output_root / "sde-2024",
            )
            ledger = output_root / "sde-2024" / f"{report['run_id']}.events.jsonl"
            events = [json.loads(line) for line in ledger.read_text().splitlines() if line.strip()]
            sde_results[hypothesis_id] = {
                "run_id": report["run_id"], "events_sha256": report["events_sha256"],
                "row_count": report["row_count"], **_metrics(events),
                "costs_verified": False, "performance_eligible": False,
            }

        range_source_hashes = {
            "dataset_15m_manifest": manifests["15m"].manifest_sha256,
            "dataset_1h_manifest": manifests["1h"].manifest_sha256,
            "dataset_4h_manifest": manifests["4h"].manifest_sha256,
            "range_engine": _sha(code_root / "forward/range_strategy_engine_v2.py"),
            "range_diagnostics": _sha(code_root / "forward/range_strategy_diagnostics_v1.py"),
            "indicator_engine": _sha(code_root / "forward/universal_indicator_engine_v1.py"),
            "range_replay_adapter": _sha(code_root / "research/blackbox_range_replay_adapter_v1.py"),
            "blackbox_discovery": _sha(code_root / "forward/blackbox_experience_memory_v1.py"),
            "discovery_sidecar": EXPECTED_DISCOVERY_SIDECAR_SHA256,
            "replay_runner": _sha(Path(__file__)),
        }
        evaluation_cache = {}
        window_cache = {}
        range_adapter = build_blackbox_range_v2_adapter(
            bars_1h_rows=rows["1h"], bars_4h_rows=rows["4h"],
            bars_15m_context_rows=rows["15m"],
            evaluation_cache=evaluation_cache, window_cache=window_cache,
        )
        range_results = []
        range_events_all = []
        for item in range_motifs:
            definition = dict(item["feature_definition"])
            definition["evaluation_stride_bars"] = 4
            source_hashes = dict(item["source_hashes"])
            source_hashes.update(range_source_hashes)
            frozen = freeze_hypothesis({
                "schema": "hes_blackbox_hypothesis_event_v1",
                "hypothesis_id": item["hypothesis_id"] + "-EXPLORATORY-2024",
                "hypothesis_version": "blackbox-range-motif-stride-4-exploratory-2024",
                "source_system": "BLACKBOX", "adapter_id": "blackbox_range_v2",
                "status": "DISCOVERED", "feature_definition": definition,
                "source_hashes": source_hashes,
            })
            report = run_historical_replay(
                frozen_hypothesis=frozen, rows=rows["15m"], manifest=manifests["15m"],
                splits=[exploratory_split], adapters={"blackbox_range_v2": range_adapter},
                output_dir=output_root / "range-motifs-2024",
            )
            ledger = output_root / "range-motifs-2024" / f"{report['run_id']}.events.jsonl"
            events = [json.loads(line) for line in ledger.read_text().splitlines() if line.strip()]
            range_events_all.extend(events)
            range_results.append({
                "hypothesis_id": item["hypothesis_id"],
                "feature_definition": definition,
                "discovery_support": item.get("discovery_metadata", {}).get("support_count"),
                "run_id": report["run_id"], "events_sha256": report["events_sha256"],
                "row_count": report["row_count"], **_metrics(events),
                "costs_verified": False, "performance_eligible": False,
            })

        summary = {
            "status": "COMPLETED",
            "data_scope": "Gate.io Public Spot BTC_USDT 2021-2024 prefix; only 2024 is evaluated",
            "authorized_prefix_rows_copied_and_inventoried": counts,
            "2024_rows_read": True, "2025_rows_read": False,
            "dataset_manifests": {
                timeframe: {
                    "row_count": manifest.row_count,
                    "first_open_time": manifest.first_open_time,
                    "last_open_time": manifest.last_open_time,
                    "source_prefix_sha256": manifest.source_prefix_sha256,
                    "manifest_sha256": manifest.manifest_sha256,
                    "gap_count": manifest.gap_count,
                } for timeframe, manifest in manifests.items()
            },
            "discovery_sidecar_sha256": EXPECTED_DISCOVERY_SIDECAR_SHA256,
            "discovered_range_motif_count": len(range_motifs),
            "sde_2024_exploratory": sde_results,
            "range_2024_exploratory": {
                "evaluation_stride_bars": 4,
                "motif_results": range_results,
                "deduplicated_metrics": _deduplicated_range_metrics(range_events_all),
                "unique_cached_windows": len(window_cache),
                "cached_engine_evaluations": len(evaluation_cache),
            },
            "elapsed_seconds": round(time.time() - started, 2),
            "authority": {
                "research_only": True, "costs_verified": False,
                "performance_eligible": False, "training_eligible": False,
                "paper_activation": False, "execution_enabled": False,
                "orders_placed": False,
            },
        }
        summary_path = output_root / "summary.json"
        summary_path.write_text(json.dumps(summary, sort_keys=True, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps({
            "status": summary["status"], "data_scope": summary["data_scope"],
            "2024_rows_read": True, "2025_rows_read": False,
            "row_counts": counts, "discovered_range_motif_count": len(range_motifs),
            "sde_2024": {k: v["event_counts"] for k, v in sde_results.items()},
            "range_2024_motif_count": len(range_results),
            "range_2024_event_counts": dict(sum((Counter(x["event_counts"]) for x in range_results), Counter())),
            "range_2024_motifs_with_candidates": sum(x["event_counts"].get("CANDIDATE", 0) > 0 for x in range_results),
            "range_2024_motifs_with_resolved": sum(x["event_counts"].get("RESOLVED", 0) > 0 for x in range_results),
            "elapsed_seconds": summary["elapsed_seconds"],
            "summary_path": str(summary_path),
            "research_only": True,
        }, sort_keys=True, indent=2, ensure_ascii=False))
    finally:
        if args.keep_workdir:
            print(json.dumps({"preserved_workdir": str(work)}))
        else:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
