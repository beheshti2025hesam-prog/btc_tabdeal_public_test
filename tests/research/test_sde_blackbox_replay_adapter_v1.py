import random

import pytest

from research.historical_hypothesis_replay_v1 import ChronologicalSplit
from research.sde_blackbox_replay_adapter_v1 import build_sde_wave02_adapter
from research.sde_wave02_evaluator_v2 import TF, HYP


def _rows(n=100):
    rng = random.Random(31)
    rows = []
    price = 100.0
    for i in range(n):
        op = price
        close = max(1.0, op + rng.uniform(-1.5, 1.5))
        hi = max(op, close) + rng.uniform(0.1, 1.0)
        lo = max(0.1, min(op, close) - rng.uniform(0.1, 1.0))
        rows.append({
            "open_time": 1_609_459_200 + i * TF, "closed": True,
            "open": op, "high": hi, "low": lo, "close": close,
            "quote_volume": 1000.0, "volume": 10.0,
        })
        price = close
    return rows


def test_sde_adapter_requires_authorized_prefix_and_frozen_hypothesis():
    rows = _rows()
    adapter = build_sde_wave02_adapter(authorized_context_rows=rows)
    split = ChronologicalSplit("dev", rows[0]["open_time"], rows[-1]["open_time"] + TF,
                               "DEVELOPMENT", 0)
    with pytest.raises(ValueError, match="SDE_REPLAY_HYPOTHESIS_NOT_IN_FROZEN_WAVE02_REGISTRY"):
        adapter(rows, {"adapter_id": "sde_wave02_v2", "definition": {"sde_hypothesis_id": "UNKNOWN"}}, split)


def test_sde_adapter_refuses_any_2025_context_row():
    rows = _rows()
    rows[-1]["open_time"] = 1_735_689_600
    with pytest.raises(ValueError, match="SDE_REPLAY_2025_OR_OUT_OF_SCOPE_ROW_FORBIDDEN"):
        build_sde_wave02_adapter(authorized_context_rows=rows)


def test_sde_adapter_reuses_only_frozen_wave02_hypothesis_ids():
    assert set(HYP) == {
        "BULL-VOLATILITY-01", "BEAR-VOLATILITY-01", "RANGE-VOLUME-PROFILE-01",
    }


def test_sde_adapter_emits_full_no_trade_funnel_inside_split():
    rows = _rows(100)
    adapter = build_sde_wave02_adapter(authorized_context_rows=rows)
    end = rows[-1]["open_time"] + TF
    split = ChronologicalSplit("dev", rows[0]["open_time"], end, "DEVELOPMENT", 0)
    hypothesis = {
        "adapter_id": "sde_wave02_v2",
        "definition": {"sde_hypothesis_id": "BULL-VOLATILITY-01"},
    }
    events = adapter(rows, hypothesis, split)
    assert events
    no_trade_reasons = [event.get("reason_code", "") for event in events if event["event_type"] == "NO_TRADE"]
    assert any(reason.startswith("REGIME_WARMUP_INSUFFICIENT") for reason in no_trade_reasons)
    assert any(reason.startswith("REGIME_NOT_MATCHED:") for reason in no_trade_reasons)
    assert all(event["event_time"] < end for event in events)
    assert all(event.get("decision_window_sha256") for event in events)
    assert [event["event_time"] for event in events] == sorted(event["event_time"] for event in events)
