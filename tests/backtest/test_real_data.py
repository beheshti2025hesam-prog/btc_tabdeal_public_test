"""Tests for the execution-free real-data historical pipeline."""
import csv
import tempfile
import unittest
from pathlib import Path
from datetime import timedelta

from core.backtest.real_data import RealDataBacktest


class RealDataBacktestTests(unittest.TestCase):
    def test_runs_from_valid_csv_without_execution(self):
        rows = []
        base_sequence = 1000
        for minute in range(25):
            for trade_index in range(2):
                second = trade_index * 20
                rows.append(
                    {
                        "symbol": "BTC_USDT",
                        "price": str(100 + minute + trade_index * 0.1),
                        "amount": "1",
                        "side": "Buy" if trade_index == 0 else "Sell",
                        "updated": f"2026-09-25T00:{minute:02d}:{second:02d}+00:00",
                        "sequence": str(base_sequence + minute * 2 + trade_index),
                    }
                )

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trades.csv"
            with path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
                writer.writeheader()
                writer.writerows(rows)

            runner = RealDataBacktest(str(path), timeframe_seconds=60, ema_period=20)
            result = runner.run()
            first_entry = runner._last_observations[0].sample.entry_price

        self.assertEqual(first_entry, 120.0)  # minute 20 open, after minute 19 close signal
        self.assertEqual(result.rows_read, 50)
        self.assertEqual(result.rows_valid, 50)
        self.assertEqual(result.rows_invalid, 0)
        self.assertEqual(result.candles, 25)
        self.assertEqual(result.observations, 5)
        self.assertEqual(result.continuity_excluded, 0)
        self.assertEqual(result.backtest.samples, 5)

    def test_excludes_non_contiguous_next_candle_from_measurement(self):
        rows = []
        base_sequence = 2000
        sequence = base_sequence
        for minute in range(25):
            if minute == 20:
                continue
            for trade_index in range(2):
                second = trade_index * 20
                rows.append(
                    {
                        "symbol": "BTC_USDT",
                        "price": str(100 + minute + trade_index * 0.1),
                        "amount": "1",
                        "side": "Buy" if trade_index == 0 else "Sell",
                        "updated": f"2026-09-25T00:{minute:02d}:{second:02d}+00:00",
                        "sequence": str(sequence),
                    }
                )
                sequence += 1

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trades.csv"
            with path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
                writer.writeheader()
                writer.writerows(rows)

            result = RealDataBacktest(str(path), timeframe_seconds=60, ema_period=20).run()

        self.assertEqual(result.candles, 24)
        self.assertGreaterEqual(result.continuity_excluded, 1)
        self.assertEqual(result.backtest.samples, result.observations)


    def test_historical_observations_are_invariant_when_future_trades_are_appended(self):
        def make_rows(minutes, base_sequence=5000):
            rows = []
            for minute in range(minutes):
                for trade_index in range(2):
                    second = trade_index * 20
                    rows.append({
                        "symbol": "BTC_USDT", "price": str(100 + minute + trade_index * 0.1),
                        "amount": "1", "side": "Buy" if trade_index == 0 else "Sell",
                        "updated": f"2026-09-25T00:{minute:02d}:{second:02d}+00:00",
                        "sequence": str(base_sequence + minute * 2 + trade_index),
                    })
            return rows

        def run(rows):
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "trades.csv"
                with path.open("w", newline="", encoding="utf-8") as handle:
                    writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
                    writer.writeheader(); writer.writerows(rows)
                backtest = RealDataBacktest(str(path), timeframe_seconds=60, ema_period=20)
                backtest.run()
                return tuple(backtest._last_observations)

        before = run(make_rows(25))
        after = run(make_rows(27))
        for left, right in zip(before, after[:len(before)]):
            self.assertEqual(left.timestamp, right.timestamp)
            self.assertEqual(left.sample.decision, right.sample.decision)
            self.assertEqual(left.sample.risk, right.sample.risk)
            self.assertEqual(left.sample.entry_price, right.sample.entry_price)
            self.assertEqual(left.sample.exit_price, right.sample.exit_price)
            self.assertEqual(left.sample.outcome_timestamp, right.sample.outcome_timestamp)

    def test_decision_and_outcome_boundaries_are_forward_only(self):
        rows = []
        for minute in range(22):
            for trade_index in range(2):
                second = trade_index * 20
                rows.append({
                    "symbol": "BTC_USDT",
                    "price": str(100 + minute + trade_index * 0.1),
                    "amount": "1",
                    "side": "Buy" if trade_index == 0 else "Sell",
                    "updated": f"2026-09-25T00:{minute:02d}:{second:02d}+00:00",
                    "sequence": str(8000 + minute * 2 + trade_index),
                })
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trades.csv"
            with path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
                writer.writeheader()
                writer.writerows(rows)
            backtest = RealDataBacktest(str(path), timeframe_seconds=60, ema_period=20)
            backtest.run()
            observations = backtest._last_observations

        self.assertTrue(observations)
        for observation in observations:
            self.assertEqual(observation.sample.timestamp, observation.timestamp)
            self.assertEqual(observation.sample.outcome_timestamp, observation.timestamp + timedelta(minutes=1))
            self.assertGreater(observation.sample.outcome_timestamp, observation.timestamp)

    def test_invalid_rows_are_quarantined_from_derivation(self):
        rows = [
            {
                "symbol": "BTC_USDT",
                "price": "100",
                "amount": "1",
                "side": "Buy",
                "updated": "2026-09-25T00:00:00+00:00",
                "sequence": "1",
            },
            {
                "symbol": "BTC_USDT",
                "price": "101",
                "amount": "1",
                "side": "Buy",
                "updated": "",
                "sequence": "2",
            },
        ]

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trades.csv"
            with path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
                writer.writeheader()
                writer.writerows(rows)

            result = RealDataBacktest(str(path), timeframe_seconds=60, ema_period=1).run()

        self.assertEqual(result.rows_read, 2)
        self.assertEqual(result.rows_valid, 1)
        self.assertEqual(result.rows_invalid, 1)

    def test_missing_and_opaque_sequence_values_do_not_break_backtest_ordering(self):
        rows = [
            {
                "symbol": "BTC_USDT",
                "price": "100",
                "amount": "1",
                "side": "Buy",
                "updated": "2026-09-25T00:00:10+00:00",
                "sequence": "",
            },
            {
                "symbol": "BTC_USDT",
                "price": "101",
                "amount": "1",
                "side": "Sell",
                "updated": "2026-09-25T00:00:10+00:00",
                "sequence": "opaque-venue-token",
            },
            {
                "symbol": "BTC_USDT",
                "price": "102",
                "amount": "1",
                "side": "Buy",
                "updated": "2026-09-25T00:01:10+00:00",
                "sequence": "",
            },
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trades.csv"
            with path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
                writer.writeheader()
                writer.writerows(rows)
            result = RealDataBacktest(
                str(path), timeframe_seconds=60, ema_period=1
            ).run()
        self.assertEqual(result.rows_valid, 3)
        self.assertEqual(result.candles, 2)
        self.assertEqual(result.observations, 1)


    def test_runs_oos_walk_forward_on_same_real_data_observations(self):
        rows = []
        base_sequence = 3000
        for minute in range(27):
            for trade_index in range(2):
                second = trade_index * 20
                rows.append(
                    {
                        "symbol": "BTC_USDT",
                        "price": str(100 + minute + trade_index * 0.1),
                        "amount": "1",
                        "side": "Buy" if trade_index == 0 else "Sell",
                        "updated": f"2026-09-25T00:{minute:02d}:{second:02d}+00:00",
                        "sequence": str(base_sequence + minute * 2 + trade_index),
                    }
                )

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trades.csv"
            with path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
                writer.writeheader()
                writer.writerows(rows)

            result = RealDataBacktest(str(path), timeframe_seconds=60, ema_period=20).run_walk_forward(
                train_size=2,
                test_size=1,
                step_size=2,
                embargo_size=1,
            )

        self.assertEqual(len(result.folds), 2)
        self.assertEqual(result.samples, 2)
        for fold in result.folds:
            self.assertLess(fold.train_end, fold.test_start)
            self.assertEqual(fold.train_observations, 2)
            self.assertEqual(fold.test_observations, 1)


if __name__ == "__main__":
    unittest.main()
