"""Read-only exploratory audit of Mother structure coverage on Range-eligible snapshots."""
from __future__ import annotations

import bisect
import hashlib
import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from forward.sealed_jsonl_segments_v1 import read_jsonl_records
from forward.candle_normalizer_v1 import Candle15m
from forward.market_structure_regime_policy_v2 import assess_structure_regime_v2
from forward.market_structure_regime_policy_v3_research import assess_structure_regime_v3_research
from forward.structure_policy_v1 import (
    build_structure_events_v1, confirm_swings_v1, label_confirmed_swings_v1,
)

DATA = Path("/opt/hes-trade-agent/data/forward")
FILES = {
    "15m": DATA / "global_market_candles_v1.jsonl",
    "1h": DATA / "global_market_candles_1h_v1.jsonl",
    "4h": DATA / "global_market_candles_4h_v1.jsonl",
}
SECONDS = {"15m": 900, "1h": 3600, "4h": 14400}
OUTPUT = ROOT / "research/range_mother_structure_alignment_v1/range_mother_structure_alignment_2026-12-06.json"


def load(tf: str, path: Path):
    raw = path.read_bytes()
    rows = read_jsonl_records(path)
    bars = []
    for row in rows:
        if (
            row.get("schema") != "hes_global_candle_v1"
            or row.get("source") != "gateio_public_spot"
            or row.get("symbol") != "BTC_USDT"
            or row.get("timeframe") != tf
        ):
            raise ValueError("NONCANONICAL_SOURCE_SCOPE:" + tf)
        if row.get("closed") is not True:
            continue
        open_time, close_time = int(row["open_time"]), int(row["close_time"])
        if close_time != open_time + SECONDS[tf]:
            raise ValueError("CANDLE_CLOSE_TIME_MISMATCH:" + tf)
        bars.append(row)
    bars.sort(key=lambda row: int(row["open_time"]))
    if len({int(row["open_time"]) for row in bars}) != len(bars):
        raise ValueError("DUPLICATE_CANDLE:" + tf)
    if any(
        int(bars[i + 1]["open_time"]) - int(bars[i]["open_time"]) != SECONDS[tf]
        for i in range(len(bars) - 1)
    ):
        raise ValueError("CANDLE_GAP:" + tf)
    return rows, bars, hashlib.sha256(raw).hexdigest()


def build_causal_structure_evidence(all_swings, all_labeled, swing_available_at, observed):
    """Rebuild structure events from only swings confirmed by this snapshot.

    Event observed_at is deliberately the current snapshot time, never the
    final timestamp of the entire historical dataset. This preserves causal
    availability and satisfies the v3 fail-closed timestamp contract.
    """
    swing_count = bisect.bisect_right(swing_available_at, observed)
    causal_swings = all_swings[:swing_count]
    labeled = all_labeled[:swing_count]
    events = build_structure_events_v1(causal_swings, observed_at=observed)
    directional = tuple(
        event for event in events
        if event.event in ("BOS", "CHOCH")
        and event.direction in ("BULLISH", "BEARISH")
    )
    if any(event.observed_at != observed for event in directional):
        raise ValueError("NONCAUSAL_STRUCTURE_EVENT_OBSERVED_AT")
    return labeled, directional


def main() -> None:
    loaded = {tf: load(tf, path) for tf, path in FILES.items()}
    rows15, raw15, _ = loaded["15m"]
    rows1, raw1, _ = loaded["1h"]
    rows4, raw4, _ = loaded["4h"]
    candles = []
    for index, row in enumerate(raw15):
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
    swing_available_at = [
        swing.candle_time + timedelta(minutes=30) for swing in all_swings
    ]
    h1_close_times = [int(row["close_time"]) for row in raw1]
    h4_close_times = [int(row["close_time"]) for row in raw4]

    v2_counts, v3_counts = Counter(), Counter()
    contraction = Counter()
    v2_v3 = Counter()
    age_bins = Counter()
    weekly = defaultdict(lambda: {"v2": Counter(), "v3": Counter()})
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

        labeled, directional = build_causal_structure_evidence(
            all_swings, all_labeled, swing_available_at, observed,
        )
        causal_labels = [label for _, label in labeled if label != "UNCLASSIFIED"]
        event_names = [f"{event.event}_{event.direction}" for event in directional]
        v2 = assess_structure_regime_v2(causal_labels, event_names)
        v3 = assess_structure_regime_v3_research(
            labeled, directional, observed_at=observed,
        )
        v2_counts[v2["regime"]] += 1
        v3_counts[v3["regime"]] += 1
        v2_v3[(v2["regime"], v3["regime"])] += 1
        week = observed.strftime("%Y-%W")
        weekly[week]["v2"][v2["regime"]] += 1
        weekly[week]["v3"][v3["regime"]] += 1

        high_labels = v2["evidence"]["recent_high_labels"]
        low_labels = v2["evidence"]["recent_low_labels"]
        contracting = bool(high_labels and low_labels
                           and high_labels[-1] == "LH" and low_labels[-1] == "HL")
        contraction["contracting_pair_total" if contracting else "other_structure"] += 1
        if contracting:
            contraction["v2_vetoed_by_directional_event"] += bool(v2["evidence"]["recent_directional_events"])
            contraction["v3_range"] += v3["regime"] == "RANGE"
            contraction["v3_unknown_active_event"] += (
                v3["regime"] == "UNKNOWN"
                and v3["reason_codes"][0] == "DIRECTIONAL_BREAK_DURING_CURRENT_CONTRACTION_EPISODE"
            )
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
        "schema": "hes_range_mother_structure_alignment_audit_v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source": "gateio_public_spot",
        "symbol": "BTC_USDT",
        "timeframes": {
            tf: {
                "path": str(FILES[tf]),
                "sha256_raw": loaded[tf][2],
                "closed_rows": len(loaded[tf][1]),
                "first_open_utc": datetime.fromtimestamp(int(loaded[tf][1][0]["open_time"]), timezone.utc).isoformat(),
                "last_close_utc": datetime.fromtimestamp(int(loaded[tf][1][-1]["close_time"]), timezone.utc).isoformat(),
            }
            for tf in FILES
        },
        "evaluated_snapshot_count": evaluated,
        "range_engine_eligibility": "15m index >=219 and >=220 closed 1h and 4h candles available",
        "mother_policy_v2": {
            "version": "hes-market-structure-regime-policy-v2.0.0",
            "regime_counts": dict(v2_counts),
        },
        "exploratory_policy_v3": {
            "version": "hes-market-structure-regime-policy-v3-research.0.1.0",
            "definition": "A directional BOS/CHOCH veto is active only if its reference swing is at or after the earlier timestamp of the latest LH high and HL low; older breaks belong to a prior structure episode.",
            "regime_counts": dict(v3_counts),
        },
        "v2_to_v3_transition_counts": {
            f"{old}->{new}": count for (old, new), count in v2_v3.items()
        },
        "contracting_pair_diagnostics": dict(contraction),
        "latest_directional_event_age_bins_on_contraction_snapshots": dict(age_bins),
        "weekly_regime_counts": {
            week: {
                "v2": dict(values["v2"]),
                "v3_research": dict(values["v3"]),
            }
            for week, values in weekly.items()
        },
        "claim_boundary": {
            "post_hoc_exploratory": True,
            "policy_v3_accepted": False,
            "thresholds_tuned": False,
            "strategy_candidates_created": False,
            "profitability_tested": False,
            "validation_passed": False,
            "mother_authority_granted": False,
            "paper_live_execution_enabled": False,
            "orders_placed": False,
        },
        "interpretation": (
            "This audit compares structural regime coverage only. It is not a strategy performance test. "
            "The timestamp-aware v3 variant is a post-hoc hypothesis and must be preregistered and evaluated "
            "on a separate chronological development dataset before any validation or Mother integration."
        ),
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n")
    print(json.dumps({
        "output": str(OUTPUT),
        "evaluated_snapshot_count": evaluated,
        "v2_regime_counts": dict(v2_counts),
        "v3_research_regime_counts": dict(v3_counts),
        "contracting_pair_diagnostics": dict(contraction),
        "age_bins": dict(age_bins),
    }, indent=2))


if __name__ == "__main__":
    main()
