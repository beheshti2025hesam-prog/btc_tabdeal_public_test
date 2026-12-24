#!/usr/bin/env python3
"""Run the read-only Gate.io Mother snapshot witness and emit a JSON report."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from forward.gateio_mother_snapshot_witness_v1 import build_witness_report  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Pinned Mother snapshot witness input JSON")
    parser.add_argument("--output", required=True, help="Output witness report JSON")
    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)
    raw = input_path.read_bytes()
    document = json.loads(raw)
    report = build_witness_report(document, input_sha256=sha256(raw).hexdigest())
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2))
    return 0 if report.get("status") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
