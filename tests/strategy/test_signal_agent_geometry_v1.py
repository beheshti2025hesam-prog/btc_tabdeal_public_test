from forward.signal_agent_v1 import RiskGeometryV1, SignalAgentV1


def test_signal_agent_accepts_exact_decimal_three_r_long_and_short():
    assert SignalAgentV1._validate_risk_geometry(
        RiskGeometryV1("50000.00", "49999.99", "50000.03"), "BULLISH"
    ) == ()
    assert SignalAgentV1._validate_risk_geometry(
        RiskGeometryV1("50000.00", "50000.01", "49999.97"), "BEARISH"
    ) == ()


def test_signal_agent_rejects_decimal_ratio_just_below_three():
    assert SignalAgentV1._validate_risk_geometry(
        RiskGeometryV1("50000.00", "49999.99", "50000.029999"), "BULLISH"
    ) == ("RISK_REWARD_BELOW_MINIMUM_3_TO_1",)


def test_signal_agent_rejects_bool_and_non_finite_geometry():
    for bad in (True, float("nan"), float("inf")):
        assert SignalAgentV1._validate_risk_geometry(
            RiskGeometryV1(100.0, bad, 103.0), "BULLISH"
        ) == ("RISK_GEOMETRY_INVALID_NUMBER",)


def test_signal_agent_accepts_float_representation_at_exact_three_r():
    assert SignalAgentV1._validate_risk_geometry(
        RiskGeometryV1(47636.1, 48110.234052802734, 46213.6978415918), "BEARISH"
    ) == ()


def test_signal_agent_rejects_materially_sub_three_r_float_geometry():
    assert SignalAgentV1._validate_risk_geometry(
        RiskGeometryV1(47636.1, 48110.234052802734, 46213.6988415918), "BEARISH"
    ) == ("RISK_REWARD_BELOW_MINIMUM_3_TO_1",)
