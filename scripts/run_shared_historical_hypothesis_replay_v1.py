#!/usr/bin/env python3
"""Bounded, research-only SDE + Blackbox Range historical replay.

The input archive is read only through exact authorized 2021-2023 prefix caps.
Range motif discovery uses 2021-2022 snapshots and screens frozen motifs on 2023.
This is a development screen, not independent OOS or Paper/Live performance.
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


ROW_CAPS = {"15m": 105_120, "1h": 26_280, "4h": 6_570}
SECONDS = {"15m": 900, "1h": 3_600, "4h": 14_400}
SOURCE = "gateio_public_spot"
SYMBOL = "BTC_USDT"
DISCOVERY_CUTOFF = 1_672_531_200  # 2023-01-01T00:00:00Z
EXPECTED_FIRST_OPEN_TIME = 1_609_459_200  # 2021-01-01T00:00:00Z
EXPECTED_LAST_OPEN_TIME = {
    "15m": 1_704_066_300, "1h": 1_704_063_600, "4h": 1_704_052_800,
}  # final 2023 candle open for each timeframe


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _copy_exact_prefix(source: Path, target: Path, row_cap: int) -> int:
    """Copy only the authorized prefix; never read the next source row."""
    target.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with source.open("rb") as src, target.open("xb") as dst:
        while count < row_cap:
            line = src.readline()
            if not line:
                break
            dst.write(line)
            count += 1
    if count != row_cap:
        raise ValueError(f"AUTHORIZED_PREFIX_ROW_COUNT_MISMATCH:{source.name}:{count}:{row_cap}")
    return count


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
        "top_rejection_reasons": reasons.most_common(15),
        "cost_sensitivity": cost_metrics,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-dir", type=Path, default=Path(os.environ.get(
        "HES_HISTORICAL_DATA_DIR",
        "/opt/hes-trade-agent/data/research/gateio_spot_BTC_USDT_2021_2025_complete_v1",
    )))
    parser.add_argument("--minimum-support", type=int, default=20)
    parser.add_argument("--range-stride", type=int, choices=(1, 2, 3, 4), default=4)
    parser.add_argument("--mode", choices=("all", "sde", "range"), default="all")
    parser.add_argument("--sde-hypothesis", default=None)
    parser.add_argument("--keep-workdir", action="store_true")
    args = parser.parse_args()
    if args.minimum_support < 20:
        raise ValueError("MINIMUM_DISCOVERY_SUPPORT_TOO_SMALL")

    started = time.time()
    work = Path(tempfile.mkdtemp(prefix="hes-shared-replay-"))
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

        from forward.blackbox_experience_memory_v1 import discover_canonical_shadow_hypotheses
        from research.historical_hypothesis_replay_v1 import (
            ChronologicalSplit, HYPOTHESIS_SCHEMA, freeze_hypothesis,
            inventory_candle_jsonl, run_historical_replay,
        )
        from research.sde_blackbox_replay_adapter_v1 import build_sde_wave02_adapter
        from research.sde_wave02_evaluator_v2 import HYP as SDE_HYP
        from research.blackbox_range_replay_adapter_v1 import build_blackbox_range_v2_adapter

        if args.sde_hypothesis is not None and args.sde_hypothesis not in SDE_HYP:
            raise ValueError(f"UNKNOWN_SDE_HYPOTHESIS:{args.sde_hypothesis}")
        active_timeframes = ("4h",) if args.mode == "sde" else tuple(ROW_CAPS)
        for timeframe in active_timeframes:
            row_cap = ROW_CAPS[timeframe]
            source = args.source_dir / f"BTC_USDT_{timeframe}.jsonl"
            target = input_root / f"BTC_USDT_{timeframe}_2021_2023.jsonl"
            counts[timeframe] = _copy_exact_prefix(source, target, row_cap)
            relpaths[timeframe] = target.relative_to(project_root).as_posix()

        rows: dict[str, list[dict[str, Any]]] = {}
        manifests = {}
        for timeframe in active_timeframes:
            row_cap = ROW_CAPS[timeframe]
            rows[timeframe], manifests[timeframe] = inventory_candle_jsonl(
                project_root, relpaths[timeframe],
                dataset_id=f"gateio-btc-usdt-{timeframe}-2021-2023",
                venue=SOURCE, market="SPOT", symbol=SYMBOL, timeframe=timeframe,
                timeframe_seconds=SECONDS[timeframe], access_class="DEVELOPMENT",
                max_rows=row_cap,
            )
            if (
                manifests[timeframe].first_open_time != EXPECTED_FIRST_OPEN_TIME
                or manifests[timeframe].last_open_time != EXPECTED_LAST_OPEN_TIME[timeframe]
            ):
                raise ValueError(f"AUTHORIZED_2021_2023_TIME_BOUNDARY_MISMATCH:{timeframe}")

        sde_results = {}
        if args.mode != "range":
            # SDE Wave02: hypotheses can be isolated into separate bounded processes.
            sde_source_hashes = {
                "dataset_manifest": manifests["4h"].manifest_sha256,
                "sde_evaluator": _sha(code_root / "research/sde_wave02_evaluator_v2.py"),
                "regime_policy": _sha(code_root / "research/sde_causal_regime_labeler_v2.py"),
                "sde_replay_adapter": _sha(code_root / "research/sde_blackbox_replay_adapter_v1.py"),
                "replay_runner": _sha(Path(__file__)),
            }
            sde_split = ChronologicalSplit(
                "development_2021_2023", manifests["4h"].first_open_time,
                manifests["4h"].last_open_time + SECONDS["4h"], "DEVELOPMENT", 0,
            )
            sde_results = {}
            selected_sde_hypotheses = (
                [args.sde_hypothesis] if args.sde_hypothesis is not None
                else sorted(SDE_HYP)
            )
            for hypothesis_id in selected_sde_hypotheses:
                frozen = freeze_hypothesis({
                    "schema": HYPOTHESIS_SCHEMA,
                    "hypothesis_id": f"SDE-WAVE02-{hypothesis_id}",
                    "hypothesis_version": "wave02-v2-frozen",
                    "source_system": "SDE", "adapter_id": "sde_wave02_v2",
                    "status": "DISCOVERED",
                    "definition": {"sde_hypothesis_id": hypothesis_id},
                    "source_hashes": sde_source_hashes,
                })
                adapter = build_sde_wave02_adapter(
                    authorized_context_rows=rows["4h"], trace_enabled=True,
                )
                report = run_historical_replay(
                    frozen_hypothesis=frozen, rows=rows["4h"], manifest=manifests["4h"],
                    splits=[sde_split], adapters={"sde_wave02_v2": adapter},
                    output_dir=output_root / "sde", write_journal_v2=True,
                )
                ledger = output_root / "sde" / f"{report['run_id']}.events.jsonl"
                events = [json.loads(line) for line in ledger.read_text().splitlines() if line.strip()]
                sde_results[hypothesis_id] = {
                    "run_id": report["run_id"], "events_sha256": report["events_sha256"],
                    "row_count": report["row_count"], **_metrics(events),
                    "costs_verified": False, "performance_eligible": False,
                }

        if args.mode == "sde":
            print(json.dumps({
                "status": "SDE_ONLY_COMPLETED",
                "data_scope": "Gate.io Public Spot BTC_USDT 2021-01-01 through 2023-12-31 only",
                "authorized_prefix_rows_copied_and_inventoried": counts,
                "2024_rows_read": False, "2025_rows_read": False,
                "sde_wave02": sde_results,
                "elapsed_seconds": round(time.time() - started, 2),
                "authority": {
                    "research_only": True, "costs_verified": False,
                    "performance_eligible": False, "training_eligible": False,
                    "paper_activation": False, "execution_enabled": False,
                    "orders_placed": False,
                },
            }, sort_keys=True, indent=2, ensure_ascii=False))
            return

        # Range discovery: only 2021-2022. 2023 is held for a later chronological screen.
        range_source_hashes = {
            "dataset_15m_manifest": manifests["15m"].manifest_sha256,
            "dataset_1h_manifest": manifests["1h"].manifest_sha256,
            "dataset_4h_manifest": manifests["4h"].manifest_sha256,
            "range_engine": _sha(code_root / "forward/range_strategy_engine_v2.py"),
            "range_diagnostics": _sha(code_root / "forward/range_strategy_diagnostics_v1.py"),
            "indicator_engine": _sha(code_root / "forward/universal_indicator_engine_v1.py"),
            "range_replay_adapter": _sha(code_root / "research/blackbox_range_replay_adapter_v1.py"),
            "blackbox_discovery": _sha(code_root / "forward/blackbox_experience_memory_v1.py"),
            "replay_runner": _sha(Path(__file__)),
        }
        discovery_split = ChronologicalSplit(
            "range_discovery_2021_2022", manifests["15m"].first_open_time,
            DISCOVERY_CUTOFF, "DEVELOPMENT", 0,
        )
        screen_split = ChronologicalSplit(
            "range_screen_2023", DISCOVERY_CUTOFF,
            manifests["15m"].last_open_time + SECONDS["15m"], "DEVELOPMENT", 0,
        )
        snapshot_path = project_root / "data" / "forward" / "blackbox_range_feature_snapshots_v1.jsonl"
        snapshot_path.parent.mkdir(parents=True, exist_ok=True)
        snapshot_count = 0
        with snapshot_path.open("w", encoding="utf-8") as snapshot_stream:
            def write_snapshot(row: dict[str, Any]) -> None:
                nonlocal snapshot_count
                snapshot_stream.write(json.dumps(
                    row, sort_keys=True, ensure_ascii=False, allow_nan=False,
                ) + "\n")
                snapshot_count += 1

            cache: dict[tuple[int, str, str, str], tuple[Any, Mapping[str, Any], str | None]] = {}
            window_cache = {}
            discovery_adapter = build_blackbox_range_v2_adapter(
                bars_1h_rows=rows["1h"], bars_4h_rows=rows["4h"],
                bars_15m_context_rows=rows["15m"],
                discovery_sink=write_snapshot, evaluation_cache=cache,
                window_cache=window_cache, trace_enabled=True,
            )
            baseline = freeze_hypothesis({
                "schema": HYPOTHESIS_SCHEMA,
                "hypothesis_id": "BLACKBOX-RANGE-V2-DISCOVERY-BASELINE-2021-2022",
                "hypothesis_version": f"range-v2-baseline-stride-{args.range_stride}",
                "source_system": "BLACKBOX", "adapter_id": "blackbox_range_v2",
                "status": "DISCOVERED",
                "definition": {
                    "family_id": "range_mean_reversion", "regime": "RANGE",
                    "feature": "choppiness_14", "operator": "gte", "value": 0.0,
                    "evaluation_stride_bars": args.range_stride,
                },
                "source_hashes": range_source_hashes,
            })
            baseline_report = run_historical_replay(
                frozen_hypothesis=baseline, rows=rows["15m"], manifest=manifests["15m"],
                splits=[discovery_split], adapters={"blackbox_range_v2": discovery_adapter},
                output_dir=output_root / "range-discovery-baseline", write_journal_v2=True,
            )
        discovered = discover_canonical_shadow_hypotheses(project_root, minimum_support=args.minimum_support)
        range_motifs = [
            item for item in discovered
            if item.get("feature_definition", {}).get("regime") == "RANGE"
        ]
        diagnostic_only_no_trade_motifs = [
            item for item in discovered
            if item.get("feature_definition", {}).get("regime") == "NO_TRADE"
        ]

        screen_adapter = build_blackbox_range_v2_adapter(
            bars_1h_rows=rows["1h"], bars_4h_rows=rows["4h"],
            bars_15m_context_rows=rows["15m"], evaluation_cache=cache,
            window_cache=window_cache, trace_enabled=True,
        )
        motif_results = []
        for item in range_motifs:
            definition = dict(item["feature_definition"])
            definition["evaluation_stride_bars"] = args.range_stride
            source_hashes = dict(item["source_hashes"])
            source_hashes.update(range_source_hashes)
            frozen = freeze_hypothesis({
                "schema": "hes_blackbox_hypothesis_event_v1",
                "hypothesis_id": item["hypothesis_id"],
                "hypothesis_version": f"blackbox-range-motif-stride-{args.range_stride}",
                "source_system": "BLACKBOX", "adapter_id": "blackbox_range_v2",
                "status": "DISCOVERED", "feature_definition": definition,
                "source_hashes": source_hashes,
            })
            report = run_historical_replay(
                frozen_hypothesis=frozen, rows=rows["15m"], manifest=manifests["15m"],
                splits=[screen_split], adapters={"blackbox_range_v2": screen_adapter},
                output_dir=output_root / "range-motifs", write_journal_v2=True,
            )
            ledger = output_root / "range-motifs" / f"{report['run_id']}.events.jsonl"
            events = [json.loads(line) for line in ledger.read_text().splitlines() if line.strip()]
            motif_results.append({
                "hypothesis_id": item["hypothesis_id"],
                "feature_definition": definition,
                "discovery_support": item.get("discovery_metadata", {}).get("support_count"),
                "run_id": report["run_id"], "events_sha256": report["events_sha256"],
                "row_count": report["row_count"], **_metrics(events),
                "costs_verified": False, "performance_eligible": False,
            })

        summary = {
            "status": "COMPLETED",
            "data_scope": "Gate.io Public Spot BTC_USDT 2021-01-01 through 2023-12-31 only",
            "authorized_prefix_rows_copied_and_inventoried": counts,
            "2024_rows_read": False, "2025_rows_read": False,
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
            "sde_wave02": sde_results,
            "blackbox_range": {
                "evaluation_stride_bars": args.range_stride,
                "discovery_window": "2021-2022",
                "screen_window": "2023",
                "feature_snapshot_count": snapshot_count,
                "feature_snapshot_sha256": _sha(snapshot_path),
                "discovered_hypothesis_count": len(discovered),
                "range_motif_count": len(range_motifs),
                "diagnostic_no_trade_motif_count": len(diagnostic_only_no_trade_motifs),
                "baseline_run_id": baseline_report["run_id"],
                "baseline_event_counts": baseline_report["event_counts"],
                "motif_results": motif_results,
            },
            "elapsed_seconds": round(time.time() - started, 2),
            "authority": {
                "research_only": True, "costs_verified": False,
                "performance_eligible": False, "training_eligible": False,
                "paper_activation": False, "execution_enabled": False,
                "orders_placed": False,
            },
        }
        print(json.dumps(summary, sort_keys=True, indent=2, ensure_ascii=False))
    finally:
        if args.keep_workdir:
            print(json.dumps({"preserved_workdir": str(work)}))
        else:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
