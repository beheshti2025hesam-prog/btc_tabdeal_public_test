import json

import pytest

from research.historical_replay_journal_validator_v1 import candidate_occurrence_key_v1
from research.historical_replay_journal_writer_v1 import ReplayJournalWriterV1
from research.sde_blackbox_replay_adapter_v1 import SDE_JOURNAL_GATE_MANIFEST_V1
from research.sde_replay_journal_bridge_v1 import (
    SDEJournalBridgeError,
    write_sde_wave02_events_to_journal_v1,
)


RUN_ID = "sde-journal-bridge-test"
SPLIT_ID = "sde-dev-2023"
DATASET_SHA = "a" * 64
SELECTION_SHA = "b" * 64
START = 1_672_531_200
TF = 14_400


def _key(candle_id, ordinal):
    return candidate_occurrence_key_v1(
        run_id=RUN_ID, adapter_id="sde_wave02_v2",
        adapter_version="sde_wave02_v2",
        decision_candle_id=str(candle_id), evaluation_ordinal=ordinal,
    )


def _trace(*, fail_at=None):
    rows = []
    for gate in SDE_JOURNAL_GATE_MANIFEST_V1:
        if fail_at == gate["gate_id"]:
            rows.append({
                "gate_id": gate["gate_id"], "gate_version": gate["gate_version"],
                "ordinal": gate["ordinal"], "status": "FAIL",
                "reason_codes": ["FIXTURE_GATE_FAIL"], "evidence_refs": ["sha256:fixture"],
            })
            stopped = True
            continue
        if "stopped" in locals() and stopped:
            rows.append({
                "gate_id": gate["gate_id"], "gate_version": gate["gate_version"],
                "ordinal": gate["ordinal"], "status": "NOT_EVALUATED",
                "reason_codes": ["UPSTREAM_GATE_FAILED"], "evidence_refs": ["sha256:fixture"],
                "not_evaluated_reason": "UPSTREAM_GATE_FAILED:FIXTURE",
            })
        else:
            rows.append({
                "gate_id": gate["gate_id"], "gate_version": gate["gate_version"],
                "ordinal": gate["ordinal"], "status": "PASS",
                "reason_codes": [], "evidence_refs": ["sha256:fixture"],
            })
    return rows


def _writer(path):
    split_end = START + 3 * TF
    policy = {
        "policy_id": "ALLOW_EXIT_CANDLE_CLOSE_EQUAL_TO_SPLIT_END_V1",
        "timeframe_seconds": TF,
        "splits": [{
            "split_id": SPLIT_ID,
            "start_open_time_inclusive_ms": START * 1000,
            "end_open_time_exclusive_ms": split_end * 1000,
        }],
    }
    return ReplayJournalWriterV1(
        path=path, run_id=RUN_ID, gate_manifest=SDE_JOURNAL_GATE_MANIFEST_V1,
        run_metadata={
            "dataset_manifest_sha256": DATASET_SHA,
            "evaluation_selection_manifest_sha256": SELECTION_SHA,
            "split_id": SPLIT_ID,
        },
        split_exit_close_policy=policy,
        clock_ms=lambda: 1_800_000_000_000,
    )


def _events():
    no_trade_open = START
    trade_open = START + TF
    no_trade_key = _key(no_trade_open, 0)
    trade_key = _key(trade_open, 1)
    no_trade = {
        "event_type": "NO_TRADE", "event_time": no_trade_open + TF,
        "reason_code": "REGIME_NOT_MATCHED:RANGE", "market_regime": "RANGE",
        "hypothesis_id": "BULL-VOLATILITY-01",
        "decision_candle_id": str(no_trade_open), "evaluation_ordinal": 0,
        "candidate_occurrence_key": no_trade_key,
        "evaluation_selection_manifest_sha256": SELECTION_SHA,
        "decision_window_sha256": "c" * 64, "split_id": SPLIT_ID,
        "gate_trace": _trace(fail_at="HYPOTHESIS_REGIME_MATCH"),
    }
    trace = _trace()
    candidate = {
        "event_type": "CANDIDATE", "event_time": trade_open + TF,
        "candidate_event_id": "legacy-strategy-candidate-17",
        "direction": "LONG", "market_regime": "BULL",
        "entry_reference": 100.0, "stop_loss": 99.0, "take_profit": 102.0,
        "hypothesis_id": "BULL-VOLATILITY-01",
        "decision_candle_id": str(trade_open), "evaluation_ordinal": 1,
        "candidate_occurrence_key": trade_key,
        "evaluation_selection_manifest_sha256": SELECTION_SHA,
        "decision_window_sha256": "d" * 64, "split_id": SPLIT_ID,
        "gate_trace": trace,
    }
    entry = {
        "event_type": "ENTRY", "event_time": trade_open + TF,
        "candidate_event_id": "legacy-strategy-candidate-17",
        "direction": "LONG", "entry_price": 100.0,
        "stop_loss": 99.0, "take_profit": 102.0,
        "hypothesis_id": "BULL-VOLATILITY-01",
        "decision_candle_id": str(trade_open), "evaluation_ordinal": 1,
        "candidate_occurrence_key": trade_key,
        "evaluation_selection_manifest_sha256": SELECTION_SHA,
        "decision_window_sha256": "d" * 64, "split_id": SPLIT_ID,
        "gate_trace": trace,
    }
    # The exit candle opens before split end and closes exactly at split end:
    # approved Option A ownership.
    resolved = {
        "event_type": "RESOLVED", "event_time": trade_open + TF,
        "exit_time": trade_open + 2 * TF,
        "candidate_event_id": "legacy-strategy-candidate-17",
        "exit_reason": "TARGET", "exit_price": 102.0, "gross_r": 2.0,
        "costs_verified": False, "hypothesis_id": "BULL-VOLATILITY-01",
        "decision_candle_id": str(trade_open), "evaluation_ordinal": 1,
        "candidate_occurrence_key": trade_key,
        "evaluation_selection_manifest_sha256": SELECTION_SHA,
        "decision_window_sha256": "d" * 64, "split_id": SPLIT_ID,
        "gate_trace": trace,
    }
    return [no_trade, candidate, entry, resolved]


def test_sde_events_bridge_to_complete_no_trade_and_resolved_journal(tmp_path):
    writer = _writer(tmp_path / "sde.jsonl")
    summary = write_sde_wave02_events_to_journal_v1(
        events=_events(), writer=writer, expected_selected_count=2,
        expected_selection_manifest_sha256=SELECTION_SHA,
        expected_split_id=SPLIT_ID,
        market_ref={"venue": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "4h"},
    )
    split_end_ms = (START + 3 * TF) * 1000
    result = writer.complete(event_time_ms=split_end_ms)
    writer.close()

    assert summary == {
        "selected_decisions": 2, "no_trade": 1, "rejected": 0,
        "entered": 1, "resolved": 1, "censored": 0,
    }
    assert result["valid"] is True
    assert result["candidate_count"] == 2
    assert result["entered_count"] == 1
    assert result["terminal_counts"]["CLOSED_NO_ENTRY"] == 1
    assert result["terminal_counts"]["EXIT_RESOLVED"] == 1

    rows = [json.loads(line) for line in (tmp_path / "sde.jsonl").read_text().splitlines()]
    observed = [r for r in rows if r["record_type"] == "CANDIDATE_OBSERVED"]
    assert len(observed) == 2
    assert all(r["candidate_event_id"].startswith("occ:v1:") for r in observed)
    resolved_candidate = next(r for r in observed if r["payload"]["observed_facts"]["direction"] == "LONG")
    assert resolved_candidate["source_ref"]["legacy_candidate_event_id"] == "legacy-strategy-candidate-17"
    exit_row = next(r for r in rows if r["record_type"] == "EXIT_RESOLVED")
    assert exit_row["payload"]["exit_close_time_ms"] == split_end_ms


def test_sde_bridge_rejects_bad_occurrence_key_before_writing_candidate(tmp_path):
    events = _events()
    events[0] = dict(events[0], candidate_occurrence_key="0" * 64)
    writer = _writer(tmp_path / "bad-key.jsonl")
    with pytest.raises(SDEJournalBridgeError, match="OCCURRENCE_KEY_RECOMPUTE_MISMATCH"):
        write_sde_wave02_events_to_journal_v1(
            events=events, writer=writer, expected_selected_count=2,
            expected_selection_manifest_sha256=SELECTION_SHA,
            expected_split_id=SPLIT_ID,
        )
    assert [r["record_type"] for r in writer.records] == ["RUN_STARTED"]
    writer.close()


def test_sde_bridge_requires_manifest_bound_selection_hash(tmp_path):
    writer = _writer(tmp_path / "bad-manifest.jsonl")
    with pytest.raises(SDEJournalBridgeError, match="RUN_SELECTION_MANIFEST_MISMATCH"):
        write_sde_wave02_events_to_journal_v1(
            events=_events(), writer=writer, expected_selected_count=2,
            expected_selection_manifest_sha256="e" * 64,
            expected_split_id=SPLIT_ID,
        )
    assert [r["record_type"] for r in writer.records] == ["RUN_STARTED"]
    writer.close()


def test_real_sde_adapter_to_writer_bridge_covers_each_selected_decision(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from research import sde_wave02_evaluator_v2 as sde
    import research.sde_blackbox_replay_adapter_v1 as adapter_module
    from research.sde_blackbox_replay_adapter_v1 import build_sde_wave02_adapter

    base = 1_609_459_200
    rows = [{
        "open_time": base + i * TF, "closed": True,
        "open": 100.0, "high": 100.5, "low": 99.5, "close": 100.0,
        "quote_volume": 1000.0, "volume": 10.0,
    } for i in range(100)]
    rows[62]["high"] = 102.0

    monkeypatch.setattr(
        adapter_module, "CausalRegimeLabelerV2",
        lambda **_: SimpleNamespace(label=lambda values: [
            SimpleNamespace(label="RANGE") for _ in values
        ]),
    )
    monkeypatch.setattr(sde, "wilder_atr", lambda values: [1.0] * len(values))
    monkeypatch.setattr(
        sde, "range_signal",
        lambda values, t, regime, atr: (
            ({"fixture_signal": True}, None) if t == 61 else (None, "FIXTURE_NO_SIGNAL")
        ),
    )

    def candidate_for(hid, signal, t, context, split_end_index):
        return ({
            "candidate_event_id": "legacy-real-adapter-candidate",
            "direction": "LONG", "entry": 100.0,
            "stop_loss": 99.0, "take_profit": 101.0,
            "entry_timestamp": sde.ts(context[t + 1]),
        }, None)

    monkeypatch.setattr(sde, "candidate_for", candidate_for)
    selected = rows[60:64]
    split_end = rows[65]["open_time"]
    split = SimpleNamespace(
        split_id=SPLIT_ID,
        start_open_time=selected[0]["open_time"],
        end_open_time_exclusive=split_end,
    )
    selection_policy = {
        "selection_mode": "ALL_CHRONOLOGICAL_SPLIT_ROWS_AFTER_DECISION_CLOSE_FILTER",
        "decision_timeframe": "4h", "stride_bars": 1,
        "ordinal_order": "CHRONOLOGICAL",
        "ordinal_scope": "BEFORE_REGIME_SIGNAL_CANDIDATE_OR_OUTCOME_FILTERING",
        "decision_candle_id": "SOURCE_OPEN_TIME_EPOCH_SECONDS",
        "decision_close_policy": "STRICTLY_BEFORE_SPLIT_END",
    }
    hypothesis = {
        "adapter_id": "sde_wave02_v2",
        "definition": {"sde_hypothesis_id": "RANGE-VOLUME-PROFILE-01"},
        "_replay_context": {
            "run_id": RUN_ID,
            "dataset_manifest_sha256": DATASET_SHA,
            "selection_policy": selection_policy,
        },
    }
    adapter = build_sde_wave02_adapter(authorized_context_rows=rows)
    events = adapter(selected, hypothesis, split)
    assert events
    selection_sha = events[0]["evaluation_selection_manifest_sha256"]
    assert len({e["decision_candle_id"] for e in events}) == 4

    policy = {
        "policy_id": "ALLOW_EXIT_CANDLE_CLOSE_EQUAL_TO_SPLIT_END_V1",
        "timeframe_seconds": TF,
        "splits": [{
            "split_id": SPLIT_ID,
            "start_open_time_inclusive_ms": selected[0]["open_time"] * 1000,
            "end_open_time_exclusive_ms": split_end * 1000,
        }],
    }
    writer = ReplayJournalWriterV1(
        path=tmp_path / "real-sde.jsonl", run_id=RUN_ID,
        gate_manifest=SDE_JOURNAL_GATE_MANIFEST_V1,
        run_metadata={
            "dataset_manifest_sha256": DATASET_SHA,
            "evaluation_selection_manifest_sha256": selection_sha,
            "split_id": SPLIT_ID,
        },
        split_exit_close_policy=policy,
        clock_ms=lambda: 1_800_000_000_000,
    )
    summary = write_sde_wave02_events_to_journal_v1(
        events=events, writer=writer, expected_selected_count=4,
        expected_selection_manifest_sha256=selection_sha,
        expected_split_id=SPLIT_ID,
    )
    result = writer.complete(event_time_ms=split_end * 1000)
    writer.close()

    assert summary == {
        "selected_decisions": 4, "no_trade": 3, "rejected": 0,
        "entered": 1, "resolved": 1, "censored": 0,
    }
    assert result["valid"] is True
    assert result["candidate_count"] == 4
    assert result["entered_count"] == 1
    assert result["terminal_counts"]["CLOSED_NO_ENTRY"] == 3
    assert result["terminal_counts"]["EXIT_RESOLVED"] == 1


def test_sde_bridge_preserves_legacy_censor_reason_without_inventing_cause(tmp_path):
    events = _events()
    legacy_terminal = dict(events[-1])
    legacy_terminal.update({
        "event_type": "CENSORED",
        "event_time": START + 2 * TF,
        "reason_code": "SPLIT_OR_DATA_END_BEFORE_RESOLUTION",
    })
    events[-1] = legacy_terminal
    writer = _writer(tmp_path / "censored.jsonl")
    summary = write_sde_wave02_events_to_journal_v1(
        events=events, writer=writer, expected_selected_count=2,
        expected_selection_manifest_sha256=SELECTION_SHA,
        expected_split_id=SPLIT_ID,
    )
    result = writer.complete(event_time_ms=(START + 3 * TF) * 1000)
    writer.close()

    assert summary["censored"] == 1
    assert summary["resolved"] == 0
    assert result["terminal_counts"]["CENSORED_POST_ENTRY"] == 1
    rows = [json.loads(line) for line in (tmp_path / "censored.jsonl").read_text().splitlines()]
    censor = next(row for row in rows if row["record_type"] == "CENSORED")
    assert censor["payload"]["reason_code"] == "OTHER"
    assert censor["payload"]["legacy_reason_code"] == "SPLIT_OR_DATA_END_BEFORE_RESOLUTION"
    assert censor["payload"]["legacy_censor_cause"] == "SPLIT_OR_DATA_END_CONFLATED"
