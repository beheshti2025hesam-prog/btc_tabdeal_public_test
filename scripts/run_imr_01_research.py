"""Run the frozen IMR-01 development experiment and persist its journal/report."""
from __future__ import annotations
import hashlib, json
from pathlib import Path
from forward.imr_01_engine import run_imr01
from forward.imr_01_journal import append_imr01_events

ROOT = Path(__file__).resolve().parents[1]
DATA = Path("/opt/hes-trade-agent/evidence/research/imr_01/gateio_btcusdt_1h_dev_20260501_20260827.jsonl")
OUT = ROOT / "research/imr_01"
JOURNAL = OUT / "imr_01_decision_journal.jsonl"
REPORT = OUT / "imr_01_development_report.json"

def main():
    raw = DATA.read_bytes()
    rows = [json.loads(line) for line in raw.decode().splitlines() if line.strip()]
    decisions, report = run_imr01(rows)
    journal_result = append_imr01_events(JOURNAL, decisions)
    manifest_path = Path("/opt/hes-trade-agent/evidence/research/imr_01/manifest.json")
    engine_path = ROOT / "forward/imr_01_engine.py"
    journal_writer_path = ROOT / "forward/imr_01_journal.py"
    report.update({"input_file": str(DATA), "input_file_sha256": hashlib.sha256(raw).hexdigest(),
                   "input_manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
                   "engine_sha256": hashlib.sha256(engine_path.read_bytes()).hexdigest(),
                   "journal_writer_sha256": hashlib.sha256(journal_writer_path.read_bytes()).hexdigest(),
                   "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                   "journal_path": str(JOURNAL.relative_to(ROOT)),
                   "journal_write": journal_result,
                   "journal_sha256": hashlib.sha256(JOURNAL.read_bytes()).hexdigest()})
    REPORT.write_text(json.dumps(report, indent=2, sort_keys=True)+"\n", encoding="utf-8")
    print(json.dumps({"development_gate": report["development_gate"],
                      "input_candles": report["input_candles"],
                      "candidate_events": report["candidate_events"],
                      "no_trade_events": report["no_trade_events"],
                      "resolved_events_15bp": report["resolved_events_15bp"],
                      "cost_sensitivity": report["cost_sensitivity"],
                      "journal_write": journal_result,
                      "journal_sha256": report["journal_sha256"]}, sort_keys=True))

if __name__ == "__main__":
    main()
