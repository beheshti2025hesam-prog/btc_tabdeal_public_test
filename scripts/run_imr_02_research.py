"""Run frozen IMR-02 development replay and persist report + journal."""
from pathlib import Path
import hashlib,json
from forward.imr_02_engine import run_imr02
from forward.imr_02_journal import append_imr02_events
ROOT=Path(__file__).resolve().parents[1]
DATA=Path('/opt/hes-trade-agent/evidence/research/imr_02/gateio_btcusdt_1h_dev_20260101_20260501.jsonl')
OUT=ROOT/'research/imr_02'; JOURNAL=OUT/'imr_02_decision_journal.jsonl'; REPORT=OUT/'imr_02_development_report.json'
def main():
 raw=DATA.read_bytes(); rows=[json.loads(x) for x in raw.decode().splitlines() if x.strip()]
 events,report=run_imr02(rows); jr=append_imr02_events(JOURNAL,events)
 report.update({'input_file':str(DATA),'input_file_sha256':hashlib.sha256(raw).hexdigest(),'input_manifest_sha256':hashlib.sha256(Path('/opt/hes-trade-agent/evidence/research/imr_02/manifest.json').read_bytes()).hexdigest(),'engine_sha256':hashlib.sha256((ROOT/'forward/imr_02_engine.py').read_bytes()).hexdigest(),'journal_writer_sha256':hashlib.sha256((ROOT/'forward/imr_02_journal.py').read_bytes()).hexdigest(),'runner_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'journal_path':str(JOURNAL.relative_to(ROOT)),'journal_write':jr,'journal_sha256':hashlib.sha256(JOURNAL.read_bytes()).hexdigest()})
 REPORT.write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
 print(json.dumps({k:report[k] for k in ['development_gate','input_candles','candidate_events','no_trade_events','resolved_events_15bp','cost_sensitivity','journal_write','journal_sha256']},sort_keys=True))
if __name__=='__main__': main()
