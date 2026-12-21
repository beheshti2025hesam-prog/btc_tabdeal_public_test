#!/usr/bin/env python3
from __future__ import annotations
import argparse, hashlib, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "research" / "sde04"))
import funding_crowding_v1 as sde04

def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()

def verify_chain(path: Path) -> dict:
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    base = []
    for row in rows:
        item = dict(row)
        item.pop("event_hash", None)
        item.pop("previous_event_hash", None)
        base.append(item)
    rebuilt = sde04.hash_chain(base)
    valid = len(rows) == len(rebuilt) and all(
        a.get("event_hash") == b.get("event_hash")
        and a.get("previous_event_hash") == b.get("previous_event_hash")
        for a, b in zip(rows, rebuilt)
    )
    return {"rows": len(rows), "sha256": sha(path), "hash_chain_valid": valid}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=ROOT / "reports/research/sde04_funding_crowding_v1_20261221")
    args = parser.parse_args()
    report_path = args.output_dir / "report.json"
    report = json.loads(report_path.read_text())
    checks = {}
    event = args.output_dir / report["event_journal"]["file"]
    checks[event.name] = verify_chain(event)
    if checks[event.name]["sha256"] != report["event_journal"]["sha256"]:
        raise SystemExit("decision journal SHA-256 mismatch")
    if checks[event.name]["rows"] != report["event_journal"]["rows"]:
        raise SystemExit("decision journal row-count mismatch")
    for filename, meta in report["outcome_journals"].items():
        path = args.output_dir / filename
        checks[filename] = verify_chain(path)
        if checks[filename]["sha256"] != meta["sha256"] or checks[filename]["rows"] != meta["rows"]:
            raise SystemExit(f"outcome journal manifest mismatch: {filename}")
    if not all(item["hash_chain_valid"] for item in checks.values()):
        raise SystemExit("one or more journal hash chains are invalid")
    result = {
        "report_sha256": sha(report_path),
        "preregistration_sha256": report["preregistration_sha256"],
        "acceptance_status": report["acceptance_status"],
        "net_performance_eligible": report["net_performance_eligible"],
        "journals": checks,
    }
    print(json.dumps(result, indent=2, sort_keys=True))
if __name__ == "__main__":
    main()
