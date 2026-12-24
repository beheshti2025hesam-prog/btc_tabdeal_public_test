from types import SimpleNamespace
import json
import pytest
from scripts import run_indicator_strategy_forward_paper_v1 as paper
from scripts.run_indicator_strategy_learning_v1 import build_report

def bar(open_time, seconds, o=100, h=101, l=99, c=100):
    return {"open_time":open_time,"close_time":open_time+seconds,"open":o,"high":h,"low":l,"close":c,
        "volume":1.0,"quote_volume":100.0,"closed":True,"source":"gateio_public_spot","symbol":"BTC_USDT",
        "timeframe":{60:"1m",900:"15m",3600:"1h",14400:"4h"}[seconds]}

def test_decision_ids_are_unique_per_variant_even_without_signal():
    signal=bar(0,900); entry=bar(900,60)
    ids=[]
    for variant in paper.VARIANTS:
        row=paper._decision_record(None,signal_bar=signal,entry_bar=entry,hashes={},status="NO_QUALIFIED_SETUP",
            reasons=["NO_QUALIFIED_SETUP"],variant_id=variant,regime="RANGE")
        ids.append(row["event_id"])
        assert row["strategy_variant_id"]==variant
        assert row["market_regime"]=="RANGE"
        assert row["decision"]=="NO_TRADE"
        assert row["entry_timeframe"]=="1m"
    assert len(set(ids))==len(paper.VARIANTS)

def test_long_and_short_same_candle_stop_target_are_stop_first():
    long={"direction":"LONG","entry":100,"stop_loss":95,"take_profit":115}
    short={"direction":"SHORT","entry":100,"stop_loss":105,"take_profit":85}
    b={"open":100,"high":116,"low":80,"close":101}
    assert paper._exit_for_bar(long,b)==(95,"STOP_AND_TARGET_SAME_CANDLE_STOP_FIRST")
    assert paper._exit_for_bar(short,b)==(105,"STOP_AND_TARGET_SAME_CANDLE_STOP_FIRST")

def test_gap_through_stop_uses_adverse_open():
    assert paper._exit_for_bar({"direction":"LONG","entry":100,"stop_loss":95,"take_profit":115},
        {"open":93,"high":100,"low":92,"close":94})==(93.0,"STOP_GAP")

def test_snapshot_asof_never_uses_higher_timeframe_future_candle(monkeypatch):
    rows=[bar(i*3600,3600) for i in range(240)]
    signal_close=238*3600
    captured={}
    def fake_build(bars,**kwargs):
        captured["last"]=bars[-1].timestamp
        return SimpleNamespace(as_of=bars[-1].timestamp)
    monkeypatch.setattr(paper,"build_snapshot",fake_build)
    snap,_=paper.snapshot_asof(rows,"1h",signal_close)
    assert snap.as_of<=signal_close
    assert captured["last"]<=signal_close

def test_forward_processor_uses_first_one_minute_bar_after_15m_close(monkeypatch):
    class Journal:
        def __init__(self): self.rows=[]
        def append_decision(self,row): self.rows.append(row)
    class OutcomeJournal:
        def append_event(self,row): raise AssertionError("no outcomes expected")
    rows15=[bar(i*900,900) for i in range(220)]
    signal_close=rows15[-1]["close_time"]
    rows1=[bar(signal_close-(239-i)*60,60) for i in range(240)]
    frames={"15m":rows15,"1m":rows1,"1h":[bar(i*3600,3600) for i in range(240)],
        "4h":[bar(i*14400,14400) for i in range(240)]}
    dummy=SimpleNamespace(regime=SimpleNamespace(label="RANGE"))
    monkeypatch.setattr(paper,"snapshot_asof",lambda rows,tf,ts:(dummy,"a"*64))
    monkeypatch.setattr(paper,"evaluate_indicator_family",lambda *args,**kwargs:[])
    state={"last_processed_1m_open_time":rows1[-2]["open_time"],
        "last_processed_signal_close_time":signal_close-900,"active":{},"processed_1m_bars":0}
    journal=Journal()
    n=paper.process_new_closed_minutes(frames,state,journal,OutcomeJournal())
    assert n==1
    assert len(journal.rows)==len(paper.VARIANTS)
    assert len({r["event_id"] for r in journal.rows})==len(paper.VARIANTS)
    assert {r["strategy_variant_id"] for r in journal.rows}==set(paper.VARIANTS)
    assert all(r["market_regime"]=="RANGE" and r["decision"]=="NO_TRADE" for r in journal.rows)
    assert all(r["entry_timeframe"]=="1m" and r["entry_candle_open_time"]==signal_close for r in journal.rows)
    assert state["last_processed_1m_open_time"]==rows1[-1]["open_time"]
    assert state["last_processed_signal_close_time"]==signal_close
    assert state["processed_1m_bars"]==1

def test_missing_15m_signal_at_1m_boundary_fails_before_writes(monkeypatch):
    class Journal:
        def append_decision(self,row): raise AssertionError("must fail before writes")
    class OutcomeJournal:
        def append_event(self,row): raise AssertionError("must fail before writes")
    rows1=[bar(198000-(239-i)*60,60) for i in range(240)]
    frames={"1m":rows1,"15m":[bar(0,900) for _ in range(220)],
        "1h":[bar(i*3600,3600) for i in range(240)],"4h":[bar(i*14400,14400) for i in range(240)]}
    state={"last_processed_1m_open_time":rows1[-2]["open_time"],
        "last_processed_signal_close_time":rows1[-1]["open_time"]-900,"active":{},"processed_1m_bars":0}
    with pytest.raises(ValueError,match="15M_SIGNAL_NOT_AVAILABLE"):
        paper.process_new_closed_minutes(frames,state,Journal(),OutcomeJournal())

def test_learning_bridge_keeps_forward_paper_separate_from_training(tmp_path):
    historical_j=tmp_path/"historical.jsonl";historical_o=tmp_path/"historical_out.jsonl"
    forward_j=tmp_path/"forward.jsonl";forward_o=tmp_path/"forward_out.jsonl";report=tmp_path/"report.json"
    historical_j.write_text("");historical_o.write_text("")
    d={"event_id":"forward-candidate-1","strategy_family_id":"indicator_strategy","strategy_variant_id":"trend_confirmation",
       "market_regime":"BULLISH","research_only":True,"status":"OPENED"}
    o={"event_id":"forward-outcome-1","candidate_event_id":"forward-candidate-1","strategy_variant_id":"trend_confirmation",
       "market_regime":"BULLISH","direction":"LONG","research_only":True,
       "economics_status":"ASSUMPTION_BASED_SPOT_REFERENCE","net_return_pct_assumption_20bps":0.2}
    forward_j.write_text(json.dumps(d)+"\n");forward_o.write_text(json.dumps(o)+"\n")
    result=build_report(historical_j,historical_o,report,forward_j,forward_o)
    assert result["forward_paper"]["decision_records"]==1
    assert result["forward_paper"]["variants"]["trend_confirmation"]["resolved"]==1
    assert result["forward_paper"]["training_eligible_labels"]==0
    assert result["training_gate"]["eligible_forward_paper_labels"]==0


def test_indicator_journals_auto_seal_above_threshold_and_keep_logical_history(tmp_path, monkeypatch):
    decisions = tmp_path / "indicator-decisions.jsonl"
    outcomes = tmp_path / "indicator-outcomes.jsonl"
    monkeypatch.setattr(paper, "DECISIONS", decisions)
    monkeypatch.setattr(paper, "OUTCOMES", outcomes)
    writer = paper.ForwardJournalV1(decisions)
    for n in range(3):
        assert writer.append_event({"event_id": f"decision-{n}", "payload": "x" * 256})

    result = paper.seal_indicator_journals_if_needed(max_hot_bytes=1, rollback_compatibility={"status": "PASS"})
    assert result["decisions"]["status"] == "SEALED_ROUNDTRIP_VERIFIED"
    assert result["decisions"]["sealed"] is True
    assert result["decisions"]["record_count"] == 3
    assert decisions.stat().st_size == 0
    assert paper._journal_record_count(decisions) == 3
    assert result["outcomes"]["status"] == "ABSENT"

    # Existing writer contract remains valid after sealing and appends to the hot tail.
    assert writer.append_event({"event_id": "decision-3", "payload": "after-seal"})
    assert paper._journal_record_count(decisions) == 4


def test_indicator_journal_auto_seal_respects_hot_tail_threshold(tmp_path, monkeypatch):
    decisions = tmp_path / "indicator-decisions.jsonl"
    outcomes = tmp_path / "indicator-outcomes.jsonl"
    monkeypatch.setattr(paper, "DECISIONS", decisions)
    monkeypatch.setattr(paper, "OUTCOMES", outcomes)
    writer = paper.ForwardJournalV1(decisions)
    writer.append_event({"event_id": "decision-1", "payload": "small"})

    result = paper.seal_indicator_journals_if_needed(max_hot_bytes=1024, rollback_compatibility={"status": "PASS"})
    assert result["decisions"]["status"] == "BELOW_THRESHOLD"
    assert result["decisions"]["sealed"] is False
    assert decisions.stat().st_size > 0
    assert paper.inspect_jsonl_segments(decisions, verify=False)["status"] == "NO_SEGMENTS"


def test_indicator_journal_auto_seal_refuses_symlink_paths(tmp_path, monkeypatch):
    target = tmp_path / "target.jsonl"
    target.write_text('{"event_id":"protected"}\n')
    decisions = tmp_path / "indicator-decisions.jsonl"
    decisions.symlink_to(target)
    outcomes = tmp_path / "indicator-outcomes.jsonl"
    monkeypatch.setattr(paper, "DECISIONS", decisions)
    monkeypatch.setattr(paper, "OUTCOMES", outcomes)

    result = paper.seal_indicator_journals_if_needed(max_hot_bytes=1, rollback_compatibility={"status": "PASS"})
    assert result["decisions"]["status"] == "BLOCKED_SYMLINK"
    assert target.read_text() == '{"event_id":"protected"}\n'


def test_learning_bridge_reads_sealed_forward_indicator_journals(tmp_path):
    historical_j = tmp_path / "historical.jsonl"
    historical_o = tmp_path / "historical_out.jsonl"
    forward_j = tmp_path / "forward.jsonl"
    forward_o = tmp_path / "forward_out.jsonl"
    report = tmp_path / "report.json"
    historical_j.write_text("")
    historical_o.write_text("")

    decision = {
        "event_id": "forward-candidate-sealed-1",
        "strategy_family_id": "indicator_strategy",
        "strategy_variant_id": "trend_confirmation",
        "market_regime": "BULLISH",
        "research_only": True,
        "status": "OPENED",
    }
    outcome = {
        "event_id": "forward-outcome-sealed-1",
        "candidate_event_id": "forward-candidate-sealed-1",
        "strategy_variant_id": "trend_confirmation",
        "market_regime": "BULLISH",
        "direction": "LONG",
        "research_only": True,
        "economics_status": "ASSUMPTION_BASED_SPOT_REFERENCE",
        "net_return_pct_assumption_20bps": 0.2,
    }
    decision_writer = paper.ForwardJournalV1(forward_j)
    outcome_writer = paper.ForwardJournalV1(forward_o)
    decision_writer.append_event(decision)
    outcome_writer.append_event(outcome)
    decision_writer.seal()
    outcome_writer.seal()

    result = build_report(historical_j, historical_o, report, forward_j, forward_o)
    assert result["forward_paper"]["decision_records"] == 1
    assert result["forward_paper"]["outcome_records"] == 1
    assert result["forward_paper"]["variants"]["trend_confirmation"]["resolved"] == 1
    assert result["forward_paper"]["training_eligible_labels"] == 0
    assert result["training_gate"]["eligible_forward_paper_labels"] == 0


def test_indicator_journal_auto_seal_blocks_when_rollback_reader_is_missing(tmp_path, monkeypatch):
    active = tmp_path / "releases" / "active"
    (active / "scripts" / "ops").mkdir(parents=True)
    (active / "forward").mkdir()
    (active / "forward" / "sealed_jsonl_segments_v1.py").write_text("# reader module\n")
    (active / "scripts" / "run_indicator_strategy_learning_v1.py").write_text(
        "from forward.sealed_jsonl_segments_v1 import has_sealed_segments, read_jsonl_records\n"
        "rows = read_jsonl_records(path)\n"
    )
    (active / "scripts" / "ops" / "hes_runtime_healthcheck_v1.py").write_text(
        "from forward.sealed_jsonl_segments_v1 import read_jsonl_records\n"
    )

    legacy = tmp_path / "releases" / "legacy"
    (legacy / "scripts" / "ops").mkdir(parents=True)
    (legacy / "forward").mkdir()
    (legacy / "scripts" / "run_indicator_strategy_learning_v1.py").write_text("def read(path): return path.read_text()\n")
    (legacy / "scripts" / "ops" / "hes_runtime_healthcheck_v1.py").write_text("def check(path): return path.read_text()\n")
    pointer = tmp_path / "current-before-legacy"
    pointer.symlink_to(legacy, target_is_directory=True)
    monkeypatch.setattr(paper, "INSTALL_ROOT", tmp_path)
    monkeypatch.setattr(paper, "CODE_ROOT", active)

    decisions = tmp_path / "indicator-decisions.jsonl"
    outcomes = tmp_path / "indicator-outcomes.jsonl"
    monkeypatch.setattr(paper, "DECISIONS", decisions)
    monkeypatch.setattr(paper, "OUTCOMES", outcomes)
    writer = paper.ForwardJournalV1(decisions)
    writer.append_event({"event_id": "decision-legacy", "payload": "x" * 256})
    before = decisions.read_bytes()

    result = paper.seal_indicator_journals_if_needed(max_hot_bytes=1)
    assert result["decisions"]["status"] == "BLOCKED_ROLLBACK_INCOMPATIBLE"
    assert result["decisions"]["sealed"] is False
    assert result["decisions"]["rollback_compatibility"]["status"] == "BLOCKED_ROLLBACK_READER_INCOMPATIBLE"
    assert decisions.read_bytes() == before
    assert not decisions.with_name(decisions.name + ".segments").exists()


def test_rollback_reader_compatibility_passes_only_when_active_and_rollback_consumers_support_segments(tmp_path):
    compatible = tmp_path / "releases" / "compatible"
    (compatible / "scripts" / "ops").mkdir(parents=True)
    (compatible / "forward").mkdir()
    (compatible / "forward" / "sealed_jsonl_segments_v1.py").write_text("# reader module\n")
    (compatible / "scripts" / "run_indicator_strategy_learning_v1.py").write_text(
        "from forward.sealed_jsonl_segments_v1 import has_sealed_segments, read_jsonl_records\n"
        "rows = read_jsonl_records(path)\n"
    )
    (compatible / "scripts" / "ops" / "hes_runtime_healthcheck_v1.py").write_text(
        "from forward.sealed_jsonl_segments_v1 import read_jsonl_records\n"
    )
    pointer = tmp_path / "current-before-compatible"
    pointer.symlink_to(compatible, target_is_directory=True)

    result = paper.rollback_reader_compatibility(tmp_path, active_root=compatible)
    assert result["status"] == "PASS"
    assert result["active_reader"]["segment_reader_present"] is True
    assert result["rollback_reader"]["learning_bridge"] == "PASS"
    assert result["rollback_reader"]["runtime_healthcheck"] == "PASS"


def test_indicator_journal_auto_seal_blocks_when_active_release_reader_is_incompatible(tmp_path, monkeypatch):
    active = tmp_path / "releases" / "active"
    (active / "scripts" / "ops").mkdir(parents=True)
    (active / "forward").mkdir()
    (active / "forward" / "sealed_jsonl_segments_v1.py").write_text("# reader module\n")
    (active / "scripts" / "run_indicator_strategy_learning_v1.py").write_text(
        "def read(path): return path.read_text()\n"
    )
    (active / "scripts" / "ops" / "hes_runtime_healthcheck_v1.py").write_text(
        "from forward.sealed_jsonl_segments_v1 import read_jsonl_records\n"
    )

    compatible = tmp_path / "releases" / "compatible"
    (compatible / "scripts" / "ops").mkdir(parents=True)
    (compatible / "forward").mkdir()
    (compatible / "forward" / "sealed_jsonl_segments_v1.py").write_text("# reader module\n")
    (compatible / "scripts" / "run_indicator_strategy_learning_v1.py").write_text(
        "from forward.sealed_jsonl_segments_v1 import has_sealed_segments, read_jsonl_records\n"
        "rows = read_jsonl_records(path)\n"
    )
    (compatible / "scripts" / "ops" / "hes_runtime_healthcheck_v1.py").write_text(
        "from forward.sealed_jsonl_segments_v1 import read_jsonl_records\n"
    )
    (tmp_path / "current-before-compatible").symlink_to(compatible, target_is_directory=True)
    monkeypatch.setattr(paper, "INSTALL_ROOT", tmp_path)
    monkeypatch.setattr(paper, "CODE_ROOT", active)

    decisions = tmp_path / "indicator-decisions.jsonl"
    outcomes = tmp_path / "indicator-outcomes.jsonl"
    monkeypatch.setattr(paper, "DECISIONS", decisions)
    monkeypatch.setattr(paper, "OUTCOMES", outcomes)
    writer = paper.ForwardJournalV1(decisions)
    writer.append_event({"event_id": "decision-active", "payload": "x" * 256})
    before = decisions.read_bytes()

    result = paper.seal_indicator_journals_if_needed(max_hot_bytes=1)
    assert result["decisions"]["status"] == "BLOCKED_ROLLBACK_INCOMPATIBLE"
    assert result["decisions"]["rollback_compatibility"]["status"] == "BLOCKED_ACTIVE_RELEASE_READER_INCOMPATIBLE"
    assert decisions.read_bytes() == before
    assert not decisions.with_name(decisions.name + ".segments").exists()
