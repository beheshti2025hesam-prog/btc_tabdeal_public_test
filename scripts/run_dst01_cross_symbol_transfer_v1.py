#!/usr/bin/env python3
"""Preregistered DST-01 cross-symbol transfer screen; never accesses 2025."""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import random
import statistics
import tempfile
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from research.dst01_donchian_trend_adapter_v1 import ADAPTER_ID, build_dst01_donchian_trend_v1_adapter
from research.historical_hypothesis_replay_v1 import (
    ChronologicalSplit, canonical_sha256, freeze_hypothesis,
    inventory_candle_jsonl, run_historical_replay, verify_event_chain,
)

DATA_ROOT = Path("/opt/hes-trade-agent/data/research/msr01_gateio_spot_multi_symbol_2023_2024_v1")
PREREG_PATH = ROOT / "reports/research/DST01_CROSS_SYMBOL_TRANSFER_PREREG_V1_2026-12-24.json"
UNIVERSE = ("ETH_USDT", "BNB_USDT", "XRP_USDT", "ADA_USDT", "DOGE_USDT", "SOL_USDT",
            "DOT_USDT", "LTC_USDT", "TRX_USDT", "ETC_USDT", "BCH_USDT", "LINK_USDT",
            "AVAX_USDT", "ATOM_USDT")
MONTHS = tuple(f"{year}{month:02d}" for year in (2023, 2024) for month in range(1, 13))
MANIFEST_SHA256 = "da2aadb650885f91c4fe952cd873e0f6175ec4de2ba1f1f44b5e0c7c30a2c804"
SUBSET_SHA256 = "7e13afb526e09d706116efc4996f1201e31ed9d414459bcd619978e966d49595"
ORIGINAL_PREREG_SHA256 = "0f38c35ee21ce3217d83a38a471b0a6a6255f0c89bf72a8c6e635d4248587e45"
DEFINITION = {
    "entry": "DONCHIAN55_CLOSE_BREAKOUT_NEXT_OPEN",
    "stop": "FIXED_2X_SMA_TR20_FROM_ACTUAL_ENTRY",
    "exit": "OPPOSITE_DONCHIAN20_CLOSE_NEXT_OPEN",
    "collision": "STOP_FIRST_ADVERSE_GAP_OPEN",
    "position_policy": "ONE_POSITION_PER_SYMBOL_NO_PYRAMIDING",
}
COSTS = (20, 32, 40, 50)
SPLITS = (
    ChronologicalSplit("DEVELOPMENT_2023", 1672531200, 1704067200, "DEVELOPMENT", 0),
    ChronologicalSplit("EXPLORATORY_2024", 1704067200, 1735689600, "EXPLORATORY", 0),
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_manifest() -> tuple[dict[str, Any], str, str, list[dict[str, Any]]]:
    path = DATA_ROOT / "manifest.json"
    if not path.is_file() or _sha256(path) != MANIFEST_SHA256:
        raise ValueError("DST01_SOURCE_MANIFEST_HASH_MISMATCH")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest.get("integrity_status") != "PASS":
        raise ValueError("DST01_SOURCE_MANIFEST_INTEGRITY_NOT_PASS")
    if manifest.get("holdout_2025") != "NOT_REQUESTED_NOT_DOWNLOADED_NOT_READ":
        raise ValueError("DST01_2025_SEAL_ATTESTATION_MISSING")
    if tuple(manifest.get("months", ())) != MONTHS:
        raise ValueError("DST01_MONTH_SCOPE_MISMATCH")
    if manifest.get("timeframes", {}).get("4h") != 14400:
        raise ValueError("DST01_TIMEFRAME_SCOPE_MISMATCH")
    if tuple(symbol for symbol in manifest.get("symbols", ()) if symbol != "BTC_USDT") != UNIVERSE:
        raise ValueError("DST01_SYMBOL_UNIVERSE_MISMATCH")
    entries = sorted((item for item in manifest.get("files", ())
                      if item.get("timeframe") == "4h" and item.get("symbol") in UNIVERSE),
                     key=lambda item: (item["symbol"], item["month"]))
    if len(entries) != len(UNIVERSE) * len(MONTHS):
        raise ValueError("DST01_SOURCE_FILE_COUNT_MISMATCH")
    subset = {
        "schema": "hes_dst01_cross_symbol_source_manifest_v1", "symbols": list(UNIVERSE),
        "timeframe": "4h", "months": list(MONTHS),
        "files": [{key: item[key] for key in (
            "symbol", "month", "sha256_compressed", "rows", "first_open_time", "last_open_time"
        )} for item in entries],
    }
    subset_hash = canonical_sha256(subset)
    if subset_hash != SUBSET_SHA256:
        raise ValueError("DST01_SOURCE_SUBSET_HASH_MISMATCH")
    return manifest, _sha256(path), subset_hash, entries


def _load_symbol_rows(symbol: str, entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    previous = None
    for item in entries:
        if item["symbol"] != symbol:
            continue
        month = item["month"]
        if month not in MONTHS:
            raise ValueError("DST01_MONTH_OUTSIDE_PREREGISTERED_SCOPE")
        if (item.get("error") is not None or item.get("duplicate_timestamps") != 0
                or item.get("intra_file_gaps") != 0 or item.get("invalid_rows") != 0):
            raise ValueError(f"DST01_MANIFEST_MONTH_QUALITY_FAILURE:{symbol}:{month}")
        path = DATA_ROOT / "raw" / "4h" / symbol / f"{month}.csv.gz"
        if _sha256(path) != item["sha256_compressed"]:
            raise ValueError(f"DST01_COMPRESSED_SOURCE_HASH_MISMATCH:{symbol}:{month}")
        month_rows = []
        with gzip.open(path, "rt", encoding="utf-8", newline="") as source:
            for raw in csv.reader(source):
                if len(raw) != 6:
                    raise ValueError(f"DST01_CSV_COLUMN_COUNT_INVALID:{symbol}:{month}")
                stamp, volume, close, high, low, op = raw
                row = {
                    "open_time": int(stamp), "open": float(op), "high": float(high),
                    "low": float(low), "close": float(close), "volume": float(volume),
                    "closed": True, "source": "gateio_public_spot", "symbol": symbol,
                    "timeframe": "4h",
                }
                month_rows.append(row)
        if (len(month_rows) != item["rows"] or not month_rows
                or month_rows[0]["open_time"] != item["first_open_time"]
                or month_rows[-1]["open_time"] != item["last_open_time"]):
            raise ValueError(f"DST01_MONTH_MANIFEST_MISMATCH:{symbol}:{month}")
        if any(b["open_time"] - a["open_time"] != 14400 for a, b in zip(month_rows, month_rows[1:])):
            raise ValueError(f"DST01_MONTH_GAP_OR_DUPLICATE:{symbol}:{month}")
        if previous is not None and month_rows[0]["open_time"] - previous != 14400:
            raise ValueError(f"DST01_CROSS_MONTH_GAP_OR_DUPLICATE:{symbol}:{month}")
        previous = month_rows[-1]["open_time"]
        rows.extend(month_rows)
    if len(rows) != 4386:
        raise ValueError(f"DST01_SYMBOL_ROW_COUNT_MISMATCH:{symbol}")
    return rows


def _frozen_hypothesis(prereg_sha: str, subset_hash: str, manifest_hash: str) -> dict[str, Any]:
    return freeze_hypothesis({
        "schema": "hes_frozen_research_hypothesis_v1",
        "hypothesis_id": "DST01-XFER-14ALT-2023-2024-V1",
        "hypothesis_version": "1.0.0",
        "source_system": "DST01_FROZEN_CROSS_SYMBOL_TRANSFER",
        "adapter_id": ADAPTER_ID,
        "definition": DEFINITION,
        "source_hashes": {
            "original_dst01_preregistration_sha256": ORIGINAL_PREREG_SHA256,
            "transfer_preregistration_sha256": prereg_sha,
            "source_manifest_sha256": manifest_hash,
            "symbol_subset_manifest_sha256": subset_hash,
        },
        "status": "PREREGISTERED",
        "preregistration_sha256": prereg_sha,
    })


def _month_key(timestamp: int) -> str:
    return datetime.fromtimestamp(timestamp, timezone.utc).strftime("%Y-%m")


def _wilson(wins: int, total: int, z: float = 1.959963984540054):
    if total <= 0:
        return None
    proportion = wins / total
    denominator = 1.0 + z * z / total
    center = (proportion + z * z / (2.0 * total)) / denominator
    half = z * ((proportion * (1.0 - proportion) / total + z * z / (4.0 * total * total)) ** 0.5) / denominator
    return [max(0.0, center - half), min(1.0, center + half)]


def _summary(trades: list[dict[str, Any]], cost_bps: int, months: tuple[str, ...], seed: int) -> dict[str, Any]:
    trades = sorted(trades, key=lambda trade: (int(trade["entry_time"]), str(trade.get("symbol", "")), str(trade.get("trade_id", ""))))
    net = [float(t["net_r_by_cost_bps"][str(cost_bps)]) for t in trades]
    gross = [float(t["gross_r"]) for t in trades]
    wins = [value for value in net if value > 0]
    gross_wins = [value for value in gross if value > 0]
    losses = [value for value in net if value < 0]
    groups: dict[str, list[float]] = {month: [] for month in months}
    for trade, value in zip(trades, net):
        groups[_month_key(int(trade["entry_time"]))].append(value)
    ci = None
    if len(months) >= 2 and trades:
        rng = random.Random(seed)
        estimates = []
        for _ in range(10_000):
            sample_months = [rng.choice(months) for _ in months]
            sample = [value for month in sample_months for value in groups[month]]
            if sample:
                estimates.append(statistics.mean(sample))
        if len(estimates) >= 9_000:
            estimates.sort()
            lower_index = int(0.025 * (len(estimates) - 1))
            upper_index = int(0.975 * (len(estimates) - 1))
            ci = [estimates[lower_index], estimates[upper_index]]
    curve = peak = drawdown = 0.0
    for value in net:
        curve += value
        peak = max(peak, curve)
        drawdown = max(drawdown, peak - curve)
    return {
        "n": len(trades), "long": sum(t["direction"] == "LONG" for t in trades),
        "short": sum(t["direction"] == "SHORT" for t in trades),
        "gross_win_rate": len(gross_wins) / len(gross) if gross else None,
        "net_win_rate": len(wins) / len(net) if net else None,
        "wilson_95_net_win_rate": _wilson(len(wins), len(net)),
        "mean_gross_r": statistics.mean(gross) if gross else None,
        "mean_net_r": statistics.mean(net) if net else None,
        "net_profit_factor": sum(wins) / -sum(losses) if losses else (None if not wins else "INFINITE"),
        "worst_net_r": min(net) if net else None,
        "max_drawdown_r_diagnostic": drawdown if net else None,
        "month_block_bootstrap_95_ci": ci,
        "active_months": sum(bool(values) for values in groups.values()),
    }



def _split_trade_sets(all_trades: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Return canonical split cohorts and the pooled cohort without relabeling events."""
    return {
        "DEVELOPMENT_2023": [trade for trade in all_trades if trade.get("split_id") == "DEVELOPMENT_2023"],
        "EXPLORATORY_2024": [trade for trade in all_trades if trade.get("split_id") == "EXPLORATORY_2024"],
        "ALL_2023_2024": list(all_trades),
    }

def _write_immutable(path: Path, payload: dict[str, Any]) -> None:
    encoded = (json.dumps(payload, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()
    if path.exists():
        if path.read_bytes() != encoded:
            raise ValueError("DST01_IMMUTABLE_REPORT_CONFLICT")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("xb") as stream:
        stream.write(encoded)
        stream.flush()
        import os
        os.fsync(stream.fileno())
    temporary.replace(path)


def run(*, output_root: Path, preflight_only: bool) -> dict[str, Any]:
    prereg_bytes = PREREG_PATH.read_bytes()
    prereg_sha = hashlib.sha256(prereg_bytes).hexdigest()
    prereg = json.loads(prereg_bytes)
    if prereg.get("status") != "PREREGISTERED_BEFORE_SCORING" or prereg.get("hypothesis_id") != "DST01-XFER-14ALT-2023-2024-V1":
        raise ValueError("DST01_TRANSFER_PREREGISTRATION_INVALID")
    if prereg.get("source", {}).get("holdout_2025") != "NOT_REQUESTED_NOT_DOWNLOADED_NOT_READ":
        raise ValueError("DST01_2025_SEAL_INVALID")
    manifest, manifest_hash, subset_hash, entries = _load_manifest()
    if (prereg.get("source", {}).get("dataset_manifest_sha256") != manifest_hash
            or prereg.get("source", {}).get("symbol_subset_manifest_sha256") != subset_hash):
        raise ValueError("DST01_PREREG_SOURCE_HASH_MISMATCH")
    frozen = _frozen_hypothesis(prereg_sha, subset_hash, manifest_hash)
    loaded_by_symbol = {symbol: _load_symbol_rows(symbol, entries) for symbol in UNIVERSE}
    if preflight_only:
        return {"status": "PREFLIGHT_PASS_NO_REPLAY", "symbols": len(UNIVERSE),
                "rows": sum(len(rows) for rows in loaded_by_symbol.values()),
                "compressed_files_verified": len(entries), "dataset_manifest_sha256": manifest_hash,
                "symbol_subset_manifest_sha256": subset_hash, "preregistration_sha256": prereg_sha,
                "holdout_2025": "NOT_REQUESTED_NOT_DOWNLOADED_NOT_READ"}

    run_reports = []
    all_trades: list[dict[str, Any]] = []
    per_symbol: dict[str, Any] = {}
    for symbol in UNIVERSE:
        rows = loaded_by_symbol[symbol]
        with tempfile.TemporaryDirectory(prefix="hes-dst01-transfer-") as temp_dir:
            normalized = Path(temp_dir) / f"{symbol}_4h.jsonl"
            normalized.write_text("".join(json.dumps(row, sort_keys=True, allow_nan=False) + "\n" for row in rows), encoding="utf-8")
            inventory, dataset_manifest = inventory_candle_jsonl(
                temp_dir, normalized.name, dataset_id=f"DST01_XFER_{symbol}_4H_2023_2024",
                venue="gateio_public_spot", market="spot", symbol=symbol, timeframe="4h",
                timeframe_seconds=14400, access_class="MIXED_DEVELOPMENT_EXPLORATORY",
                max_rows=len(rows),
            )
            adapter = build_dst01_donchian_trend_v1_adapter(full_rows=inventory)
            report = run_historical_replay(
                frozen_hypothesis=frozen, rows=inventory, manifest=dataset_manifest,
                splits=SPLITS, adapters={ADAPTER_ID: adapter},
                output_dir=output_root / symbol,
            )
        ledger_path = output_root / symbol / f"{report['run_id']}.events.jsonl"
        events = [json.loads(line) for line in ledger_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        if verify_event_chain(events)[1] != report["events_sha256"]:
            raise ValueError(f"DST01_LEDGER_VERIFY_FAILED:{symbol}")
        trades = [event for event in events if event.get("event_type") == "RESOLVED"]
        for trade in trades:
            trade["split_id"] = next((event.get("split_id") for event in events
                                      if event.get("event_type") == "RESOLVED"
                                      and event.get("trade_id") == trade.get("trade_id")), None)
        all_trades.extend(trades)
        per_symbol[symbol] = {"resolved_n": len(trades), "long": sum(t["direction"] == "LONG" for t in trades),
                              "short": sum(t["direction"] == "SHORT" for t in trades),
                              "summaries": {str(cost): _summary(
                                  trades, cost, tuple(f"{year}-{month:02d}" for year in (2023, 2024) for month in range(1, 13)),
                                  20261224 + cost) for cost in COSTS},
                              "run_id": report["run_id"], "report_sha256": report["report_sha256"],
                              "events_sha256": report["events_sha256"], "event_count": report["event_count"],
                              "event_counts": report["event_counts"],
                              "idempotent_replay": bool(report.get("idempotent_replay", False)),
                              "ledger_path": str(ledger_path)}
        run_reports.append({"symbol": symbol, "run_id": report["run_id"],
                            "report_sha256": report["report_sha256"],
                            "events_sha256": report["events_sha256"], "event_count": report["event_count"],
                            "event_counts": report["event_counts"],
                            "idempotent_replay": bool(report.get("idempotent_replay", False))})

    split_months = {
        "DEVELOPMENT_2023": tuple(f"2023-{month:02d}" for month in range(1, 13)),
        "EXPLORATORY_2024": tuple(f"2024-{month:02d}" for month in range(1, 13)),
        "ALL_2023_2024": tuple(f"{year}-{month:02d}" for year in (2023, 2024) for month in range(1, 13)),
    }
    by_split = _split_trade_sets(all_trades)
    # Event ledger split IDs are canonical; aggregate every frozen cost scenario.
    summaries = {scope: {str(cost): _summary(trades, cost, months, 20261224 + cost)
                         for cost in COSTS}
                 for scope, (trades, months) in {
                     "DEVELOPMENT_2023": (by_split["DEVELOPMENT_2023"], split_months["DEVELOPMENT_2023"]),
                     "EXPLORATORY_2024": (by_split["EXPLORATORY_2024"], split_months["EXPLORATORY_2024"]),
                     "ALL_2023_2024": (by_split["ALL_2023_2024"], split_months["ALL_2023_2024"]),
                 }.items()}
    primary = summaries["ALL_2023_2024"]["32"]
    symbols_with_ten = sum(item["resolved_n"] >= 10 for item in per_symbol.values())
    dev = summaries["DEVELOPMENT_2023"]["32"]
    exp = summaries["EXPLORATORY_2024"]["32"]
    ci = primary["month_block_bootstrap_95_ci"]
    def pf_above_one(value):
        return value == "INFINITE" or (isinstance(value, (int, float)) and value > 1)

    acceptance = {
        "resolved_n_min_100": primary["n"] >= 100,
        "long_min_30": primary["long"] >= 30,
        "short_min_30": primary["short"] >= 30,
        "symbols_with_10_resolved_min_10": symbols_with_ten >= 10,
        "mean_net_r_positive": isinstance(primary["mean_net_r"], (int, float)) and primary["mean_net_r"] > 0,
        "net_profit_factor_above_1": pf_above_one(primary["net_profit_factor"]),
        "month_block_ci_lower_positive": ci is not None and ci[0] > 0,
        "development_mean_net_r_positive": isinstance(dev["mean_net_r"], (int, float)) and dev["mean_net_r"] > 0,
        "exploratory_mean_net_r_positive": isinstance(exp["mean_net_r"], (int, float)) and exp["mean_net_r"] > 0,
        "development_net_pf_above_1": pf_above_one(dev["net_profit_factor"]),
        "exploratory_net_pf_above_1": pf_above_one(exp["net_profit_factor"]),
    }
    superseded_path = output_root / "cross_symbol_transfer_report.json"
    superseded_sha256 = None
    if superseded_path.is_file():
        prior_report = json.loads(superseded_path.read_text(encoding="utf-8"))
        superseded_sha256 = prior_report.get("report_sha256")
        prior_body = {key: value for key, value in prior_report.items() if key != "report_sha256"}
        if (prior_report.get("schema") != "hes_dst01_cross_symbol_transfer_report_v1"
                or not isinstance(superseded_sha256, str) or len(superseded_sha256) != 64
                or canonical_sha256(prior_body) != superseded_sha256):
            raise ValueError("DST01_PRIOR_AGGREGATE_REPORT_UNEXPECTED_OR_HASH_INVALID")
    report = {
        "schema": "hes_dst01_cross_symbol_transfer_report_v2",
        "supersedes_report_sha256": superseded_sha256,
        "supersedes_reason_code": "ALL_SCOPE_COHORT_SELECTOR_OMITTED_CANONICAL_SPLIT_IDS" if superseded_sha256 else None,
        "aggregation_only_reuse": bool(superseded_sha256 and all(item.get("idempotent_replay") is True for item in run_reports)),
        "status": "CROSS_SYMBOL_TRANSFER_SCREEN_PASS_RESEARCH_ONLY" if all(acceptance.values()) else "INSUFFICIENT_EVIDENCE_OR_REJECT",
        "hypothesis_id": frozen["hypothesis_id"], "hypothesis_sha256": frozen["hypothesis_sha256"],
        "preregistration_sha256": prereg_sha, "original_dst01_preregistration_sha256": ORIGINAL_PREREG_SHA256,
        "dataset_manifest_sha256": manifest_hash, "symbol_subset_manifest_sha256": subset_hash,
        "universe": list(UNIVERSE), "symbols_with_10_resolved": symbols_with_ten,
        "runs": run_reports, "per_symbol": per_symbol, "summaries": summaries,
        "acceptance": acceptance, "costs_verified": False,
        "evidence_class": "HISTORICAL_CROSS_SECTIONAL_RESEARCH_SIMULATION",
        "performance_eligible": False, "training_eligible": False,
        "research_only": True, "decision_authority": False, "mother_decision_authority": False,
        "confirmation_approved": False, "risk_approved": False, "risk_gate_bypass": False,
        "paper_activation": False, "execution_enabled": False, "orders_placed": False,
        "deployment": False, "no_2025_access": True,
        "limitations": [
            "2023-2024 historical cross-symbol transfer screen; not pristine temporal OOS.",
            "Gate.io Spot OHLCV is a price proxy; simulated shorts are not evidence of executable Spot shorts.",
            "32 bps and other cost scenarios are unverified assumptions; funding and futures contract effects are not modeled.",
            "Monthly block bootstrap preserves same-month cross-symbol clustering but not all serial dependence.",
            "R-series drawdown is diagnostic, not sized portfolio drawdown.",
        ],
    }
    report["report_sha256"] = canonical_sha256(report)
    _write_immutable(output_root / "cross_symbol_transfer_report_v2.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--preflight-only", action="store_true")
    mode.add_argument("--run", action="store_true")
    parser.add_argument("--output-root", type=Path, default=Path("/opt/hes-trade-agent/data/research/dst01_cross_symbol_transfer_v1"))
    args = parser.parse_args()
    result = run(output_root=args.output_root, preflight_only=args.preflight_only)
    print(json.dumps(result, sort_keys=True, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
