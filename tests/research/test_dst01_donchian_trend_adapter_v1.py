from types import SimpleNamespace

import pytest

from research.dst01_donchian_trend_adapter_v1 import (
    ADAPTER_ID, build_dst01_donchian_trend_v1_adapter,
)

DEFINITION = {
    "entry": "DONCHIAN55_CLOSE_BREAKOUT_NEXT_OPEN",
    "stop": "FIXED_2X_SMA_TR20_FROM_ACTUAL_ENTRY",
    "exit": "OPPOSITE_DONCHIAN20_CLOSE_NEXT_OPEN",
    "collision": "STOP_FIRST_ADVERSE_GAP_OPEN",
    "position_policy": "ONE_POSITION_PER_SYMBOL_NO_PYRAMIDING",
}


def make_rows(n=62, symbol="ETH_USDT"):
    rows = []
    start = 1672531200
    for i in range(n):
        op, hi, lo, close = 99.5, 100.0, 99.0, 99.5
        if i == 55:
            op, hi, lo, close = 99.5, 102.0, 99.0, 101.0
        elif i == 56:
            op, hi, lo, close = 101.5, 103.0, 100.5, 102.0
        elif i == 57:
            op, hi, lo, close = 100.0, 100.5, 98.5, 98.5
        rows.append({
            "open_time": start + i * 14400, "open": op, "high": hi,
            "low": lo, "close": close, "volume": 10.0,
            "closed": True, "source": "gateio_public_spot",
            "symbol": symbol, "timeframe": "4h",
        })
    return rows


def hypothesis():
    return {"adapter_id": ADAPTER_ID, "hypothesis_id": "DST01-XFER-001",
            "definition": DEFINITION}


def test_frozen_breakout_enters_next_open_and_stop_resolves_stop_first():
    rows = make_rows()
    adapter = build_dst01_donchian_trend_v1_adapter(full_rows=rows)
    split = SimpleNamespace(split_id="DEV_2023", end_open_time_exclusive=rows[-1]["open_time"] + 14400)
    events = adapter(rows[55:], hypothesis(), split)
    candidates = [e for e in events if e["event_type"] == "CANDIDATE"]
    entries = [e for e in events if e["event_type"] == "ENTRY"]
    resolved = [e for e in events if e["event_type"] == "RESOLVED"]
    assert len(candidates) == len(entries) == len(resolved) == 1
    assert entries[0]["entry_time"] == candidates[0]["event_time"] + 14400
    assert resolved[0]["exit_reason"] == "STOP"
    assert resolved[0]["gross_r"] == pytest.approx(-1.0)
    assert resolved[0]["cost_status"] == "UNVERIFIED_STRESS_ASSUMPTION"
    assert resolved[0]["exit_time"] == resolved[0]["event_time"] + 14400


def test_no_breakout_is_explicit_no_trade():
    rows = make_rows(60)
    rows[55]["close"] = 99.5
    events = build_dst01_donchian_trend_v1_adapter(full_rows=rows)(
        rows[55:], hypothesis(), SimpleNamespace(split_id="S", end_open_time_exclusive=rows[-1]["open_time"] + 14400)
    )
    assert any(e["event_type"] == "NO_TRADE" and e["reason_code"] == "NO_DONCHIAN55_CLOSE_BREAKOUT" for e in events)


def test_unresolved_position_is_censored_at_split_boundary():
    rows = make_rows(60)
    for row in rows[57:]:
        row["open"], row["low"], row["high"], row["close"] = 101.5, 100.0, 103.0, 102.0
    events = build_dst01_donchian_trend_v1_adapter(full_rows=rows)(
        rows[55:], hypothesis(), SimpleNamespace(split_id="S", end_open_time_exclusive=rows[-1]["open_time"] + 14400)
    )
    assert any(e["event_type"] == "CENSORED" for e in events)
    assert not any(e["event_type"] == "RESOLVED" for e in events)


def test_rejects_wrong_symbol_timeframe_open_or_gap():
    rows = make_rows()
    rows[10]["closed"] = False
    with pytest.raises(ValueError, match="DST01_DATA_SCOPE_OR_CLOSED_FLAG_MISMATCH"):
        build_dst01_donchian_trend_v1_adapter(full_rows=rows)
    rows = make_rows()
    rows[10]["open_time"] += 1
    with pytest.raises(ValueError, match="DST01_GAP_DUPLICATE_OR_ORDER_FAILURE"):
        build_dst01_donchian_trend_v1_adapter(full_rows=rows)


def test_rejects_hypothesis_definition_or_adapter_drift():
    rows = make_rows()
    adapter = build_dst01_donchian_trend_v1_adapter(full_rows=rows)
    bad = {**hypothesis(), "definition": {**DEFINITION, "stop": "TRAILING"}}
    with pytest.raises(ValueError, match="DST01_FROZEN_DEFINITION_MISMATCH"):
        adapter(rows[55:], bad, SimpleNamespace(split_id="S", end_open_time_exclusive=rows[-1]["open_time"] + 14400))


def test_shared_replay_persists_hash_chained_trade_events_and_is_idempotent(tmp_path):
    import json
    from research.historical_hypothesis_replay_v1 import (
        ChronologicalSplit, freeze_hypothesis, inventory_candle_jsonl,
        run_historical_replay, verify_event_chain,
    )

    rows = make_rows()
    source = tmp_path / "eth_4h.jsonl"
    source.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows))
    loaded, manifest = inventory_candle_jsonl(
        tmp_path, "eth_4h.jsonl", dataset_id="DST01_XFER_ETH_4H_TEST",
        venue="gateio_public_spot", market="spot", symbol="ETH_USDT",
        timeframe="4h", timeframe_seconds=14400, access_class="DEVELOPMENT",
        max_rows=len(rows),
    )
    source_hash = manifest.source_prefix_sha256
    frozen = freeze_hypothesis({
        "schema": "hes_frozen_research_hypothesis_v1",
        "hypothesis_id": "DST01-XFER-ETH-TEST", "adapter_id": ADAPTER_ID,
        "definition": DEFINITION, "source_hashes": {"prereg": "a" * 64, "dataset": source_hash},
        "status": "PREREGISTERED", "preregistration_sha256": "b" * 64,
    })
    split = ChronologicalSplit(
        split_id="DEV_TEST", start_open_time=rows[55]["open_time"],
        end_open_time_exclusive=rows[-1]["open_time"] + 14400,
        role="DEVELOPMENT", purge_seconds=0,
    )
    adapter = build_dst01_donchian_trend_v1_adapter(full_rows=loaded)
    first = run_historical_replay(
        frozen_hypothesis=frozen, rows=loaded, manifest=manifest, splits=[split],
        adapters={ADAPTER_ID: adapter}, output_dir=tmp_path / "journal",
    )
    second = run_historical_replay(
        frozen_hypothesis=frozen, rows=loaded, manifest=manifest, splits=[split],
        adapters={ADAPTER_ID: adapter}, output_dir=tmp_path / "journal",
    )
    ledger = tmp_path / "journal" / f"{first['run_id']}.events.jsonl"
    events = [json.loads(line) for line in ledger.read_text().splitlines()]
    assert first["event_count"] == len(events)
    assert verify_event_chain(events)[1] == first["events_sha256"]
    assert second["idempotent_replay"] is True
    assert first["performance_eligible"] is False
    assert first["execution_enabled"] is False
    assert any(event["event_type"] == "RESOLVED" for event in events)


def test_split_boundary_censors_without_looking_into_next_split():
    rows = make_rows(60)
    for row in rows[57:]:
        row["open"], row["low"], row["high"], row["close"] = 101.5, 100.0, 103.0, 102.0
    split_end = rows[58]["open_time"]
    selected = rows[55:58]
    events = build_dst01_donchian_trend_v1_adapter(full_rows=rows)(
        selected, hypothesis(), SimpleNamespace(split_id="DEV", end_open_time_exclusive=split_end)
    )
    censored = [event for event in events if event["event_type"] == "CENSORED"]
    assert len(censored) == 1
    assert censored[0]["event_time"] < split_end
    assert not any(event.get("exit_time") is not None and event["exit_time"] > split_end for event in events)


def test_candidate_is_journaled_when_next_open_is_outside_split():
    rows = make_rows(60)
    split_end = rows[56]["open_time"]
    events = build_dst01_donchian_trend_v1_adapter(full_rows=rows)(
        rows[55:56], hypothesis(), SimpleNamespace(split_id="DEV", end_open_time_exclusive=split_end)
    )
    assert [event["event_type"] for event in events] == ["CANDIDATE", "REJECTED"]
    assert events[1]["reason_code"] == "NEXT_OPEN_OUTSIDE_SPLIT"


def test_short_breakout_uses_symmetric_stop_and_directional_r():
    rows = make_rows(62)
    rows[55].update({"open": 99.5, "high": 100.0, "low": 98.0, "close": 98.5})
    rows[56].update({"open": 98.0, "high": 99.0, "low": 97.5, "close": 98.0})
    rows[57].update({"open": 98.5, "high": 100.5, "low": 97.0, "close": 99.0})
    events = build_dst01_donchian_trend_v1_adapter(full_rows=rows)(
        rows[55:], hypothesis(), SimpleNamespace(split_id="DEV", end_open_time_exclusive=rows[-1]["open_time"] + 14400)
    )
    candidate = next(event for event in events if event["event_type"] == "CANDIDATE")
    resolved = next(event for event in events if event["event_type"] == "RESOLVED")
    assert candidate["direction"] == "SHORT"
    assert resolved["direction"] == "SHORT"
    assert resolved["exit_reason"] == "STOP"
    assert resolved["gross_r"] < 0
