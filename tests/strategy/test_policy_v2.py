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


from decimal import Decimal


def directional_features(side="LONG"):
    if side == "LONG":
        return {
            "15m": base("15m", 110, 100, 120, 60, 65, "UP", "ABOVE"),
            "1h": base("1h", 110, 100, 120, 60, 65, "NONE", "ABOVE"),
            "4h": base("4h", 110, 100, 120, 60, 65, "NONE", "ABOVE"),
        }
    return {
        "15m": base("15m", 90, 100, 120, 40, 35, "DOWN", "BELOW"),
        "1h": base("1h", 90, 100, 120, 40, 35, "NONE", "BELOW"),
        "4h": base("4h", 90, 100, 120, 40, 35, "NONE", "BELOW"),
    }


def assert_expected_fill_net_rr_at_least_three(decision, side):
    fee = Decimal("0.001")
    slip = Decimal("0.0005")
    entry = Decimal(str(decision.entry))
    stop = Decimal(str(decision.stop_loss))
    target = Decimal(str(decision.take_profit))
    fill = entry * (Decimal(1) + slip if side == "LONG" else Decimal(1) - slip)
    if side == "LONG":
        net_risk = fill - stop + fee * (fill + stop) + slip * stop
        net_reward = target - fill - fee * (fill + target) - slip * target
    else:
        net_risk = stop - fill + fee * (fill + stop) + slip * stop
        net_reward = fill - target - fee * (fill + target) - slip * target
    assert net_reward / net_risk >= Decimal("3")


def test_cost_adjusted_long_target_meets_three_net_r():
    d = evaluate(
        directional_features("LONG"),
        fee_fraction_per_side=0.001,
        slippage_fraction_per_side=0.0005,
    )
    assert d.decision == "LONG"
    assert d.rr > 3.0
    assert d.net_rr_after_assumed_costs >= 3.0
    assert_expected_fill_net_rr_at_least_three(d, "LONG")
    assert d.execution_enabled is False and d.orders_placed is False


def test_cost_adjusted_short_target_meets_three_net_r():
    d = evaluate(
        directional_features("SHORT"),
        fee_fraction_per_side=0.001,
        slippage_fraction_per_side=0.0005,
    )
    assert d.decision == "SHORT"
    assert d.rr > 3.0
    assert d.net_rr_after_assumed_costs >= 3.0
    assert_expected_fill_net_rr_at_least_three(d, "SHORT")
    assert d.execution_enabled is False and d.orders_placed is False


def test_invalid_paper_cost_model_fails_closed():
    d = evaluate(
        directional_features("LONG"),
        fee_fraction_per_side=float("nan"),
        slippage_fraction_per_side=0.0005,
    )
    assert d.decision == "NO_TRADE"
    assert d.reasons == ("PAPER_COST_MODEL_INVALID",)
