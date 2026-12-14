"""Capture one public Tabdeal depth-cost snapshot as immutable JSON evidence."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.paper.tabdeal_fapi_book_cost_v1 import (
    DEFAULT_QUOTE_NOTIONALS_USDT,
    BookCostError,
    build_book_cost_evidence_record,
    fetch_depth_snapshot,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, help="New evidence JSON path; existing files are never overwritten.")
    parser.add_argument(
        "--quote-notional",
        action="append",
        dest="quote_notionals",
        help="Hypothetical USDT notional; repeat to add scenarios. Defaults to 100, 500, 1000.",
    )
    parser.add_argument("--timeout", type=float, default=5.0)
    args = parser.parse_args()
    output = Path(args.output)
    if output.exists():
        parser.error("output already exists; choose a new path to preserve append-only evidence")
    notionals = args.quote_notionals or list(DEFAULT_QUOTE_NOTIONALS_USDT)
    try:
        raw, received_at, status = fetch_depth_snapshot(timeout=args.timeout)
        record = build_book_cost_evidence_record(
            raw,
            received_at=received_at,
            quote_notionals_usdt=notionals,
            http_status=status,
        )
    except BookCostError as exc:
        parser.error(str(exc))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(record, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": str(output),
        "captured_at_utc": record["captured_at_utc"],
        "raw_response_sha256": record["raw_response_sha256"],
        "response_bytes": record["response_bytes"],
        "cost_model_verified": record["cost_model_verified"],
        "execution_enabled": record["execution_enabled"],
        "orders_placed": record["orders_placed"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
