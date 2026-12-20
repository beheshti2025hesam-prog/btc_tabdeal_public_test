"""Run the frozen SDE Wave 01 research-only evaluation on 2021-2024 data.

2025 is intentionally not loaded or scored by this runner.
"""
from __future__ import annotations

import argparse
from collections import Counter
import gzip
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_MANIFEST_SHA256 = "62f9e8303f71f814913a32370be986692f0dc5cdadf8be24ea5b04c92f0ebfab"
EXPECTED_15M_SHA256 = "f19f98f929791a3c4e3bb975a7388099aa57f0c436a254d580ffb3976f7c30b0"
EXPECTED_4H_SHA256 = "80d51a713af7457df1500db302690cd050b297aa5053129cfb79dc6f525292ae"
EXPECTED_HISTORICAL_EVALUATOR_SHA256 = "d7792b72dff72090e406def09c1f13da8366b4542c8877460ce958da296c4e4c"
EXPECTED_SDE_EVALUATOR_SHA256 = "7749318460772e04e8afe0e859debf7e30658b900d3b5824228fb21f8b891745"
EXPECTED_REGIME_LABELER_SHA256 = "e8166509c6b5a3a0af027047378ec5b3edde88b16c69a6f666b8e8661efff0e2"
PREREG_HASHES = {
    "BULL-STRUCTURE-01": "cbfc5eb4bd706b5e349cb5c85efd294cf2d333a5f073d29100a7aa50898ed595",
    "BEAR-STRUCTURE-01": "3be5a746f8b4e272418f47e9254274573ff4b09010a3c4f5f636191bc47483ec",
    "RANGE-STRUCTURE-01": "0205bec67d22bd43b35c73e6b59f75b602c5687156f4028c0c32b315431080f4",
}
SPLITS = {
    "2021_2023": (1609459200, 1704067200),
    "2024": (1704067200, 1735689600),
}
ROWS_15M_2021_2024 = 140256
ROWS_4H_2021_2024 = 8766


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load module: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def read_prefix_jsonl(path: Path, expected_rows: int):
    rows = []
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for _ in range(expected_rows):
            line = stream.readline()
            if not line:
                raise ValueError(f"DATA_TRUNCATED:{path}")
            digest.update(line)
            rows.append(json.loads(line))
    return rows, digest.hexdigest()


def write_jsonl(stream, row):
    stream.write(json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False))
    stream.write("\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-dir", type=Path, default=Path(
        "/opt/hes-trade-agent/data/research/gateio_spot_BTC_USDT_2021_2025_complete_v1"
    ))
    parser.add_argument("--historical-evaluator", type=Path, required=True)
    parser.add_argument("--sde-evaluator-module", type=Path, default=ROOT / "research/sde_wave01_evaluator_v1.py")
    parser.add_argument("--regime-labeler-module", type=Path, default=ROOT / "research/sde_causal_regime_labeler_v2.py")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()

    if args.output_dir.exists():
        raise FileExistsError("OUTPUT_DIR_ALREADY_EXISTS; never overwrite or reuse a research run directory")

    manifest_path = args.dataset_dir / "manifest.json"
    manifest_bytes = manifest_path.read_bytes()
    manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()
    if manifest_sha != EXPECTED_MANIFEST_SHA256:
        raise ValueError("DATA_MANIFEST_SHA256_MISMATCH")
    manifest = json.loads(manifest_bytes)
    file_entries = {item["timeframe"]: item for item in manifest["files"]}
    if file_entries["15m"]["sha256"] != EXPECTED_15M_SHA256 or file_entries["15m"]["rows"] != 175296:
        raise ValueError("15M_MANIFEST_ENTRY_MISMATCH")
    if file_entries["4h"]["sha256"] != EXPECTED_4H_SHA256 or file_entries["4h"]["rows"] != 10956:
        raise ValueError("4H_MANIFEST_ENTRY_MISMATCH")

    # Read only the 2021-2024 prefixes. Do not iterate, hash, parse or otherwise
    # inspect any 2025 candle rows in this execution.
    rows15, slice15_sha = read_prefix_jsonl(args.dataset_dir / "BTC_USDT_15m.jsonl", ROWS_15M_2021_2024)
    rows4h, slice4h_sha = read_prefix_jsonl(args.dataset_dir / "BTC_USDT_4h.jsonl", ROWS_4H_2021_2024)

    sde = load_module("sde_wave01_evaluator_v1", args.sde_evaluator_module)
    regime_module = load_module("sde_causal_regime_labeler_v2", args.regime_labeler_module)
    historical_path = args.historical_evaluator
    historical_sha = hashlib.sha256(historical_path.read_bytes()).hexdigest()
    if historical_sha != EXPECTED_HISTORICAL_EVALUATOR_SHA256:
        raise ValueError("PINNED_HISTORICAL_EVALUATOR_SHA256_MISMATCH")
    historical = sde.load_historical_evaluator(historical_path)
    sde_sha = hashlib.sha256(args.sde_evaluator_module.read_bytes()).hexdigest()
    regime_sha = hashlib.sha256(args.regime_labeler_module.read_bytes()).hexdigest()
    if sde_sha != EXPECTED_SDE_EVALUATOR_SHA256:
        raise ValueError("SDE_EVALUATOR_SHA256_MISMATCH")
    if regime_sha != EXPECTED_REGIME_LABELER_SHA256:
        raise ValueError("REGIME_LABELER_SHA256_MISMATCH")

    sde.validate_candles(rows15, 900)
    sde.validate_candles(rows4h, 14400)
    if len(rows15) != ROWS_15M_2021_2024 or len(rows4h) != ROWS_4H_2021_2024:
        raise ValueError("2021_2024_ROW_COUNT_MISMATCH")
    if int(rows15[0]["open_time"]) != 1609459200 or int(rows15[-1]["open_time"]) >= 1735689600:
        raise ValueError("15M_SPLIT_WINDOW_MISMATCH")
    if int(rows4h[0]["open_time"]) != 1609459200 or int(rows4h[-1]["open_time"]) >= 1735689600:
        raise ValueError("4H_SPLIT_WINDOW_MISMATCH")

    labeler = regime_module.CausalRegimeLabelerV2()
    if labeler.policy_sha256 != sde.REGIME_POLICY_SHA256:
        raise ValueError("REGIME_POLICY_HASH_MISMATCH")
    regime_labels = labeler.label(rows4h)
    atr_values = sde.wilder_atr14(rows15)

    args.output_dir.mkdir(parents=True, exist_ok=False)
    dataset_audit = {
        "source": "Gate.io official Spot BTC_USDT",
        "manifest_sha256": manifest_sha,
        "15m_full_file_sha256_from_verified_manifest": EXPECTED_15M_SHA256,
        "4h_full_file_sha256_from_verified_manifest": EXPECTED_4H_SHA256,
        "15m_2021_2024_rows": len(rows15),
        "15m_2021_2024_slice_sha256": slice15_sha,
        "4h_2021_2024_rows": len(rows4h),
        "4h_2021_2024_slice_sha256": slice4h_sha,
        "2025_candles_read": False,
        "2025_candles_scored": False,
        "all_loaded_candles_closed": True,
        "gaps_or_duplicates": 0,
    }
    runner_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    evaluation_bundle_sha = hashlib.sha256(
        "|".join((sde_sha, regime_sha, historical_sha, runner_sha)).encode("utf-8")
    ).hexdigest()
    code_audit = {
        "sde_evaluator_sha256": sde_sha,
        "regime_labeler_sha256": regime_sha,
        "regime_policy_sha256": labeler.policy_sha256,
        "shared_historical_evaluator_sha256": historical_sha,
        "runner_sha256": runner_sha,
        "evaluation_bundle_sha256": evaluation_bundle_sha,
        "preregistration_sha256": PREREG_HASHES,
    }

    all_reports = {}
    for split_name, (split_start, split_end) in SPLITS.items():
        split_dir = args.output_dir / split_name
        split_dir.mkdir()
        candidate_sets = {}
        candle_sets = {}
        event_counts = {}
        with gzip.open(split_dir / "events.jsonl.gz", "wt", encoding="utf-8") as event_stream, \
             (split_dir / "candidates.jsonl").open("w", encoding="utf-8") as candidate_stream:
            for hypothesis_id in sde.HYPOTHESES:
                candidates = []
                candles_by_candidate = {}
                counts = Counter()
                for event, candidate, candle_window in sde.iter_split_events(
                    hypothesis_id, rows15, rows4h, regime_labels, atr_values,
                    split_name=split_name, split_start=split_start,
                    split_end_exclusive=split_end,
                    preregistration_sha256=PREREG_HASHES[hypothesis_id],
                    evaluator_sha256=evaluation_bundle_sha,
                    candle_15m_slice_sha256=slice15_sha,
                    candle_4h_slice_sha256=slice4h_sha,
                ):
                    write_jsonl(event_stream, event)
                    counts[f"status:{event['status']}"] += 1
                    if event.get("reason"):
                        counts[f"reason:{event['reason']}"] += 1
                    if candidate is not None:
                        candidates.append(candidate)
                        candles_by_candidate[candidate["candidate_event_id"]] = candle_window
                        write_jsonl(candidate_stream, candidate)
                candidate_sets[hypothesis_id] = candidates
                candle_sets[hypothesis_id] = candles_by_candidate
                event_counts[hypothesis_id] = dict(sorted(counts.items()))

        split_report = {
            "split": split_name,
            "window_utc_epoch": [split_start, split_end],
            "event_counts": event_counts,
            "metrics_by_cost_scenario": {},
            "safety": {
                "research_only": True, "execution_enabled": False,
                "orders_placed": False, "mother_decision_authority": False,
                "risk_gate_bypass": False,
            },
        }
        primary_p_values = {}
        for cost_name in sde.COST_SCENARIOS:
            combined_outcomes = []
            scenario_metrics = {}
            for hypothesis_id in sde.HYPOTHESES:
                scored = sde.score_candidates(
                    candidate_sets[hypothesis_id],
                    candle_sets[hypothesis_id],
                    historical,
                    cost_name=cost_name,
                )
                outcomes = []
                for row in scored["outcomes"]:
                    enriched = {
                        **row,
                        "hypothesis_id": hypothesis_id,
                        "split": split_name,
                        "preregistration_sha256": PREREG_HASHES[hypothesis_id],
                        "evaluator_sha256": evaluation_bundle_sha,
                        "runner_sha256": runner_sha,
                        "data_manifest_sha256": manifest_sha,
                        "candle_15m_slice_sha256": slice15_sha,
                        "candle_4h_slice_sha256": slice4h_sha,
                        "regime_policy_sha256": labeler.policy_sha256,
                    }
                    outcomes.append(enriched)
                    combined_outcomes.append(enriched)
                metrics = sde.summarize_outcomes(
                    outcomes,
                    seed=20261220,
                    bootstrap_iterations=5000 if cost_name == "primary_stress_32bps" else None,
                )
                scenario_metrics[hypothesis_id] = metrics
                if cost_name == "primary_stress_32bps":
                    primary_p_values[hypothesis_id] = metrics["month_block_bootstrap"]["p_value_one_sided"]
            out_path = split_dir / f"outcomes_{cost_name}.jsonl.gz"
            with gzip.open(out_path, "wt", encoding="utf-8") as stream:
                for row in combined_outcomes:
                    write_jsonl(stream, row)
            split_report["metrics_by_cost_scenario"][cost_name] = scenario_metrics

        holm = sde.holm_bonferroni(primary_p_values, alpha=0.05)
        for hypothesis_id, metrics in split_report["metrics_by_cost_scenario"]["primary_stress_32bps"].items():
            metrics["holm_bonferroni"] = holm[hypothesis_id]
            if not metrics["sample_gate_passed"] or metrics["month_block_bootstrap"]["ci_95"] is None:
                decision = "INSUFFICIENT_EVIDENCE"
            elif not (
                metrics["expectancy_gate_passed"]
                and metrics["profit_factor_gate_passed"]
                and metrics["bootstrap_gate_passed"]
                and holm[hypothesis_id]["familywise_significant"]
            ):
                decision = "REJECT"
            else:
                decision = "PASS_FOR_2025_ONE_TIME_FINAL_CHECK"
            metrics["decision"] = decision
        split_report["primary_familywise_p_values"] = holm
        all_reports[split_name] = split_report
        (split_dir / "report.json").write_text(
            json.dumps(split_report, sort_keys=True, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )

    final_eligible = {}
    for hypothesis_id in sde.HYPOTHESES:
        dev_decision = all_reports["2021_2023"]["metrics_by_cost_scenario"]["primary_stress_32bps"][hypothesis_id]["decision"]
        exp_decision = all_reports["2024"]["metrics_by_cost_scenario"]["primary_stress_32bps"][hypothesis_id]["decision"]
        final_eligible[hypothesis_id] = (
            dev_decision == "PASS_FOR_2025_ONE_TIME_FINAL_CHECK"
            and exp_decision == "PASS_FOR_2025_ONE_TIME_FINAL_CHECK"
        )

    final_report = {
        "schema": "hes.sde_wave01_research_run.v1",
        "status": "2021_2024_RESEARCH_SCORING_COMPLETE_2025_SEALED",
        "dataset": dataset_audit,
        "code": code_audit,
        "splits": all_reports,
        "2025_hypothesis_specific_final_check": {
            "status": "SEALED_NOT_SCORED",
            "eligible_hypotheses_if_authorized_by_frozen_gate": final_eligible,
            "note": "This runner does not read or score 2025 candles. A separate one-time run is permitted only for hypotheses passing both earlier split gates.",
        },
        "authority": {
            "research_only": True, "decision_authority": False,
            "candidate_generation_authorized": False, "risk_gate_bypass": False,
            "paper_activation": False, "execution_enabled": False,
            "orders_placed": False, "deployment": False, "merge_to_main": False,
        },
    }
    (args.output_dir / "report.json").write_text(
        json.dumps(final_report, sort_keys=True, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "status": final_report["status"],
        "output_dir": str(args.output_dir),
        "dataset": dataset_audit,
        "final_eligible": final_eligible,
        "execution_enabled": False,
        "orders_placed": False,
    }, sort_keys=True))


if __name__ == "__main__":
    main()
