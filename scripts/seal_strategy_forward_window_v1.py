#!/usr/bin/env python3
"""Seal a forward-only HES strategy-family observation window.

Read-only with respect to feeds and trading: it validates append-only candle
files, captures their baseline prefix hashes, pins policy source hashes, and
writes one immutable research manifest. It never generates signals or orders.
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "evidence/research/strategy_family_forward_20261112/manifest.json"
FEEDS = {
    "1m": ("data/forward/global_market_candles_1m_v1.jsonl", 60),
    "15m": ("data/forward/global_market_candles_v1.jsonl", 900),
    "1h": ("data/forward/global_market_candles_1h_v1.jsonl", 3600),
    "4h": ("data/forward/global_market_candles_4h_v1.jsonl", 14400),
}
POLICY_FILES = {
    "strategy_policy_v1": "releases/f5d505567522555ee1be9c260e83085347515721/forward/strategy_policy_v1.py",
    "strategy_policy_v2": "releases/f5d505567522555ee1be9c260e83085347515721/forward/strategy_policy_v2.py",
    "strategy_evidence_provider_v1": "releases/f5d505567522555ee1be9c260e83085347515721/forward/strategy_evidence_provider_v1.py",
    "snapshot_analyzer": "releases/f5d505567522555ee1be9c260e83085347515721/scripts/analyze_gateio_snapshot_v1.py",
    "range_sweep_reclaim": "forward/range_opportunity_policy_v1.py",
    "range_band_reentry": "forward/range_band_reversion_policy_v1.py",
    "strategy_family_router": "forward/strategy_family_router_v1.py",
    "strategy_family_context": "forward/strategy_family_context_v1.py",
    "active_v2_forward_evaluator": "current/scripts/run_strategy_policy_v2_forward_eval.py",
    "precision_entry_journal": "current/scripts/run_precision_entry_journal_v1.py",
}
EXPECTED_PRIOR_HASHES = {
    "strategy_policy_v1": "7f7a71ad86f574340fab573b0ee735e7421d4b88203f8749cabb73e4bda08103",
    "strategy_policy_v2": "78012b9dbbef6d73b2eda5708f099391532e201dae91d46a206bbed7a4f165b1",
    "strategy_evidence_provider_v1": "e0a03ffc16bd8f3961e0543aaa3c97a4014cdbbc89032372dd34174516ab8efd",
    "snapshot_analyzer": "b888ffcd356261d505b2e832e024220e047c3b938f0741337458d130244e97b4",
    "range_sweep_reclaim": "6ac192f6b9a23c152fcb2c09325e6462ea5c374d2f59128ce76767db7fafcba9",
    "range_band_reentry": "bd4e8003c81ad33bc74431d0570d1df1917741114d64ebca22bb031c0221d02c",
}
PRIOR_REPORT = "evidence/research/strategy_family_comparison_20261112/report.json"
PRIOR_REPORT_SHA256 = "25328a6571ceca438f331775cc63465d6ed3110d529f552cd2956aece02fc0b7"
PRIOR_DATA_MANIFEST = "evidence/research/gateio_btcusdt_90d_20261104/manifest.json"
PRIOR_DATA_MANIFEST_SHA256 = "dcb978345a84cae88a06a422ee0c0df1ab79fe4787aba06d78eff29552100fb4"
MAX_STALE_SECONDS = {"1m": 180, "15m": 1800, "1h": 7200, "4h": 28800}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_and_validate(tf: str, relative: str, interval: int, now_epoch: int) -> dict:
    path = ROOT / relative
    raw = path.read_bytes()
    lines = raw.splitlines(keepends=True)
    rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
    if not rows:
        raise ValueError(f"{tf}: EMPTY_FEED")
    previous = None
    invalid = 0
    for index, row in enumerate(rows):
        try:
            if row.get("source") != "gateio_public_spot" or row.get("symbol") != "BTC_USDT":
                raise ValueError("SOURCE_OR_SYMBOL_MISMATCH")
            if row.get("timeframe") != tf or row.get("closed") is not True:
                raise ValueError("TIMEFRAME_OR_CLOSED_FLAG_INVALID")
            opened, closed = int(row["open_time"]), int(row["close_time"])
            if opened % interval or closed != opened + interval:
                raise ValueError("TIMESTAMP_GEOMETRY_INVALID")
            o, h, l, c, v = (float(row[k]) for k in ("open", "high", "low", "close", "volume"))
            if not all(math.isfinite(x) for x in (o, h, l, c, v)):
                raise ValueError("NON_FINITE_OHLCV")
            if min(o, h, l, c) <= 0 or v < 0 or h < max(o, l, c) or l > min(o, h, c):
                raise ValueError("OHLCV_GEOMETRY_INVALID")
            if previous is not None and opened - previous != interval:
                raise ValueError("DUPLICATE_OR_GAP")
            if closed > now_epoch + 60:
                raise ValueError("FUTURE_CANDLE")
            previous = opened
        except Exception as exc:
            invalid += 1
            raise ValueError(f"{tf}: INVALID_ROW_{index}: {exc}") from exc
    last = rows[-1]
    last_close = int(last["close_time"])
    age = now_epoch - last_close
    if age < 0 or age > MAX_STALE_SECONDS[tf]:
        raise ValueError(f"{tf}: FEED_STALE_OR_FUTURE age={age}")
    next_open = ((now_epoch // interval) + 1) * interval
    # The baseline prefix is later re-hashable even after the append-only feed grows.
    prefix = b"".join(lines)
    return {
        "path": relative,
        "baseline_rows": len(rows),
        "baseline_prefix_sha256": sha256(prefix),
        "baseline_file_sha256": sha256(raw),
        "first_open_time": int(rows[0]["open_time"]),
        "last_closed_open_time": int(last["open_time"]),
        "last_closed_close_time": last_close,
        "last_closed_close_utc": datetime.fromtimestamp(last_close, timezone.utc).isoformat(),
        "last_closed_age_seconds": age,
        "next_eligible_open_time": next_open,
        "next_eligible_open_utc": datetime.fromtimestamp(next_open, timezone.utc).isoformat(),
        "duplicate_count": 0,
        "gap_count": 0,
        "invalid_count": invalid,
    }


def main() -> None:
    if OUT.exists():
        raise SystemExit(f"REFUSE_OVERWRITE_EXISTING_MANIFEST: {OUT}")
    now = datetime.now(timezone.utc)
    now_epoch = int(now.timestamp())
    feed_records = {
        tf: read_and_validate(tf, relative, interval, now_epoch)
        for tf, (relative, interval) in FEEDS.items()
    }
    source_records = {}
    for key, relative in POLICY_FILES.items():
        path = ROOT / relative
        if not path.is_file():
            raise FileNotFoundError(relative)
        digest = sha256(path.read_bytes())
        expected = EXPECTED_PRIOR_HASHES.get(key)
        if expected and digest != expected:
            raise ValueError(f"PINNED_POLICY_HASH_MISMATCH:{key}:{digest}:{expected}")
        source_records[key] = {"path": relative, "sha256": digest, "immutable": relative.startswith("releases/")}
    prior_report_hash = sha256((ROOT / PRIOR_REPORT).read_bytes())
    prior_manifest_hash = sha256((ROOT / PRIOR_DATA_MANIFEST).read_bytes())
    if prior_report_hash != PRIOR_REPORT_SHA256:
        raise ValueError("PRIOR_COMPARISON_REPORT_HASH_MISMATCH")
    if prior_manifest_hash != PRIOR_DATA_MANIFEST_SHA256:
        raise ValueError("PRIOR_90D_MANIFEST_HASH_MISMATCH")
    runner_path = ROOT / "scripts/run_strategy_family_comparison_v1.py"
    runner_status = "AVAILABLE_AND_PINNED" if runner_path.exists() else "MISSING_REPRODUCIBLE_HISTORICAL_RUNNER"
    runner_hash = sha256(runner_path.read_bytes()) if runner_path.exists() else None
    manifest = {
        "schema": "hes_strategy_family_forward_window_manifest_v1",
        "protocol": "HES_STRATEGY_FAMILY_FORWARD_VALIDATION_V1",
        "status": "SEALED_START_COLLECTING",
        "created_at_utc": now.isoformat(),
        "review_not_before_utc": (now + timedelta(days=7)).isoformat(),
        "scope": {"source": "gateio_public_spot", "symbol": "BTC_USDT", "setup_timeframe": "15m", "precision_timeframe": "1m"},
        "window_rule": "Only closed candles with open_time >= each timeframe's next_eligible_open_time are forward observations. Earlier rows are context only. Feed files are append-only; baseline prefix hashes must remain unchanged.",
        "feed_baselines": feed_records,
        "policy_sources": source_records,
        "historical_comparison": {
            "report_path": PRIOR_REPORT, "report_sha256": prior_report_hash,
            "data_manifest_path": PRIOR_DATA_MANIFEST, "data_manifest_sha256": prior_manifest_hash,
            "runner_status": runner_status, "runner_sha256": runner_hash,
            "interpretation": "The 2026-11-12 90d family screen is exploratory and previously inspected. It is not a holdout and must not be re-labelled as out-of-sample.",
        },
        "candidate_families": {
            "trend_breakout": "Frozen active HES Strategy Policy V2 + existing causal structure evidence; no gate relaxation.",
            "trend_pullback": "Research-only candidate; requires a separately pinned, explicit pullback setup predicate before it can be scored.",
            "range_sweep_reclaim": "forward/range_opportunity_policy_v1.py; research-only.",
            "range_band_reentry": "forward/range_band_reversion_policy_v1.py; research-only.",
        },
        "execution_and_economics": {
            "execution_enabled": False, "orders_placed": False,
            "short_economics": "NOT_TESTABLE_FROM_GATEIO_SPOT",
            "round_trip_cost_sensitivity_bps": [10, 20, 30, 50],
            "costs_verified": False,
            "1m_role": "Entry refinement only after a valid 15m setup; not an independent signal authority.",
        },
        "evaluation_rules": {
            "entry": "Next eligible executable 15m open after a completed setup; 1m refinement is reported separately and cannot rewrite the 15m signal.",
            "max_holding_bars_15m": 96,
            "same_candle_stop_target": "STOP_FIRST_ADVERSE",
            "overlap": "One open position per family; overlapping signals retained as events but not counted as independent trades.",
            "report_cells": ["family", "regime", "direction", "chronological_fold"],
            "minimum_independent_resolved_trades_per_claimed_cell": 100,
            "promotion": "No promotion from this seven-day interim review; require verified costs, adequate independent sample, OOS stability, risk review, and paper validation.",
        },
        "known_blockers": [
            "The historical family-comparison runner used on 2026-11-12 was ephemeral and is not present; exact historical result reproduction is therefore blocked until a new retained runner is implemented and independently tested.",
            "Trend-pullback forward predicate must be explicitly pinned before scoring.",
            "Gate.io Spot cannot establish executable SHORT economics.",
            "Actual fees, spread, slippage, funding/borrow and intended execution instrument are not verified.",
        ],
        "safety": {"candidate_generation_authorized": False, "strategy_promoted": False, "execution_enabled": False, "orders_placed": False},
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    temp = OUT.with_suffix(".json.tmp")
    temp.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temp.replace(OUT)
    print(json.dumps({"manifest_path": str(OUT), "manifest_sha256": sha256(OUT.read_bytes()), "created_at_utc": now.isoformat(), "feed_rows": {tf: x["baseline_rows"] for tf, x in feed_records.items()}, "feed_integrity": {tf: {"gaps": x["gap_count"], "duplicates": x["duplicate_count"], "invalid": x["invalid_count"]} for tf, x in feed_records.items()}, "runner_status": runner_status, "policy_hashes_pinned": len(source_records), "execution_enabled": False, "orders_placed": False}, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
