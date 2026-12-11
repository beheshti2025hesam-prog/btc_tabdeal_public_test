#!/usr/bin/env python3
"""Build a read-only V2 Blackbox Memory projection; never append or train."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parents[1]
if str(CODE_ROOT) not in sys.path:
    sys.path.insert(0, str(CODE_ROOT))

from forward.blackbox_experience_memory_v2 import build_memory_v2_projection, write_projection

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--data-root", type=Path,
                    default=Path(os.environ.get("HES_DATA_ROOT", "/opt/hes-trade-agent")))
parser.add_argument("--output", type=Path, default=None,
                    help="optional path for a derived JSON projection report; never a canonical ledger")
parser.add_argument("--include-events", action="store_true",
                    help="include all reference-only events in stdout instead of summary-only output")
args = parser.parse_args()

projection = build_memory_v2_projection(args.data_root)
if args.output is not None:
    result = write_projection(args.output, projection)
    print(json.dumps({"summary": {k: v for k, v in projection.items() if k != "events"},
                      "derived_output": result}, indent=2, sort_keys=True))
elif args.include_events:
    print(json.dumps(projection, indent=2, sort_keys=True))
else:
    print(json.dumps({k: v for k, v in projection.items() if k != "events"},
                     indent=2, sort_keys=True))
