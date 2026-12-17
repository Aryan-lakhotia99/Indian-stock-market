"""Unit tests for Mode D Backtester & Monte Carlo Engine."""

import os
import sys
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

from backtest_engine import (
    STRATEGY_PRESETS,
    run_backtest_on_df,
    run_monte_carlo,
    summarize_trades,
)


def _make_trending_ohlcv(n: int = 260) -> pd.DataFrame:
    dates = pd.date_range("2025-01-01", periods=n, freq="B")
    base = 100.0 + np.linspace(0, 60, n) + 3.0 * np.sin(np.linspace(0, 12 * np.pi, n))
    df = pd.DataFrame(
        {
            "Open": base - 0.3,
            "High": base + 1.5,
            "Low": base - 1.5,
            "Close": base,
            "Volume": np.full(n, 100000.0),
        },
        index=dates,
    )
    return df


class BacktestEngineTests(unittest.TestCase):
    def test_zero_lookahead_next_bar_open_fill(self):
        df = _make_trending_ohlcv(260)
        strat = {
            "name": "Test Cross",
            "side": "LONG",
            "entry_rules": [{"left": "EMA_5", "op": "crosses_above", "right": "EMA_15"}],
            "exit_rules": [],
            "stop_loss": {"type": "pct", "value": 3.0},
            "target": {"type": "rr", "value": 2.0},
            "max_hold_bars": 15,
        }
        trades = run_backtest_on_df("TEST.NS", df, strat, cost_pct=0.15)
        self.assertGreater(len(trades), 0)
        # Entry price must match an Open price (next bar after signal), never look-ahead Close
        opens = set(np.round(df["Open"].values, 2))
        for tr in trades:
            self.assertIn(tr["entry_price"], opens)
            self.assertLess(tr["sl_price"], tr["entry_price"])
            self.assertGreater(tr["tp_price"], tr["entry_price"])

    def test_monte_carlo_profitable_vs_losing_distribution(self):
        winning_trades = [{"r_multiple": 2.0, "net_ret_pct": 4.0} for _ in range(15)] + [
            {"r_multiple": -1.0, "net_ret_pct": -2.0} for _ in range(10)
        ]
        mc_win = run_monte_carlo(winning_trades, n_sims=500, seed=7)
        self.assertGreater(mc_win["prob_profit_pct"], 80.0)
        self.assertAlmostEqual(mc_win["prob_profit_pct"] + mc_win["prob_loss_pct"], 100.0, places=1)
        self.assertGreater(mc_win["median_return_pct"], 0.0)

        losing_trades = [{"r_multiple": -1.0, "net_ret_pct": -2.0} for _ in range(18)] + [
            {"r_multiple": 1.0, "net_ret_pct": 2.0} for _ in range(5)
        ]
        mc_loss = run_monte_carlo(losing_trades, n_sims=500, seed=7)
        self.assertLess(mc_loss["prob_profit_pct"], 20.0)
        self.assertLess(mc_loss["median_return_pct"], 0.0)

    def test_summarize_trades_and_presets_exist(self):
        self.assertIn("railway_line", STRATEGY_PRESETS)
        self.assertIn("rsi_trend_dip", STRATEGY_PRESETS)
        self.assertIn("ema_crossover", STRATEGY_PRESETS)
        self.assertIn("orb_vwap", STRATEGY_PRESETS)

        trades = [
            {"r_multiple": 2.5, "net_ret_pct": 5.0},
            {"r_multiple": -1.0, "net_ret_pct": -2.0},
            {"r_multiple": 2.0, "net_ret_pct": 4.0},
        ]
        s = summarize_trades(trades, capital=100000.0, risk_pct=2.0)
        self.assertEqual(s["total_trades"], 3)
        self.assertAlmostEqual(s["win_rate_pct"], 66.7, places=1)
        self.assertGreater(s["profit_factor"], 1.0)
        self.assertGreater(s["net_return_pct"], 0.0)


if __name__ == "__main__":
    unittest.main()
