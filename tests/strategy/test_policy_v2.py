from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

from core.risk.decimal_math import ratio_meets_minimum
from forward.strategy_gate_pipeline_v1 import evaluate_risk_evidence
from forward.strategy_policy_v2 import evaluate, POLICY_VERSION

def base(tf, e50, e200, close, rsi, mfi, breakout, side):
    return {'candle_closed':True,'close':close,'ema50':e50,'ema200':e200,'atr14':2.0,'rsi14':rsi,'mfi14':mfi,'vwap20':close-1 if side=='ABOVE' else close+1,'close_vs_ema50':side,'close_vs_vwap20':side,'close_breakout20':breakout}

def test_missing_timeframe_fails_closed():
    d=evaluate({'15m':{},'1h':{}}); assert d.decision=='NO_TRADE' and not d.execution_enabled

def test_unknown_candle_fails_closed():
    f={'15m':base('15m',110,100,120,60,65,'UP','ABOVE'),'1h':base('1h',110,100,120,60,65,'NONE','ABOVE'),'4h':base('4h',110,100,120,60,65,'NONE','ABOVE')}; f['15m']['candle_closed']=False
    assert evaluate(f).decision=='NO_TRADE'

def test_aligned_breakout_can_generate_paper_candidate_only():
    f={'15m':base('15m',110,100,120,60,65,'UP','ABOVE'),'1h':base('1h',110,100,120,60,65,'NONE','ABOVE'),'4h':base('4h',110,100,120,60,65,'NONE','ABOVE')}
    d=evaluate(f); assert d.decision=='LONG' and d.rr>=3 and d.stop_loss<d.entry<d.take_profit
    assert d.execution_enabled is False and d.orders_placed is False and d.policy_version==POLICY_VERSION

def test_conflicting_htf_blocks_signal():
    f={'15m':base('15m',110,100,120,60,65,'UP','ABOVE'),'1h':base('1h',90,100,120,40,35,'NONE','BELOW'),'4h':base('4h',110,100,120,60,65,'NONE','ABOVE')}
    assert evaluate(f).decision=='NO_TRADE'

def test_momentum_failure_blocks_even_with_breakout():
    f={'15m':base('15m',110,100,120,49,65,'UP','ABOVE'),'1h':base('1h',110,100,120,60,65,'NONE','ABOVE'),'4h':base('4h',110,100,120,60,65,'NONE','ABOVE')}
    assert evaluate(f).decision=='NO_TRADE'

def test_invalid_atr_blocks_signal():
    f={'15m':base('15m',110,100,120,60,65,'UP','ABOVE'),'1h':base('1h',110,100,120,60,65,'NONE','ABOVE'),'4h':base('4h',110,100,120,60,65,'NONE','ABOVE')}; f['15m']['atr14']=0
    assert evaluate(f).decision=='NO_TRADE'

def test_risk_fraction_capped():
    f={'15m':base('15m',110,100,120,60,65,'UP','ABOVE'),'1h':base('1h',110,100,120,60,65,'NONE','ABOVE'),'4h':base('4h',110,100,120,60,65,'NONE','ABOVE')}
    assert evaluate(f,risk_fraction=.02).decision=='NO_TRADE'

def test_rejects_non_finite_and_boolean_market_features():
    for bad in (float("inf"), float("-inf"), float("nan"), True, "60"):
        features={'15m':base('15m',110,100,120,60,65,'UP','ABOVE'),'1h':base('1h',110,100,120,60,65,'NONE','ABOVE'),'4h':base('4h',110,100,120,60,65,'NONE','ABOVE')}
        features['15m']['rsi14']=bad
        d=evaluate(features)
        assert d.decision=='NO_TRADE' and d.checks=={'data':'FAIL'}

def test_rejects_out_of_range_indicators_and_nonfinite_rr():
    features={'15m':base('15m',110,100,120,60,65,'UP','ABOVE'),'1h':base('1h',110,100,120,60,65,'NONE','ABOVE'),'4h':base('4h',110,100,120,60,65,'NONE','ABOVE')}
    features['15m']['mfi14']=101
    assert evaluate(features).decision=='NO_TRADE'
    features['15m']['mfi14']=65
    assert evaluate(features,min_rr=float('nan')).decision=='NO_TRADE'
    assert evaluate(features,min_rr=float('inf')).decision=='NO_TRADE'

def test_rejects_boolean_risk_fraction():
    features={'15m':base('15m',110,100,120,60,65,'UP','ABOVE'),'1h':base('1h',110,100,120,60,65,'NONE','ABOVE'),'4h':base('4h',110,100,120,60,65,'NONE','ABOVE')}
    assert evaluate(features,risk_fraction=True).decision=='NO_TRADE'

def test_rejects_oversized_integer_feature_without_raising():
    features={'15m':base('15m',110,100,120,60,65,'UP','ABOVE'),'1h':base('1h',110,100,120,60,65,'NONE','ABOVE'),'4h':base('4h',110,100,120,60,65,'NONE','ABOVE')}
    features['15m']['close']=10**10000
    assert evaluate(features).decision=='NO_TRADE'


def test_strategy_policy_v2_serialized_geometry_passes_strict_risk_gate_for_both_directions():
    observed = datetime(2026, 12, 14, tzinfo=timezone.utc)
    for direction in ("LONG", "SHORT"):
        if direction == "LONG":
            features = {
                "15m": base("15m", 110, 100, 52272.8, 60, 65, "UP", "ABOVE"),
                "1h": base("1h", 110, 100, 52272.8, 60, 65, "NONE", "ABOVE"),
                "4h": base("4h", 110, 100, 52272.8, 60, 65, "NONE", "ABOVE"),
            }
        else:
            features = {
                "15m": base("15m", 90, 100, 52272.8, 35, 40, "DOWN", "BELOW"),
                "1h": base("1h", 90, 100, 52272.8, 35, 40, "NONE", "BELOW"),
                "4h": base("4h", 90, 100, 52272.8, 35, 40, "NONE", "BELOW"),
            }
        features["15m"]["atr14"] = 770.6040891234589
        proposal = evaluate(features)
        assert proposal.decision == direction
        entry = Decimal(str(proposal.entry))
        stop = Decimal(str(proposal.stop_loss))
        target = Decimal(str(proposal.take_profit))
        assert ratio_meets_minimum(abs(target - entry), abs(entry - stop), Decimal("3.0"))
        assert proposal.rr >= 3.0

        risk = evaluate_risk_evidence(
            proposal=SimpleNamespace(
                direction=direction, entry=proposal.entry,
                stop_loss=proposal.stop_loss, take_profit=proposal.take_profit,
            ),
            confirmation=SimpleNamespace(state=f"CONFIRMED_{direction}"),
            observed_at=observed,
        )
        assert risk["geometry_ok"] is True
        assert risk["rr_ok"] is True
        assert risk["risk"].state == "RISK_APPROVED"
        assert all(check.state == "PASS" for check in risk["risk"].checks)


def test_strategy_policy_v2_never_lowers_the_three_r_floor():
    features = {
        "15m": base("15m", 110, 100, 52272.8, 60, 65, "UP", "ABOVE"),
        "1h": base("1h", 110, 100, 52272.8, 60, 65, "NONE", "ABOVE"),
        "4h": base("4h", 110, 100, 52272.8, 60, 65, "NONE", "ABOVE"),
    }
    assert evaluate(features, min_rr=2.999).decision == "NO_TRADE"
