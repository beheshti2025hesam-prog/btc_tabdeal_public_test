"""Frozen read-only development replay for timestamp-aware Mother Range structure."""
from __future__ import annotations

import bisect
from dataclasses import replace
import hashlib
import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from forward.candle_normalizer_v1 import Candle15m
from forward.market_structure_regime_policy_v2 import assess_structure_regime_v2
from forward.market_structure_regime_policy_v3_research import assess_structure_regime_v3_research
from forward.structure_policy_v1 import (
    build_structure_events_v1, confirm_swings_v1, label_confirmed_swings_v1,
)

DATA = Path("/opt/hes-trade-agent/evidence/research/gateio_btcusdt_90d_20261104")
FILES = {
    "15m": DATA / "hes-gateio-btcusdt-15m-90d-paginated-20261104T193800Z.jsonl",
    "1h": DATA / "hes-gateio-btcusdt-1h-90d-20261104T193847Z.jsonl",
    "4h": DATA / "hes-gateio-btcusdt-4h-90d-20261104T193851Z.jsonl",
}
SECONDS = {"15m": 900, "1h": 3600, "4h": 14400}
CUTOFF = datetime(2026, 11, 1, 0, 0, tzinfo=timezone.utc)
OUTPUT = ROOT / "research/range_mother_structure_alignment_v1/dev_archive_20260806_20261101.json"


def load(tf: str, path: Path):
    raw = path.read_bytes()
    selected_lines = []
    selected = []
    for line in raw.decode("utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if (
            row.get("schema") != "hes_global_candle_v1"
            or row.get("source") != "gateio_public_spot"
            or row.get("symbol") != "BTC_USDT"
            or row.get("timeframe") != tf
        ):
            raise ValueError("NONCANONICAL_SOURCE_SCOPE:" + tf)
        if row.get("closed") is not True:
            continue
        if int(row["close_time"]) >= int(CUTOFF.timestamp()):
            continue
        if int(row["close_time"]) != int(row["open_time"]) + SECONDS[tf]:
            raise ValueError("CANDLE_CLOSE_TIME_MISMATCH:" + tf)
        selected.append(row)
        selected_lines.append(line)
    selected.sort(key=lambda row: int(row["open_time"]))
    if len({int(row["open_time"]) for row in selected}) != len(selected):
        raise ValueError("DUPLICATE_CANDLE:" + tf)
    if any(
        int(selected[i + 1]["open_time"]) - int(selected[i]["open_time"]) != SECONDS[tf]
        for i in range(len(selected) - 1)
    ):
        raise ValueError("CANDLE_GAP:" + tf)
    used_raw = ("\n".join(selected_lines) + "\n").encode("utf-8")
    return selected, {
        "archive_path": str(path),
        "archive_sha256_raw": hashlib.sha256(raw).hexdigest(),
        "used_rows_sha256": hashlib.sha256(used_raw).hexdigest(),
        "used_closed_rows": len(selected),
        "first_open_utc": datetime.fromtimestamp(int(selected[0]["open_time"]), timezone.utc).isoformat(),
        "last_close_utc": datetime.fromtimestamp(int(selected[-1]["close_time"]), timezone.utc).isoformat(),
    }


def main() -> None:
    loaded = {tf: load(tf, path) for tf, path in FILES.items()}
    bars15, meta15 = loaded["15m"]
    bars1, meta1 = loaded["1h"]
    bars4, meta4 = loaded["4h"]
    candles = []
    for index, row in enumerate(bars15):
        open_dt = datetime.fromtimestamp(int(row["open_time"]), timezone.utc)
        close_dt = datetime.fromtimestamp(int(row["close_time"]), timezone.utc)
        candles.append(Candle15m(
            "BTC_USDT", "15m", open_dt, close_dt,
            Decimal(str(row["open"])), Decimal(str(row["high"])),
            Decimal(str(row["low"])), Decimal(str(row["close"])),
            Decimal(str(row.get("volume", 0))), 0, index, index, open_dt, close_dt,
        ))

    latest = candles[-1].close_time
    all_swings = confirm_swings_v1(candles, observed_at=latest)
    all_labeled = label_confirmed_swings_v1(all_swings)
    all_events = build_structure_events_v1(all_swings, observed_at=latest)
    swing_available_at = [swing.candle_time + timedelta(minutes=30) for swing in all_swings]
    h1_close_times = [int(row["close_time"]) for row in bars1]
    h4_close_times = [int(row["close_time"]) for row in bars4]

    v2_counts, v3_counts, transitions = Counter(), Counter(), Counter()
    contraction = Counter()
    age_bins = Counter()
    evaluated = 0

    for index, candle in enumerate(candles):
        if index < 219:
            continue
        observed = candle.close_time
        epoch = int(observed.timestamp())
        n1 = bisect.bisect_right(h1_close_times, epoch)
        n4 = bisect.bisect_right(h4_close_times, epoch)
        if n1 < 220 or n4 < 220:
            continue

        swing_count = bisect.bisect_right(swing_available_at, observed)
        labeled = all_labeled[:swing_count]
        causal_labels = [label for _, label in labeled if label != "UNCLASSIFIED"]
        # Event type/direction are determined only by the referenced swing and
        # its predecessors. Rebind observed_at to this snapshot after the
        # reference swing's confirmation delay; this is causal and avoids
        # rebuilding the full event history for every 15m observation.
        causal_events = [
            replace(event, observed_at=observed)
            for event in all_events
            if event.reference_candle_time + timedelta(minutes=30) <= observed
        ]
        directional = tuple(
            event for event in causal_events
            if event.event in ("BOS", "CHOCH")
            and event.direction in ("BULLISH", "BEARISH")
        )
        if any(event.observed_at != observed for event in directional):
            raise ValueError("NONCAUSAL_STRUCTURE_EVENT_OBSERVED_AT")
        event_names = [f"{event.event}_{event.direction}" for event in directional]
        v2 = assess_structure_regime_v2(causal_labels, event_names)
        v3 = assess_structure_regime_v3_research(labeled, directional, observed_at=observed)
        v2_counts[v2["regime"]] += 1
        v3_counts[v3["regime"]] += 1
        transitions[(v2["regime"], v3["regime"])] += 1

        high_labels = v2["evidence"]["recent_high_labels"]
        low_labels = v2["evidence"]["recent_low_labels"]
        contracting = bool(high_labels and low_labels
                           and high_labels[-1] == "LH" and low_labels[-1] == "HL")
        if contracting:
            contraction["contracting_pair_total"] += 1
            if v2["evidence"]["recent_directional_events"]:
                contraction["v2_vetoed_by_directional_event"] += 1
            if v3["regime"] == "RANGE":
                contraction["v3_range"] += 1
            if v3["reason_codes"][0] == "DIRECTIONAL_BREAK_DURING_CURRENT_CONTRACTION_EPISODE":
                contraction["v3_unknown_active_event"] += 1
            if directional:
                age = (observed - directional[-1].reference_candle_time).total_seconds() / 60
                age_bins[
                    "0-60m" if age <= 60 else
                    "1-4h" if age <= 240 else
                    "4-8h" if age <= 480 else
                    "8-16h" if age <= 960 else
                    "16-24h" if age <= 1440 else ">24h"
                ] += 1
        evaluated += 1

    report = {
        "schema": "hes_range_mother_structure_v3_development_audit_v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "development_cutoff_exclusive_utc": CUTOFF.isoformat(),
        "source": "gateio_public_spot",
        "symbol": "BTC_USDT",
        "timeframes": {"15m": meta15, "1h": meta1, "4h": meta4},
        "evaluated_snapshot_count": evaluated,
        "eligibility": "15m index >=219 and >=220 closed 1h and 4h candles available; no candle with close_time at or after cutoff is used",
        "mother_policy_v2": {
            "version": "hes-market-structure-regime-policy-v2.0.0",
            "regime_counts": dict(v2_counts),
        },
        "exploratory_policy_v3": {
            "version": "hes-market-structure-regime-policy-v3-research.0.1.0",
            "regime_counts": dict(v3_counts),
        },
        "v2_to_v3_transition_counts": {
            f"{old}->{new}": count for (old, new), count in transitions.items()
        },
        "contracting_pair_diagnostics": dict(contraction),
        "latest_directional_event_age_bins_on_contraction_snapshots": dict(age_bins),
        "claim_boundary": {
            "independent_historical_development_only": True,
            "chronological_forward_validation": False,
            "policy_v3_accepted": False,
            "profitability_tested": False,
            "thresholds_tuned": False,
            "strategy_candidates_created": False,
            "mother_authority_granted": False,
            "paper_live_execution_enabled": False,
            "orders_placed": False,
        },
        "interpretation": (
            "Independent historical development replay only. The hypothesis was discovered on a later dataset, "
            "so this earlier archive is not chronological out-of-sample validation. Results describe structural "
            "coverage and causal event timing only; they do not establish strategy edge or profitability."
        ),
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n")
    print(json.dumps({
        "output": str(OUTPUT),
        "evaluated_snapshot_count": evaluated,
        "v2_regime_counts": dict(v2_counts),
        "v3_research_regime_counts": dict(v3_counts),
        "v2_to_v3_transition_counts": {f"{a}->{b}": n for (a, b), n in transitions.items()},
        "contracting_pair_diagnostics": dict(contraction),
        "age_bins": dict(age_bins),
    }, indent=2))


if __name__ == "__main__":
    main()
