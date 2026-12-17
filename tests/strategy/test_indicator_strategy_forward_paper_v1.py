from types import SimpleNamespace
import json
import pytest
from datetime import datetime, timedelta, timezone
from pathlib import Path
import shutil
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


def test_indicator_run_manifest_is_pinned_to_immutable_release(tmp_path, monkeypatch):
    release_root=tmp_path/("e"*40)
    for relative in paper.INDICATOR_SOURCE_PATHS.values():
        source=Path(paper.__file__).resolve().parents[1]/relative
        target=release_root/relative
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(source,target)
    monkeypatch.setattr(paper,"CODE_ROOT",release_root)
    monkeypatch.setattr(paper,"RUN_MANIFEST",tmp_path/"runs.jsonl")
    monkeypatch.setattr(paper,"RUN_PROVENANCE",None)
    manifest=paper.initialize_run_provenance()
    assert manifest["schema"]=="hes_strategy_run_manifest_v2"
    assert manifest["run_id"].startswith("HESIND-")
    assert manifest["run_scope"]=="INDICATOR_STRATEGY_FORWARD_PAPER"
    assert manifest["code_release_id"]==release_root.name
    assert len(paper.RUN_MANIFEST.read_text().splitlines())==1


def test_indicator_forward_candidate_gets_variant_scoped_oos_and_zero_r_baseline(tmp_path, monkeypatch):
    import forward.strategy_family_oos_preregistration_v1 as contract

    real_datetime=contract.datetime
    class PastDateTime(real_datetime):
        @classmethod
        def now(cls,tz=None):
            return real_datetime.now(tz)-timedelta(days=5)
    monkeypatch.setattr(contract,"datetime",PastDateTime)
    now=real_datetime.now(timezone.utc)-timedelta(days=5)
    protocol=contract.build_family_oos_preregistration(
        preregistration_id="HES-INDICATOR-OOS-TREND-TEST",
        family_id="indicator_strategy",
        family_version=paper.POLICY_VERSION,
        strategy_variant_id="trend_confirmation",
        train_start_at=(now+timedelta(days=1)).isoformat(),
        train_end_at=(now+timedelta(days=2)).isoformat(),
        oos_start_at=(now+timedelta(days=4)).isoformat(),
        oos_end_at=(now+timedelta(days=30)).isoformat(),
        purge_seconds=86400,
        source_manifest_sha256="a"*64,
        baseline_source_sha256=contract.NO_TRADE_BASELINE_SOURCE_SHA256,
        hypothesis_id="HES-INDICATOR-TREND-TEST",
        multiple_testing_family="indicator-family-v1",
    )
    monkeypatch.setattr(contract,"datetime",real_datetime)

    signal_close=(int(datetime.now(timezone.utc).timestamp())//900)*900
    rows15=[bar(signal_close-(220-i)*900,900) for i in range(220)]
    rows1=[bar(signal_close-(239-i)*60,60) for i in range(240)]
    rows1[-1]=bar(signal_close,60,o=100,h=101,l=99.5,c=100.5)
    frames={"15m":rows15,"1m":rows1,
        "1h":[bar(signal_close-(240-i)*3600,3600) for i in range(240)],
        "4h":[bar(signal_close-(240-i)*14400,14400) for i in range(240)]}
    dummy=SimpleNamespace(regime=SimpleNamespace(label="BULLISH"))
    monkeypatch.setattr(paper,"snapshot_asof",lambda rows,tf,ts:(dummy,"a"*64))
    candidate=SimpleNamespace(
        variant_id="trend_confirmation",direction="LONG",regime="BULLISH",
        family_version=paper.POLICY_VERSION,stop_distance=1.0,target_distance=3.0,
        reason_codes=("HTF_ALIGNMENT",),feature_snapshot={"adx_14":25.0},
    )
    monkeypatch.setattr(paper,"evaluate_indicator_family",lambda *args,**kwargs:[candidate])
    state={"last_processed_1m_open_time":rows1[-2]["open_time"],
        "last_processed_signal_close_time":signal_close-900,"active":{},"processed_1m_bars":0}
    class Journal:
        def __init__(self): self.rows=[]
        def append_decision(self,row): self.rows.append(dict(row))
    class Outcomes:
        def append_event(self,row): raise AssertionError("candidate should remain open")
    decisions=Journal()
    provenance={
        "run_id":"HESIND-test-run-0001","service_name":paper.SERVICE_NAME,
        "policy_version":paper.POLICY_VERSION,"code_release_id":"f"*40,
        "source_hashes":{"indicator_family":"b"*64},
        "source_manifest_sha256":protocol["source_manifest_sha256"],
        "run_manifest_sha256":"c"*64,
    }
    baselines={}
    baseline_path=tmp_path/"baseline.jsonl"
    processed=paper.process_new_closed_minutes(
        frames,state,decisions,Outcomes(),
        run_provenance=provenance,
        oos_registrations={protocol["preregistration_id"]:protocol},
        baseline_events=baselines,baseline_ledger_path=baseline_path,
    )
    assert processed==1
    row=next(x for x in decisions.rows if x["status"]=="OPENED")
    assert row["strategy_variant_id"]=="trend_confirmation"
    assert row["sample_role"]=="OOS"
    assert row["baseline_evidence_status"]=="PENDING"
    assert row.get("baseline_evidence_sha256") is None
    assert not baseline_path.exists()
    assert row["run_id"]==provenance["run_id"]
    assert row["source_record_sha256"]==paper.record_sha256(row)
    assert row["max_hold_minutes"]==paper.MAX_HOLD_MINUTES
    position=state["active"]["trend_confirmation"]
    paper._extend_1m_path(position,bar(signal_close+60,60,o=100.5,h=103.2,l=100.4,c=103.0))
    position["hold_minutes"]+=1
    outcome=paper._outcome(position,bar(signal_close+60,60,o=100.5,h=103.2,l=100.4,c=103.0),103.0,"TAKE_PROFIT")
    # Advance only the contract clock past the simulated market close. This keeps
    # candidate observation latency realistic while ensuring the baseline has matured.
    class AfterExitDateTime(real_datetime):
        @classmethod
        def now(cls,tz=None):
            return real_datetime.now(tz)+timedelta(minutes=2)
    monkeypatch.setattr(contract,"datetime",AfterExitDateTime)
    outcome,baselines=paper._mature_oos_baseline(position,outcome,baselines,baseline_path)
    monkeypatch.setattr(contract,"datetime",real_datetime)
    assert outcome["baseline_evidence_status"]=="MATCHED"
    assert outcome["baseline_net_R"]==0.0
    assert outcome["baseline_evaluation_horizon_minutes"]==outcome["hold_minutes"]
    assert outcome["baseline_evaluation_end_at"]==datetime.fromtimestamp(
        outcome["exit_candle_close_time"],timezone.utc
    ).isoformat()
    assert len(baselines)==1
    assert outcome["outcome_semantics"]=="INDICATOR_1M_BAR_OHLC_RESEARCH_PROXY_NOT_PAPER_FILL"
    assert outcome["paper_fill_confirmed"] is False
    assert outcome["performance_eligible"] is False
    assert outcome["sample_role"]=="OOS"
    assert outcome["baseline_net_R"]==0.0
    assert outcome["candidate_source_sha256"]==row["source_record_sha256"]
    assert outcome["run_manifest_sha256"]==provenance["run_manifest_sha256"]
    assert outcome["path_provenance_status"]=="VERIFIED_CHAIN_V1"
    assert outcome["one_minute_candle_count"]==2
    assert outcome["one_minute_path_sha256"]!=outcome["entry_1m_candle_sha256"]
    assert outcome["max_hold_minutes"]==paper.MAX_HOLD_MINUTES


def test_legacy_indicator_position_does_not_get_a_fabricated_1m_path():
    position={"candidate_event_id":"legacy-candidate","hold_minutes":0}
    paper._extend_1m_path(position,bar(1_800_000_000,60))
    assert position["path_provenance_status"]=="LEGACY_PATH_INCOMPLETE"
    assert position.get("one_minute_path_sha256") is None
    assert position.get("one_minute_candle_count") is None
