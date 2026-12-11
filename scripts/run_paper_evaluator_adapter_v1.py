#!/usr/bin/env python3
"""One-shot, explicitly activated Paper lifecycle runner; no service/timer changes."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parents[1]
if str(CODE_ROOT) not in sys.path:
    sys.path.insert(0, str(CODE_ROOT))

from scripts.runtime_paths_v1 import CODE_ROOT, DATA_ROOT
from forward.global_market_data_reader_v1 import load_market_input
from forward.paper_evaluator_adapter_v1 import PaperEvaluatorAdapterV1
from forward.paper_lifecycle_bridge_v1 import PaperLifecycleBridgeV1
from forward.paper_next_bar_fill_v1 import PaperNextBarFillEngineV1
from forward.paper_position_ledger_v1 import PaperPositionLedgerV1
from forward.sealed_jsonl_segments_v1 import has_sealed_segments, read_jsonl_records


BASE = DATA_ROOT / "data" / "forward"
CANDIDATES = BASE / "strategy_policy_v2_eval_candidates.jsonl"
LEDGER_PATH = BASE / "paper_positions.jsonl"
CONFIG_PATH = CODE_ROOT / "forward" / "paper_risk_context_v1.json"


def run_once(*, activation_watermark: int) -> dict:
    now = datetime.now(timezone.utc)
    if type(activation_watermark) is not int or activation_watermark <= 0:
        raise ValueError("EXPLICIT_PAPER_ACTIVATION_WATERMARK_REQUIRED")
    if activation_watermark > int(now.timestamp()) + 60:
        raise ValueError("PAPER_ACTIVATION_WATERMARK_IN_FUTURE")

    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    if config.get("status") != "SIMULATION_ONLY_NOT_LIVE_APPROVAL":
        raise ValueError("PAPER_CONFIG_SAFETY_STATUS_INVALID")
    if not CANDIDATES.is_file() and not has_sealed_segments(CANDIDATES):
        candidate_rows = []
    else:
        candidate_rows = read_jsonl_records(CANDIDATES)

    market = load_market_input(root=DATA_ROOT)
    if market.get("source") != "gateio_public_spot" or market.get("symbol") != "BTC_USDT":
        raise ValueError("PAPER_MARKET_SOURCE_SCOPE_INVALID")
    bars = market["timeframes"]["15m"]
    ledger = PaperPositionLedgerV1(LEDGER_PATH)
    engine = PaperNextBarFillEngineV1(ledger, config)
    bridge = PaperLifecycleBridgeV1(
        ledger, engine,
        initial_equity=config["initial_simulated_equity_usdt"],
        activation_watermark=activation_watermark,
        max_hold_seconds=config["paper_fill_model"].get("max_hold_seconds", 86400),
    )
    adapter = PaperEvaluatorAdapterV1(
        ledger, bridge,
        initial_equity=config["initial_simulated_equity_usdt"],
        activation_watermark=activation_watermark,
    )
    results = adapter.process(candidate_rows, bars, observed_at=now)
    counts: dict[str, int] = {}
    for result in results:
        counts[result.status] = counts.get(result.status, 0) + 1
    latest = bars[-1]
    return {
        "schema": "hes_paper_evaluator_adapter_run_v1",
        "mode": "PAPER_ONLY_EXPLICIT_ONE_SHOT",
        "activation_watermark_epoch": activation_watermark,
        "source": market["source"],
        "symbol": market["symbol"],
        "timeframe": "15m",
        "market_data_last_closed_time": latest["close_time"],
        "candidate_rows_read": len(candidate_rows),
        "candidate_results": len(results),
        "status_counts": counts,
        "results": [{
            "candidate_event_id": result.candidate_event_id,
            "status": result.status,
            "reason_codes": list(result.reason_codes),
            "lifecycle_status": result.lifecycle.status if result.lifecycle else None,
            "position_id": result.lifecycle.position_id if result.lifecycle else None,
            "fill_price": str(result.lifecycle.fill_price) if result.lifecycle and result.lifecycle.fill_price is not None else None,
            "exit_price": str(result.lifecycle.exit_price) if result.lifecycle and result.lifecycle.exit_price is not None else None,
        } for result in results],
        "execution_enabled": False,
        "orders_placed": False,
        "active_evaluator_modified": False,
        "service_or_timer_modified": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--activation-watermark-epoch", type=int, required=True,
        help="Explicit UTC epoch watermark; candidates before it are never replayed.",
    )
    args = parser.parse_args()
    try:
        print(json.dumps(run_once(activation_watermark=args.activation_watermark_epoch), sort_keys=True))
        return 0
    except Exception as exc:
        print(json.dumps({
            "status": "BLOCKED",
            "reason": type(exc).__name__ + ":" + str(exc)[:180],
            "execution_enabled": False,
            "orders_placed": False,
        }, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
