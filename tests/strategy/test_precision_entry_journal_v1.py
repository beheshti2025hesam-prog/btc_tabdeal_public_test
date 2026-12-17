from datetime import datetime, timezone
import pytest
from forward.forward_journal_v1 import ForwardJournalV1
from scripts.run_precision_entry_journal_v1 import (
    build_blocked_report, build_paper_candidate, build_precision_event, resolve_candidate,
)

NOW=datetime(2026,11,3,9,0,tzinfo=timezone.utc)
CONTEXT={
    "setup_id":"hes-setup-BTC_USDT-15m-1800000000-LONG",
    "evidence_sha256":"a"*64,
    "direction":"LONG",
    "market_regime":"UPTREND",
    "stop_price":99.0,
    "target_price":103.0,
    "planned_entry_price":100.0,
    "entry_zone_low":99.75,
    "entry_zone_high":100.0,
    "observed_at":1800000000,
    "valid_until":1800000900,
}

def bar(open_time,high,low,close,open_price=None):
    return {
        "schema":"hes_global_candle_v1","source":"gateio_public_spot",
        "symbol":"BTC_USDT","timeframe":"1m","closed":True,
        "open_time":open_time,"close_time":open_time+60,
        "open":str(close if open_price is None else open_price),"high":str(high),"low":str(low),
        "close":str(close),"volume":"1.0",
    }

def ready_event(entry_candle):
    signal_candle = bar(
        entry_candle["open_time"] - 60, 100.5, 99.5, 100.0, open_price=100.0
    )
    engine_result = {
        "schema": "hes_precision_entry_v1",
        "state": "READY",
        "direction": CONTEXT["direction"],
        "reason_codes": (),
        "evidence": {"setup_id": CONTEXT["setup_id"], "age_seconds": 5},
        "authority": "ADVISORY_ONLY_RISK_GATE_UNCHANGED",
        "execution_enabled": False,
        "orders_placed": False,
    }
    return build_precision_event(
        setup_context=CONTEXT, candle=signal_candle,
        engine_result=engine_result, observed_at=NOW,
    )

def candidate(entry_candle=None):
    entry_candle = entry_candle or bar(1800000000,101.0,99.5,100.0)
    return build_paper_candidate(
        setup_context=CONTEXT,
        candle=entry_candle,
        ready_event=ready_event(entry_candle),
        observed_at=NOW,
    )

def test_event_id_is_stable_per_setup_and_closed_candle():
    engine={"state":"WAIT","reason_codes":["MICROSTRUCTURE_TRIGGER_NOT_CONFIRMED"],"evidence":{"close":100.0}}
    candle={"close_time":1800000060,"close":"100.0","open_time":1800000000}
    a=build_precision_event(setup_context=CONTEXT,candle=candle,engine_result=engine,observed_at=NOW)
    b=build_precision_event(setup_context=CONTEXT,candle=candle,engine_result=engine,observed_at=NOW)
    assert a["event_id"]==b["event_id"]
    assert a["market_regime"] == "UPTREND"
    assert a["setup_context"] == CONTEXT
    assert len(a["evidence_sha256"])==64
    assert a["execution_enabled"] is False and a["orders_placed"] is False

def test_precision_event_replay_ignores_poll_telemetry_but_preserves_evidence_conflicts(tmp_path):
    from scripts.run_precision_entry_journal_v1 import append_immutable_event
    journal = ForwardJournalV1(tmp_path / "precision-events.jsonl")
    candle = {"open_time": 1800000000, "close_time": 1800000060, "close": "100.0"}
    first_engine = {"state": "WAIT", "reason_codes": ["MICROSTRUCTURE_TRIGGER_NOT_CONFIRMED"],
                    "evidence": {"close": 100.0, "age_seconds": 3}}
    replay_engine = {"state": "WAIT", "reason_codes": ["MICROSTRUCTURE_TRIGGER_NOT_CONFIRMED"],
                     "evidence": {"close": 100.0, "age_seconds": 18}}
    first = build_precision_event(setup_context=CONTEXT, candle=candle,
                                  engine_result=first_engine, observed_at=NOW)
    replay = build_precision_event(setup_context=CONTEXT, candle=candle,
                                   engine_result=replay_engine,
                                   observed_at=NOW.replace(second=15))
    assert first["evidence_sha256"] == replay["evidence_sha256"]
    assert first["engine_evidence"] == replay["engine_evidence"]
    assert append_immutable_event(journal, first) is True
    assert append_immutable_event(journal, replay) is False

    # A revised OHLCV bar under the same setup/candle ID is not a replay.
    revised_candle = dict(candle, high="101.0")
    revised_bar = build_precision_event(setup_context=CONTEXT, candle=revised_candle,
                                        engine_result=replay_engine,
                                        observed_at=NOW.replace(second=30))
    with pytest.raises(ValueError, match="IMMUTABLE_JOURNAL_EVENT_ID_CONFLICT"):
        append_immutable_event(journal, revised_bar)

    changed_engine = {"state": "READY", "reason_codes": [],
                      "evidence": {"close": 100.0, "age_seconds": 18}}
    changed = build_precision_event(setup_context=CONTEXT, candle=candle,
                                    engine_result=changed_engine, observed_at=NOW)
    with pytest.raises(ValueError, match="IMMUTABLE_JOURNAL_EVENT_ID_CONFLICT"):
        append_immutable_event(journal, changed)

    # A pre-fix row has no raw candle payload; do not silently call it a replay.
    legacy_journal = ForwardJournalV1(tmp_path / "legacy-precision-events.jsonl")
    legacy_record = dict(first)
    legacy_record.pop("candle_evidence")
    legacy_journal.append_event(legacy_record)
    with pytest.raises(ValueError, match="IMMUTABLE_JOURNAL_EVENT_ID_CONFLICT"):
        append_immutable_event(legacy_journal, first)


def test_paper_candidate_is_bound_to_setup_and_never_an_order():
    row=candidate()
    assert row["setup_id"]==CONTEXT["setup_id"]
    assert row["market_regime"] == "UPTREND"
    assert row["setup_context"] == CONTEXT
    assert row["preapproval_paper_eligible"] is True
    assert row["paper_only"] is True
    assert row["execution_enabled"] is False and row["orders_placed"] is False
    assert row["entry_semantics"] == "NEXT_1M_OPEN_AFTER_READY_CLOSE"
    assert row["entry_time"] == row["entry_candle"]["open_time"]
    assert row["entry_price"] == float(row["entry_candle"]["open"])
    assert row["decision_event_id"] == ready_event(row["entry_candle"])["event_id"]

def test_market_regime_is_required_and_direction_aligned():
    with pytest.raises(ValueError, match="PRECISION_ENTRY_MARKET_REGIME_INVALID"):
        build_paper_candidate(setup_context={**CONTEXT, "market_regime": "DOWNTREND"}, candle=bar(1800000000,101,99.5,100), ready_event=ready_event(bar(1800000000,101,99.5,100)), observed_at=NOW)
    c = candidate()
    c.pop("market_regime")
    assert resolve_candidate(c, [bar(c["entry_time"], 103.5, 100.1, 103.0)]) is None




def test_next_open_outside_entry_zone_does_not_create_candidate():
    candle = bar(1800000000, 101.5, 100.5, 101.0)
    assert build_paper_candidate(
        setup_context=CONTEXT, candle=candle,
        ready_event=ready_event(candle), observed_at=NOW,
    ) is None


def test_candidate_requires_exact_ready_close_to_next_open_link():
    candle = bar(1800000000, 101.0, 99.5, 100.0)
    event = dict(ready_event(candle), candle_close_time=1800000060)
    with pytest.raises(ValueError, match="PRECISION_ENTRY_NEXT_OPEN_READY_EVENT_LINK_INVALID"):
        build_paper_candidate(
            setup_context=CONTEXT, candle=candle,
            ready_event=event, observed_at=NOW,
        )


def test_candidate_rejects_tampered_ready_event_evidence_digest():
    candle = bar(1800000000, 101.0, 99.5, 100.0)
    event = ready_event(candle)
    event["candle_evidence"]["close"] = "99.9"
    with pytest.raises(ValueError, match="PRECISION_ENTRY_NEXT_OPEN_READY_EVENT_LINK_INVALID"):
        build_paper_candidate(
            setup_context=CONTEXT, candle=candle,
            ready_event=event, observed_at=NOW,
        )


def test_resolver_rejects_entry_bar_changed_after_candidate_creation():
    c = candidate()
    changed = bar(c["entry_time"], 102.0, 99.5, 100.0)
    assert resolve_candidate(c, [changed]) is None

def test_append_only_writer_deduplicates_precision_events(tmp_path):
    journal=ForwardJournalV1(tmp_path/"precision.jsonl")
    row=candidate()
    assert journal.append_event(row) is True
    assert journal.append_event(row) is False

def test_long_take_profit_resolves_win():
    entry_bar=bar(1800000000,103.5,100.1,103.0,open_price=100.0)
    c=candidate(entry_bar)
    outcome=resolve_candidate(c,[entry_bar])
    assert outcome["outcome"]=="WIN"
    assert outcome["market_regime"] == "UPTREND"
    assert outcome["gross_r"]==3.0
    assert outcome["exit_candle"]["close_time"] == outcome["exit_close_time"]
    assert len(outcome["exit_candle_sha256"]) == 64

def test_long_stop_loss_resolves_loss():
    entry_bar=bar(1800000000,101.0,98.5,99.0,open_price=100.0)
    c=candidate(entry_bar)
    outcome=resolve_candidate(c,[entry_bar])
    assert outcome["outcome"]=="LOSS"
    assert outcome["gross_r"]==-1.0

def test_same_candle_stop_and_target_is_conservatively_a_loss():
    entry_bar=bar(1800000000,104.0,98.0,101.0,open_price=100.0)
    c=candidate(entry_bar)
    outcome=resolve_candidate(c,[entry_bar])
    assert outcome["outcome"]=="LOSS"
    assert outcome["reason"]=="STOP_AND_TARGET_SAME_CANDLE_CONSERVATIVE_LOSS"

def test_future_gap_remains_unresolved():
    c=candidate()
    outcome=resolve_candidate(c,[bar(c["entry_time"]+60,104.0,100.0,103.0)])
    assert outcome is None

def test_short_direction_uses_inverse_stop_target_geometry():
    entry_bar=bar(1800000000,101.5,96.5,98.0,open_price=100.0)
    c=candidate(entry_bar)
    c.update({"direction":"SHORT","market_regime":"DOWNTREND","entry_price":100.0,"stop_price":101.0,"target_price":97.0})
    outcome=resolve_candidate(c,[entry_bar])
    assert outcome["outcome"]=="LOSS"
    assert outcome["gross_r"]==-1.0

def test_24_hour_timeout_requires_contiguous_one_minute_candles():
    rows=[bar(1800000000+i*60,100.5,99.5,100.0) for i in range(1440)]
    c=candidate(rows[0])
    outcome=resolve_candidate(c,rows)
    assert outcome["outcome"]=="TIMEOUT"
    assert outcome["reason"]=="MAX_HOLD_24H_REACHED"


def test_same_event_id_with_changed_payload_is_a_conflict(tmp_path):
    import pytest
    from scripts.run_precision_entry_journal_v1 import append_immutable_event
    journal = ForwardJournalV1(tmp_path / "events.jsonl")
    row = candidate()
    assert append_immutable_event(journal, row) is True
    assert append_immutable_event(journal, row) is False
    changed = dict(row, entry_price=101.0)
    with pytest.raises(ValueError, match="IMMUTABLE_JOURNAL_EVENT_ID_CONFLICT"):
        append_immutable_event(journal, changed)


def test_data_root_is_shared_state_not_release_checkout(tmp_path):
    from scripts.run_precision_entry_journal_v1 import resolve_data_root
    release = tmp_path / "opt/hes-trade-agent/releases/abc123"
    shared = tmp_path / "opt/hes-trade-agent"
    resolved = resolve_data_root(code_root=release, configured_root=shared)
    assert resolved == shared
    assert resolved != release
    assert (resolved / "data/forward") != (release / "data/forward")


def test_systemd_unit_runs_immutable_release_and_writes_shared_data_only():
    from pathlib import Path
    unit = Path("deploy/systemd/hes-precision-entry-journal.service").read_text()
    assert "WorkingDirectory=/opt/hes-trade-agent/current" in unit
    assert "HES_DATA_ROOT=/opt/hes-trade-agent" in unit
    assert "Environment=PYTHONPATH=/opt/hes-trade-agent/current" in unit
    assert "ExecStart=/opt/hes-trade-agent/.venv/bin/python -u /opt/hes-trade-agent/current/scripts/run_precision_entry_journal_v1.py" in unit
    assert "ReadWritePaths=/opt/hes-trade-agent/data/forward /opt/hes-trade-agent/logs" in unit
    assert "WorkingDirectory=/opt/hes-trade-agent\n" not in unit


def test_blocked_report_preserves_verified_segmented_ledger_counts(tmp_path, monkeypatch):
    import scripts.run_precision_entry_journal_v1 as worker

    journals = {
        "EVENTS": ForwardJournalV1(tmp_path / "events.jsonl"),
        "CANDIDATES": ForwardJournalV1(tmp_path / "candidates.jsonl"),
        "OUTCOMES": ForwardJournalV1(tmp_path / "outcomes.jsonl"),
    }
    counts = {"EVENTS": 3, "CANDIDATES": 2, "OUTCOMES": 1}
    for name, journal in journals.items():
        for index in range(counts[name]):
            journal.append_event({"event_id": f"{name}-{index}", "kind": name.lower()})
        journal.seal()
        monkeypatch.setattr(worker, name, journal)

    report = build_blocked_report(RuntimeError("MarketDataRejected:INSUFFICIENT_CLOSED_CANDLES"), now=NOW)

    assert report["status"] == "BLOCKED"
    assert report["event_count"] == 3
    assert report["candidate_count"] == 2
    assert report["outcome_count"] == 1
    assert report["daily_signal_cap"] == 3
    assert report["daily_signal_cap_is_quota"] is False
    assert report["ledger_integrity_errors"] == []
    assert report["execution_enabled"] is False
    assert report["orders_placed"] is False
    assert report["reason_codes"] == ["RuntimeError:MarketDataRejected:INSUFFICIENT_CLOSED_CANDLES"]
