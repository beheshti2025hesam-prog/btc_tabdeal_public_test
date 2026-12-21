#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = Path("/tmp/hes-sde04-funding-data-v1/site-packages")
if SITE.exists():
    sys.path.insert(0, str(SITE))
sys.path.insert(0, str(ROOT / "research" / "sde04"))

import funding_crowding_v1 as sde04
import shared_r3_futures_simulator_v2 as simulator

EXPECTED_PREREG_SHA256 = "a7ae6020d46e6c3a5e691773d581dafb4c8a3aab11fec23cb123108b91e3e045"


def verify_archive_manifest(raw_dir: Path, data_root: Path) -> dict:
    raw_manifest_path = raw_dir / "raw_manifest.json"
    mark_manifest_path = raw_dir / "mark_manifest.json"
    gap_manifest_path = raw_dir / "gap_repair_manifest.json"
    audit_path = raw_dir / "data_audit.json"
    for p in (raw_manifest_path, mark_manifest_path, gap_manifest_path, audit_path):
        if not p.exists():
            raise FileNotFoundError(p)
    evidence_dir = ROOT / "evidence/sde04_funding_crowding_v1_20261221"
    for name, external_path in (
        ("raw_manifest.json", raw_manifest_path),
        ("mark_manifest.json", mark_manifest_path),
        ("gap_repair_manifest.json", gap_manifest_path),
        ("data_audit.json", audit_path),
    ):
        committed_path = evidence_dir / name
        if not committed_path.exists() or sde04.sha256_file(external_path) != sde04.sha256_file(committed_path):
            raise ValueError(f"external provenance manifest differs from committed evidence: {name}")
    normalized_manifest_path = evidence_dir / "normalized_data_manifest.json"
    normalized_manifest = json.loads(normalized_manifest_path.read_text())
    for name, committed_path in (
        ("raw_manifest_sha256", evidence_dir / "raw_manifest.json"),
        ("mark_manifest_sha256", evidence_dir / "mark_manifest.json"),
        ("gap_repair_manifest_sha256", evidence_dir / "gap_repair_manifest.json"),
        ("data_audit_sha256", evidence_dir / "data_audit.json"),
    ):
        if normalized_manifest[name] != sde04.sha256_file(committed_path):
            raise ValueError(f"normalized manifest does not bind committed evidence: {name}")
    raw_manifest = json.loads(raw_manifest_path.read_text())
    mark_manifest = json.loads(mark_manifest_path.read_text())
    gap_manifest = json.loads(gap_manifest_path.read_text())
    audit = json.loads(audit_path.read_text())

    verified = 0
    for month in raw_manifest["months"]:
        for key in ("candlesticks_5m", "funding_applies"):
            item = month[key]
            p = raw_dir / "raw" / item["file"]
            if not p.exists() or sde04.sha256_file(p) != item["sha256"]:
                raise ValueError(f"raw archive hash mismatch: {p}")
            verified += 1
    for month in mark_manifest["months"]:
        item = month["mark_prices"]
        p = raw_dir / "raw" / item["file"]
        if not p.exists() or sde04.sha256_file(p) != item["sha256"]:
            raise ValueError(f"mark archive hash mismatch: {p}")
        verified += 1
    for month in gap_manifest["months"]:
        p = raw_dir / "raw" / month["file"]
        if not p.exists() or sde04.sha256_file(p) != month["sha256"]:
            raise ValueError(f"1m gap-repair source hash mismatch: {p}")
        verified += 1
    expected_archive_count = len(raw_manifest["months"]) * 2 + len(mark_manifest["months"]) + len(gap_manifest["months"])
    if verified != expected_archive_count:
        raise ValueError("raw archive manifest count mismatch")

    normalized = {}
    for name in ("futures_5m.csv", "mark_5m.csv", "funding_applies.csv"):
        p = data_root / name
        with p.open() as f:
            rows = sum(1 for _ in f) - 1
        actual = {"sha256": sde04.sha256_file(p), "bytes": p.stat().st_size, "rows": rows}
        expected = normalized_manifest["normalized_files"][name]
        if actual["sha256"] != expected["sha256"] or actual["rows"] != expected["rows"]:
            raise ValueError(f"normalized dataset differs from committed manifest: {name}")
        normalized[name] = actual
    crosscheck = evidence_dir / "funding_archive_crosscheck.csv"
    expected_crosscheck = normalized_manifest["funding_api_archive_crosscheck"]
    if sde04.sha256_file(crosscheck) != expected_crosscheck["sha256"]:
        raise ValueError("funding API/archive cross-check differs from committed evidence")
    return {
        "raw_manifest_sha256": sde04.sha256_file(raw_manifest_path),
        "mark_manifest_sha256": sde04.sha256_file(mark_manifest_path),
        "gap_repair_manifest_sha256": sde04.sha256_file(gap_manifest_path),
        "data_audit_sha256": sde04.sha256_file(audit_path),
        "verified_raw_archive_files": verified,
        "raw_months": len(raw_manifest["months"]),
        "mark_months": len(mark_manifest["months"]),
        "gap_repair_months": len(gap_manifest["months"]),
        "normalized_files": normalized,
        "normalized_data_manifest_sha256": sde04.sha256_file(normalized_manifest_path),
        "funding_api_archive_crosscheck_sha256": expected_crosscheck["sha256"],
        "data_audit": audit,
    }


def build_cfg(cost: dict):
    return simulator.Cfg(
        leverage=1.0,
        risk_pct=0.0025,
        fee=cost["fee"],
        slip=cost["slip"],
        mmr=0.003,
        atr_sl=1.0,
        tp_r=1.0,
        max_hold=sde04.MAX_HOLD_15M_BARS,
        min_stop_pct=sde04.MIN_STOP_PCT,
        daily_loss=1.0,
        max_consec_loss=1000,
        cooldown_bars=0,
        start_equity=1000.0,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, default=Path("/tmp/hes-sde04-funding-data-v1/normalized"))
    parser.add_argument("--raw-dir", type=Path, default=Path("/tmp/hes-sde04-funding-data-v1"))
    parser.add_argument("--output-dir", type=Path, default=ROOT / "reports/research/sde04_funding_crowding_v1_20261221")
    args = parser.parse_args()
    if args.output_dir.exists():
        raise SystemExit(f"refusing to overwrite existing output directory: {args.output_dir}")

    prereg = ROOT / "docs/research/SDE04_FUNDING_CROWDING_PREREGISTRATION_V1_2026-12-21.md"
    prereg_sha = sde04.sha256_file(prereg)
    if prereg_sha != EXPECTED_PREREG_SHA256:
        raise ValueError("frozen preregistration SHA-256 mismatch; refusing to score")
    source_original_sha = "64a785f01bfbb22c0a50c2edc9f285a7332eb8daa3c3471241f193c345631dcc"
    simulator_path = ROOT / "research/sde04/shared_r3_futures_simulator_v2.py"
    simulator_patched_sha = sde04.sha256_file(simulator_path)
    if simulator_patched_sha != "f014ef2903a09f7997aa95235ec9e8bbe12b2852cbbf9872d921e8f5f5e924c2":
        raise ValueError("unexpected shared simulator patched hash")

    provenance = verify_archive_manifest(args.raw_dir, args.data_dir)
    normalized_manifest_path = ROOT / "evidence/sde04_funding_crowding_v1_20261221/normalized_data_manifest.json"
    provenance["normalized_data_manifest_sha256"] = sde04.sha256_file(normalized_manifest_path)
    execution, mark, funding = sde04.load_dataset(args.data_dir)
    signal15 = sde04.build_signal_bars(execution)
    provenance["funding_timestamp_offset_seconds"] = {
        str(int(k)): int(v) for k, v in funding.index.map(lambda x: int(x.timestamp()) % 900).value_counts().sort_index().items()
    }
    provenance["continuous_15m_segments"] = len(sde04.contiguous_signal_segments(signal15))
    args.output_dir.mkdir(parents=True, exist_ok=False)

    decisions, candidates = sde04.generate_decisions(signal15, execution, mark, funding, prereg_sha)
    for rec in decisions:
        rec["preregistration_sha256"] = prereg_sha
        rec["normalized_data_manifest_sha256"] = provenance["normalized_data_manifest_sha256"]
    results = {}
    primary_trades = []
    cost_outcomes = {}
    for split in sde04.SPLITS:
        results[split] = {}
        for cost_name, cost in sde04.COSTS.items():
            cfg = build_cfg(cost)
            trades, nonfills = sde04.run_split(
                split, signal15, execution, mark, funding,
                candidates[split], cfg, simulator,
            )
            summary = sde04.summarize_trades(trades, split, cost_name)
            summary.update({
                "candidate_count": len(candidates[split]),
                "nonfill_count": len(nonfills),
                "round_trip_cost_bps": cost["round_trip_bps"],
                "cost_evidence_status": "UNVERIFIED",
                "execution_scope": "gateio/usdt_perpetual/BTC_USDT_research_only",
            })
            results[split][cost_name] = summary
            cost_outcomes[f"{split}_{cost_name}"] = (trades, nonfills)
            if cost_name == "32BPS":
                primary_trades.extend(trades)
                by_id = {str(t.get("candidate_id")): t for t in trades}
                nonfill_by_id = {x["candidate_id"]: x for x in nonfills}
                for rec in decisions:
                    if rec.get("split") != split or rec.get("status") != "CANDIDATE":
                        continue
                    cid = rec.get("candidate_id")
                    if cid in by_id:
                        trade = by_id[cid]
                        rec["status"] = "RESOLVED"
                        rec["outcome"] = sde04.json_safe({
                            "exit_time": trade["t"], "entry_time": trade["entry_time"],
                            "side": trade["side"], "pnl": trade["pnl"], "net_R": trade["R"],
                            "exit_reason": trade["reason"], "funding_pnl": trade["funding_pnl"],
                            "bars_held": trade["bars"],
                        })
                    elif cid in nonfill_by_id:
                        rec["status"] = nonfill_by_id[cid]["status"]
                        rec["reason"] = nonfill_by_id[cid]["reason"]

    unresolved_candidate_events = sum(1 for rec in decisions if rec.get("status") == "CANDIDATE")
    unexplained_nonfills = sum(
        1 for split in sde04.SPLITS
        for item in cost_outcomes[f"{split}_32BPS"][1]
        if item["status"] == "SIMULATOR_NOT_FILLED"
    )
    oos = results["OOS"]["32BPS"]
    val = results["VALIDATION"]["32BPS"]
    cost_evidence_verified = False  # Central Tabdeal verifier is UNVERIFIED at preregistration time.
    gates = {
        "oos_resolved_trades_ge_100": oos["trades"] >= 100,
        "oos_win_rate_gt_90_percent": oos["win_rate"] is not None and oos["win_rate"] > 0.90,
        "oos_mean_net_R_positive": oos["mean_net_R"] is not None and oos["mean_net_R"] > 0,
        "oos_total_net_R_ge_3": oos["total_net_R"] >= 3.0,
        "oos_profit_factor_gt_1": oos["profit_factor"] == "INF" or (oos["profit_factor"] is not None and oos["profit_factor"] > 1.0),
        "oos_bootstrap_ci_lower_positive": oos["bootstrap_mean_net_R_95ci"] is not None and oos["bootstrap_mean_net_R_95ci"][0] > 0,
        "validation_mean_net_R_positive": val["mean_net_R"] is not None and val["mean_net_R"] > 0,
        "all_candidate_events_accounted_for": unresolved_candidate_events == 0,
        "no_unexplained_simulator_nonfills_all_splits": unexplained_nonfills == 0,
        "verified_exact_scope_execution_costs": cost_evidence_verified,
    }
    performance_gates = {k:v for k,v in gates.items() if k != "verified_exact_scope_execution_costs"}
    if oos["trades"] < 100:
        performance_screen = "INSUFFICIENT_EVIDENCE"
        acceptance = "INSUFFICIENT_EVIDENCE"
    elif all(performance_gates.values()):
        performance_screen = "PASS"
        acceptance = "ACCEPTED" if cost_evidence_verified else "CONDITIONAL_NOT_ACCEPTED_COST_UNVERIFIED"
    else:
        performance_screen = "FAIL"
        acceptance = "NOT_ACCEPTED"

    journal = sde04.hash_chain([sde04.json_safe(x) for x in decisions])
    journal_path = args.output_dir / "events_32bps.jsonl"
    with journal_path.open("w") as f:
        for rec in journal:
            f.write(sde04.canonical_json(rec) + "\n")

    outcomes_manifest = {}
    for label, (trades, nonfills) in cost_outcomes.items():
        rows = []
        for trade in trades:
            rows.append(sde04.json_safe({
                "schema": "hes_sde04_funding_crowding_outcome_v1",
                "split": label.split("_")[0], "cost": label.split("_",1)[1],
                "candidate_id": trade.get("candidate_id"),
                "preregistration_sha256": prereg_sha,
                "normalized_data_manifest_sha256": provenance["normalized_data_manifest_sha256"],
                "signal_time": trade.get("signal_time"), "entry_time": trade.get("entry_time"),
                "exit_time": trade.get("t"), "side": trade.get("side"),
                "pnl": trade.get("pnl"), "net_R": trade.get("R"),
                "exit_reason": trade.get("reason"), "funding_pnl": trade.get("funding_pnl"),
                "bars_held": trade.get("bars"),
            }))
        for nf in nonfills:
            rows.append({"schema":"hes_sde04_funding_crowding_nonfill_v1","split":label.split("_")[0],
                         "cost":label.split("_",1)[1],"preregistration_sha256":prereg_sha,
                         "normalized_data_manifest_sha256":provenance["normalized_data_manifest_sha256"],**nf})
        rows.sort(key=lambda x: (str(x.get("signal_time") or ""), str(x.get("candidate_id") or "")))
        chain = sde04.hash_chain(rows)
        path = args.output_dir / f"outcomes_{label}.jsonl"
        with path.open("w") as f:
            for rec in chain:
                f.write(sde04.canonical_json(rec) + "\n")
        outcomes_manifest[path.name] = {"rows":len(chain),"sha256":sde04.sha256_file(path)}

    report = {
        "schema": "hes_sde04_funding_crowding_report_v1",
        "research_only": True, "decision_authority": False, "execution_enabled": False,
        "orders_placed": False, "preregistration_sha256": prereg_sha,
        "shared_simulator_source_sha256": source_original_sha,
        "shared_simulator_patched_sha256": simulator_patched_sha,
        "data_provenance": provenance,
        "dataset_rows": {"execution_5m":len(execution),"mark_5m":len(mark),"signal_15m":len(signal15),"funding_events":len(funding)},
        "split_results": results, "acceptance_gates": gates,
        "performance_screen_status": performance_screen,
        "acceptance_status": acceptance, "net_performance_eligible": bool(cost_evidence_verified and acceptance == "ACCEPTED"),
        "unexplained_simulator_nonfills_all_splits": unexplained_nonfills,
        "unresolved_candidate_events": unresolved_candidate_events,
        "important_limitations": [
            "All trading cost models are unverified assumptions; none is measured account-specific evidence.",
            "Gate.io public perpetual results do not establish Tabdeal transferability.",
            "This experiment uses 1x maximum leverage and no production Mother/Risk Gate authority.",
            "A result cannot authorize Paper or Live execution.",
        ],
        "outcome_journals": outcomes_manifest,
        "event_journal": {"file":journal_path.name,"rows":len(journal),"sha256":sde04.sha256_file(journal_path),
                          "last_event_hash":journal[-1]["event_hash"] if journal else None},
    }
    report_path = args.output_dir / "report.json"
    report_path.write_text(json.dumps(sde04.json_safe(report),indent=2,sort_keys=True)+"\n")
    print(json.dumps({
        "output_dir":str(args.output_dir),"acceptance_status":acceptance,
        "oos_32bps":oos,"validation_32bps":val,"gates":gates,
        "performance_screen_status":performance_screen,
        "unexplained_simulator_nonfills_all_splits":unexplained_nonfills,
        "unresolved_candidate_events":unresolved_candidate_events,
        "event_rows":len(journal),"report_sha256":sde04.sha256_file(report_path),
        "event_journal_sha256":sde04.sha256_file(journal_path),
    },indent=2,default=str))


if __name__ == "__main__":
    main()
