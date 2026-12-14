"""Tests for the execution-free adapter port contract."""

import unittest
from decimal import Decimal

from core.execution import (
    MarginMode as ExportedMarginMode,
    PositionMode as ExportedPositionMode,
)

from core.execution.contract import (
    ExecutionAction,
    ExecutionMode,
    ExecutionRequest,
    ExecutionResult,
    OrderIntent, OrderSide, OrderType, PositionEffect, PositionSide, PositionMode, MarginMode, TimeInForce,
)


class ExecutionContractTests(unittest.TestCase):
    def test_package_exports_position_and_margin_modes(self):
        self.assertIs(ExportedPositionMode, PositionMode)
        self.assertIs(ExportedMarginMode, MarginMode)

    def test_request_defaults_to_disabled_mode(self):
        request = ExecutionRequest(
            request_id="req-1",
            action=ExecutionAction.ENTER_LONG,
            symbol="BTC_USDT",
            price=100.0,
        )
        self.assertEqual(request.mode, ExecutionMode.DISABLED)

    def test_contract_is_venue_agnostic(self):
        request = ExecutionRequest(
            request_id="req-2",
            action=ExecutionAction.CLOSE_LONG,
            symbol="BTC_USDT",
            price=101.0,
            mode=ExecutionMode.SHADOW,
        )
        self.assertEqual(request.symbol, "BTC_USDT")
        self.assertEqual(request.action, ExecutionAction.CLOSE_LONG)

    def test_universal_order_intent_defaults_to_disabled_and_is_venue_scoped(self):
        intent = OrderIntent(
            request_id="req-10", client_order_id="hes-10", venue="tabdeal",
            product="fapi_futures_margin", symbol="BTC_USDT",
            side=OrderSide.BUY, order_type=OrderType.LIMIT,
            quantity=Decimal("0.01"), price=Decimal("65000.0"),
            position_effect=PositionEffect.OPEN, position_side=PositionSide.LONG,
            risk_decision_id="risk-10", account_snapshot_id="snapshot-10",
            time_in_force=TimeInForce.GTC,
            position_mode=PositionMode.ONE_WAY,
            margin_mode=MarginMode.ISOLATED,
        )
        self.assertEqual(intent.mode, ExecutionMode.DISABLED)
        self.assertEqual(intent.quantity, Decimal("0.01"))
        self.assertEqual(intent.venue, "tabdeal")

    def test_order_intent_rejects_missing_limit_price(self):
        with self.assertRaisesRegex(ValueError, "limit_order_requires_positive_decimal_price"):
            OrderIntent(
                request_id="req-11", client_order_id="hes-11", venue="tabdeal",
                product="fapi_futures_margin", symbol="BTC_USDT",
                side=OrderSide.BUY, order_type=OrderType.LIMIT,
                quantity=Decimal("0.01"), price=None,
                position_effect=PositionEffect.OPEN, position_side=PositionSide.LONG,
                risk_decision_id="risk-11", account_snapshot_id="snapshot-11",
            )

    def test_order_intent_rejects_float_quantity(self):
        with self.assertRaisesRegex(ValueError, "order_quantity_must_be_positive_decimal"):
            OrderIntent(
                request_id="req-12", client_order_id="hes-12", venue="tabdeal",
                product="fapi_futures_margin", symbol="BTC_USDT",
                side=OrderSide.BUY, order_type=OrderType.MARKET,
                quantity=0.01, price=None,
                position_effect=PositionEffect.OPEN, position_side=PositionSide.LONG,
                risk_decision_id="risk-12", account_snapshot_id="snapshot-12",
            )

    def test_conditional_order_requires_trigger_price(self):
        with self.assertRaisesRegex(ValueError, "conditional_order_requires_positive_decimal_trigger_price"):
            OrderIntent(
                request_id="req-13", client_order_id="hes-13", venue="any",
                product="perpetual", symbol="BTC_USDT",
                side=OrderSide.SELL, order_type=OrderType.STOP_MARKET,
                quantity=Decimal("0.01"), price=None, trigger_price=None,
                position_effect=PositionEffect.OPEN, position_side=PositionSide.SHORT,
                risk_decision_id="risk-13", account_snapshot_id="snapshot-13",
            )

    def test_universal_intent_supports_order_families_beyond_tabdeal(self):
        intent = OrderIntent(
            request_id="req-14", client_order_id="hes-14", venue="another-venue",
            product="perpetual", symbol="ETH_USDT",
            side=OrderSide.BUY, order_type=OrderType.STOP_LIMIT,
            quantity=Decimal("0.2"), price=Decimal("2500"),
            trigger_price=Decimal("2495"),
            position_effect=PositionEffect.OPEN, position_side=PositionSide.LONG,
            risk_decision_id="risk-14", account_snapshot_id="snapshot-14",
            time_in_force=TimeInForce.POST_ONLY,
            position_mode=PositionMode.HEDGE, margin_mode=MarginMode.CROSS,
        )
        self.assertEqual(intent.order_type, OrderType.STOP_LIMIT)
        self.assertEqual(intent.time_in_force, TimeInForce.POST_ONLY)

    def test_result_is_explicit(self):
        result = ExecutionResult(
            request_id="req-3",
            accepted=False,
            reason="execution_disabled",
        )
        self.assertFalse(result.accepted)
        self.assertEqual(result.reason, "execution_disabled")


if __name__ == "__main__":
    unittest.main()
