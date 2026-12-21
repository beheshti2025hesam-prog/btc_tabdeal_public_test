from dataclasses import dataclass
from datetime import datetime, timezone
from math import sin
from types import SimpleNamespace

import pytest

import forward.mother_family_evaluation_adapter_v1 as adapter
from forward.indicator_strategy_family_v1 import IndicatorCandidate
from forward.range_strategy_engine_v2 import CostModel
from forward.mother_family_result_contract_v1 import validate_family_result


OBSERVED = datetime.fromtimestamp(2_000_000_000, tz=timezone.utc)


def _rows(timeframe, count=240):
    seconds = adapter.TIMEFRAME_SECONDS[timeframe]
    first = int(OBSERVED.timestamp()) - count * seconds
    out = []
    previous = 100.0
    for i in range(count):
        close = 100.0 + 5.0 * sin(i * 0.25)
        op = previous
        high = max(op, close) + 0.8
        low = min(op, close) - 0.8
        opened = first + i * seconds
        out.append({
            "open_time": opened, "close_time": opened + seconds,
            "open": op, "high": high, "low": low, "close": close,
            "volume": 10.0, "quote_volume": close * 10.0, "closed": True,
        })
        previous = close
    return out


def _data():
    return {
        "source": adapter.CANONICAL_SOURCE,
        "symbol": adapter.CANONICAL_SYMBOL,
        "timeframes": {tf: _rows(tf) for tf in ("15m", "1h", "4h")},
    }


def _evaluate(data=None, structure=None, cost=None):
    return adapter.evaluate_mother_family_results(
        data=data or _data(), observed_at=OBSERVED,
        structure=structure or {"status": "OBSERVED", "regime": "RANGE",
                                "events": ["RANGE_CLASSIFIED"]},
        cost_model=cost or CostModel("TABDEAL_FAPI_PROVISIONAL_30BP_UNVERIFIED", 0.003, False),
    )


def test_one_batch_emits_distinct_trend_indicator_and_range_results_on_same_manifest():
    result = _evaluate()
    assert result["family_result_count"] == 4
    rows = result["family_results"]
    assert {row["variant_id"] for row in rows} == {
        "mtf_confirmed_breakout", "trend_confirmation", "momentum_breakout",
        "HES_RANGE_BOUNDARY_SWEEP_RECLAIM_V2",
    }
    trend = next(row for row in rows if row["variant_id"] == "mtf_confirmed_breakout")
    assert trend["family_id"] == adapter.TREND_BREAKOUT_V2.family_id
    assert trend["engine_id"] == "strategy_policy_v2"
    assert trend["engine_version"] == adapter.TREND_POLICY_VERSION
    assert trend["evidence"]["candidate_generation_authorized"] is False
    assert len({row["input_manifest_sha256"] for row in rows}) == 1
    assert all(validate_family_result(row) == (True, None) for row in rows)
    assert result["mother_arbitration_required"] is True
    assert result["confirmation_required"] is True
    assert result["risk_gate_required"] is True
    assert result["execution_enabled"] is False
    assert result["orders_placed"] is False


def test_range_v2_is_evaluated_directly_without_observer_payload(monkeypatch):
    original = adapter.evaluate_range_strategy
    captured = {}

    def observe_call(**kwargs):
        captured["bars_15m"] = kwargs["bars_15m"]
        captured["bars_1h"] = kwargs["bars_1h"]
        captured["bars_4h"] = kwargs["bars_4h"]
        captured["cost_model"] = kwargs["cost_model"]
        return original(**kwargs)

    monkeypatch.setattr(adapter, "evaluate_range_strategy", observe_call)
    result = _evaluate()
    range_row = next(row for row in result["family_results"]
                     if row["family_id"] == "range_mean_reversion")
    assert len(captured["bars_15m"]) == 240
    assert len(captured["bars_1h"]) == 240
    assert len(captured["bars_4h"]) == 240
    assert captured["cost_model"].verified is False
    assert range_row["evidence"]["range_engine_output"]["family_version"] == adapter.RANGE_FAMILY_VERSION
    assert "observer" not in range_row["evidence"]


def test_indicator_candidate_keeps_engine_and_parent_policy_identity(monkeypatch):
    class Snapshot:
        def __init__(self, timeframe, label):
            self.timeframe = timeframe
            self.regime = SimpleNamespace(label=label)
            self.engine_version = "snapshot-test-v1"
            self.as_of = int(OBSERVED.timestamp()) - 900
            self.candle_count = 240
            self.data_status = "CLOSED_BARS_ONLY"

    labels = {"15m": "BULLISH", "1h": "BULLISH", "4h": "BULLISH"}
    monkeypatch.setattr(
        adapter, "build_snapshot",
        lambda rows, *, timeframe, **kwargs: Snapshot(timeframe, labels[timeframe]),
    )
    candidate = IndicatorCandidate(
        family_id="indicator_strategy",
        family_version="hes-indicator-strategy-family-v1.0.0",
        variant_id="trend_confirmation",
        direction="LONG", regime="BULLISH",
        observed_at=int(OBSERVED.timestamp()) - 900,
        stop_distance=10.0, target_distance=30.0,
        reason_codes=("HTF_ALIGNMENT", "EMA_STACK"),
        feature_snapshot={"adx_14": 24.0, "rsi_14": 60.0},
    )
    monkeypatch.setattr(adapter, "evaluate_indicator_family", lambda *args, **kwargs: [candidate])
    data = _data()
    result = _evaluate(data=data, structure={"status": "OBSERVED", "regime": "UPTREND",
                                             "events": ["BOS_BULLISH"]})
    row = next(item for item in result["family_results"]
               if item["variant_id"] == "trend_confirmation")
    assert row["state"] == "CANDIDATE"
    assert row["family_id"] == "indicator_strategy"
    assert row["engine_id"] == "indicator_strategy"
    assert row["parent_family_id"] == "trend_breakout"
    entry = data["timeframes"]["15m"][-1]["close"]
    assert row["geometry"] == pytest.approx({
        "entry": entry, "stop_loss": entry - 10.0, "take_profit": entry + 30.0, "rr": 3.0,
    })
    assert row["mother_decision_authority"] is False
    assert row["confirmation_approved"] is False
    assert row["risk_approved"] is False
    assert row["execution_enabled"] is False


@pytest.mark.parametrize("mutate,reason", [
    (lambda data: data["timeframes"]["15m"].__delitem__(slice(219, None)), "INSUFFICIENT"),
    (lambda data: data["timeframes"]["15m"][20].update(
        open_time=data["timeframes"]["15m"][20]["open_time"] + 1,
        close_time=data["timeframes"]["15m"][20]["close_time"] + 1), "GAP_OR_DUPLICATE"),
    (lambda data: data["timeframes"]["15m"][-1].update(closed=False), "CLOSED_CANDLES_REQUIRED"),
])
def test_bad_market_snapshot_fails_closed_before_family_evaluation(mutate, reason):
    data = _data()
    mutate(data)
    with pytest.raises(ValueError, match=reason):
        _evaluate(data=data)


def test_noncanonical_market_identity_is_rejected():
    data = _data()
    data["symbol"] = "ETH_USDT"
    with pytest.raises(ValueError, match="CANONICAL_SCOPE"):
        _evaluate(data=data)


def test_legacy_indicator_range_is_explicitly_excluded():
    result = _evaluate()
    assert result["excluded_legacy_variants"]["indicator_strategy.range_mean_reversion"] == (
        "NOT_PROMOTED; distinct from Range v2"
    )



def test_trend_breakout_engine_emits_its_own_candidate_without_indicator_relabeling(monkeypatch):
    class Snapshot:
        def __init__(self, timeframe, label):
            self.timeframe = timeframe
            self.regime = SimpleNamespace(label=label)
            self.engine_version = "snapshot-test-v1"
            self.as_of = int(OBSERVED.timestamp()) - 900
            self.candle_count = 240
            self.data_status = "CLOSED_BARS_ONLY"

    class TrendProposal:
        decision = "LONG"
        direction = "LONG"
        entry = 100.0
        stop_loss = 90.0
        take_profit = 130.0
        rr = 3.0
        reasons = ("ALL_POLICY_GATES_PASSED",)
        checks = {"htf_trend": "PASS", "closed_breakout": "PASS",
                  "price_location": "PASS", "momentum_flow": "PASS"}

        def as_dict(self):
            return {"decision": self.decision, "direction": self.direction,
                    "entry": self.entry, "stop_loss": self.stop_loss,
                    "take_profit": self.take_profit, "rr": self.rr,
                    "reasons": list(self.reasons), "checks": dict(self.checks)}

    labels = {"15m": "BULLISH", "1h": "BULLISH", "4h": "BULLISH"}
    monkeypatch.setattr(
        adapter, "build_snapshot",
        lambda rows, *, timeframe, **kwargs: Snapshot(timeframe, labels[timeframe]),
    )
    monkeypatch.setattr(
        adapter, "build_trend_policy_snapshot",
        lambda timeframe, rows: {"timeframe": timeframe, "candle_closed": True},
    )
    monkeypatch.setattr(adapter, "evaluate_trend_policy", lambda features: TrendProposal())
    monkeypatch.setattr(adapter, "evaluate_indicator_family", lambda *args, **kwargs: [])
    result = _evaluate(structure={"status": "OBSERVED", "regime": "UPTREND",
                                  "events": ["BOS_BULLISH"]})
    row = next(item for item in result["family_results"]
               if item["variant_id"] == "mtf_confirmed_breakout")
    assert row["state"] == "CANDIDATE"
    assert row["family_id"] == adapter.TREND_BREAKOUT_V2.family_id
    assert row["engine_id"] == "strategy_policy_v2"
    assert row["parent_family_id"] == adapter.TREND_BREAKOUT_V2.family_id
    assert row["evidence"]["candidate_generation_authorized"] is False
    assert row["geometry"] == {"entry": 100.0, "stop_loss": 90.0,
                               "take_profit": 130.0, "rr": 3.0}

def test_indicator_candidate_survives_when_trend_router_is_ineligible(monkeypatch):
    class Route:
        family_id = "range_mean_reversion"
        family_version = "range-family-v1"

        def as_dict(self):
            return {"family_id": self.family_id, "family_version": self.family_version}

    class TrendProposal:
        decision = "NO_TRADE"
        direction = "NONE"
        reasons = ("TREND_POLICY_NO_CANDIDATE",)
        checks = {"closed_breakout": "FAIL"}

        def as_dict(self):
            return {"decision": self.decision, "direction": self.direction,
                    "reasons": list(self.reasons), "checks": dict(self.checks)}

    candidate = SimpleNamespace(
        variant_id="trend_confirmation",
        direction="LONG",
        stop_distance=1.0,
        target_distance=3.0,
        reason_codes=("INDICATOR_VARIANT_PREDICATES_PASSED",),
        observed_at=int(OBSERVED.timestamp()),
        feature_snapshot={"test": "independent-candidate"},
        research_only=True,
        candidate_generation_authorized=False,
    )
    monkeypatch.setattr(adapter, "route_strategy_family", lambda **kwargs: Route())
    monkeypatch.setattr(adapter, "evaluate_indicator_family", lambda *args, **kwargs: [candidate])
    monkeypatch.setattr(adapter, "build_trend_policy_snapshot", lambda timeframe, rows: {
        "timeframe": timeframe, "candle_closed": True,
    })
    monkeypatch.setattr(adapter, "evaluate_trend_policy", lambda features: TrendProposal())

    result = _evaluate()
    indicator = next(
        row for row in result["family_results"]
        if row["variant_id"] == "trend_confirmation"
    )

    assert indicator["state"] == "CANDIDATE"
    assert indicator["direction"] == "LONG"
    assert indicator["evidence"]["engine_emitted_candidate"] is True
    assert "candidate_rejected_by_route" not in indicator["evidence"]
    assert indicator["evidence"]["candidate_generation_authorized"] is False
    assert indicator["evidence"]["research_only"] is True

