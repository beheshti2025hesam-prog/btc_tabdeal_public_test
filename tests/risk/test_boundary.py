"""Capital/risk boundary safety tests."""
import math
import unittest

from core.risk.boundary import RiskDecision, RiskInput, RiskPolicy
from core.strategy.baseline import BaselineDecision


class RiskBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.policy = RiskPolicy()

    def test_valid_signal_is_allowed_as_signal_only(self):
        result = self.policy.evaluate(RiskInput(BaselineDecision.LONG, 10000.0))
        self.assertEqual(result, RiskDecision.ALLOW_SIGNAL)

    def test_no_trade_is_vetoed(self):
        result = self.policy.evaluate(RiskInput(BaselineDecision.NO_TRADE, 10000.0))
        self.assertEqual(result, RiskDecision.VETO)

    def test_drawdown_limit_is_veto(self):
        result = self.policy.evaluate(
            RiskInput(BaselineDecision.LONG, 10000.0, current_drawdown_fraction=0.20)
        )
        self.assertEqual(result, RiskDecision.VETO)

    def test_invalid_equity_is_veto(self):
        result = self.policy.evaluate(RiskInput(BaselineDecision.SHORT, 0.0))
        self.assertEqual(result, RiskDecision.VETO)

    def test_nan_is_veto(self):
        result = self.policy.evaluate(
            RiskInput(BaselineDecision.LONG, math.nan)
        )
        self.assertEqual(result, RiskDecision.VETO)

    def test_missing_or_untyped_risk_input_is_vetoed(self):
        self.assertEqual(self.policy.evaluate(None), RiskDecision.VETO)

    def test_unknown_or_untyped_decisions_are_vetoed(self):
        for decision in (None, "LONG", "SHORT", "ALLOW_SIGNAL", True):
            with self.subTest(decision=decision):
                self.assertEqual(
                    self.policy.evaluate(RiskInput(decision, 10000.0)),
                    RiskDecision.VETO,
                )

    def test_boolean_numeric_risk_inputs_are_vetoed(self):
        invalid = (
            {"equity": True},
            {"risk_fraction": True},
            {"max_drawdown_fraction": True},
            {"current_drawdown_fraction": False},
            {"leverage": True},
        )
        for changes in invalid:
            with self.subTest(changes=changes):
                values = {
                    "decision": BaselineDecision.LONG,
                    "equity": 10000.0,
                    "risk_fraction": 0.01,
                    "max_drawdown_fraction": 0.20,
                    "current_drawdown_fraction": 0.0,
                    "leverage": 1.0,
                }
                values.update(changes)
                self.assertEqual(
                    self.policy.evaluate(RiskInput(**values)),
                    RiskDecision.VETO,
                )

    def test_infinite_and_non_numeric_risk_inputs_are_vetoed(self):
        invalid = (
            {"equity": math.inf},
            {"risk_fraction": -math.inf},
            {"max_drawdown_fraction": "0.2"},
        )
        for changes in invalid:
            with self.subTest(changes=changes):
                values = {
                    "decision": BaselineDecision.LONG,
                    "equity": 10000.0,
                    "risk_fraction": 0.01,
                    "max_drawdown_fraction": 0.20,
                    "current_drawdown_fraction": 0.0,
                    "leverage": 1.0,
                }
                values.update(changes)
                self.assertEqual(
                    self.policy.evaluate(RiskInput(**values)),
                    RiskDecision.VETO,
                )

    def test_leverage_above_one_is_veto(self):
        result = self.policy.evaluate(
            RiskInput(BaselineDecision.LONG, 10000.0, leverage=2.0)
        )
        self.assertEqual(result, RiskDecision.VETO)


if __name__ == "__main__":
    unittest.main()