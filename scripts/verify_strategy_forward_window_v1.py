#!/usr/bin/env python3
"""Verify the sealed HES forward-window baseline and append-only feed contract."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "evidence/research/strategy_family_forward_20261112/manifest.json"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> None:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    checks = []
    for tf, baseline in manifest["feed_baselines"].items():
        path = ROOT / baseline["path"]
        lines = path.read_bytes().splitlines(keepends=True)
        if len(lines) < baseline["baseline_rows"]:
            raise SystemExit(f"BASELINE_TRUNCATED:{tf}")
        prefix = b"".join(lines[:baseline["baseline_rows"]])
        if sha(prefix) != baseline["baseline_prefix_sha256"]:
            raise SystemExit(f"BASELINE_PREFIX_MUTATED:{tf}")
        appended = [json.loads(x) for x in lines[baseline["baseline_rows"]:] if x.strip()]
        threshold = baseline["next_eligible_open_time"]
        transition = [row for row in appended if int(row["open_time"]) < threshold]
        eligible = [row for row in appended if int(row["open_time"]) >= threshold]
        checks.append({
            "timeframe": tf,
            "baseline_rows": baseline["baseline_rows"],
            "appended_rows": len(appended),
            "transition_rows_excluded": len(transition),
            "eligible_forward_rows": len(eligible),
            "prefix_hash_ok": True,
            "post_window_boundary_ok": all(int(row["open_time"]) >= threshold for row in eligible),
            "first_appended_open": int(appended[0]["open_time"]) if appended else None,
            "last_appended_open": int(appended[-1]["open_time"]) if appended else None,
        })
    for key, source in manifest["policy_sources"].items():
        path = ROOT / source["path"]
        if not path.is_file() or sha(path.read_bytes()) != source["sha256"]:
            raise SystemExit(f"PINNED_POLICY_SOURCE_MUTATED:{key}")
    for key, tool in manifest.get("tooling", {}).items():
        path = ROOT / tool["path"]
        if not path.is_file() or sha(path.read_bytes()) != tool["sha256"]:
            raise SystemExit(f"PINNED_WINDOW_TOOL_MUTATED:{key}")
    if manifest["safety"] != {
        "candidate_generation_authorized": False,
        "strategy_promoted": False,
        "execution_enabled": False,
        "orders_placed": False,
    }:
        raise SystemExit("SAFETY_INVARIANT_BROKEN")
    print(json.dumps({
        "status": "FORWARD_WINDOW_BASELINE_INTEGRITY_OK",
        "manifest": str(MANIFEST),
        "feed_checks": checks,
        "policy_source_hashes_verified": len(manifest["policy_sources"]),
        "execution_enabled": False,
        "orders_placed": False,
    }, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
