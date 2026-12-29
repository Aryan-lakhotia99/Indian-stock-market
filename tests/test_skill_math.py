"""Unit tests for fundamental scorecard, candlesticks, intraday VWAP/levels, and MF math."""

import os
import sys
import tempfile
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

from datetime import time as dt_time

from common import (
    analyze_tech_smc,
    compute_adx,
    compute_macd,
    detect_candlestick_patterns,
    detect_smc_structure,
    export_report,
    normalize_nse_ticker,
    safe_cagr,
)
from fundamental_scan import compute_scorecard
from intraday_scan import (
    allocate_ranked_setups,
    calculate_nse_mis_charges,
    compute_daily_cpr_and_pivots,
    compute_session_vwap,
    evaluate_intraday_df,
    evaluate_session_clock,
)
from mf_analyzer import calculate_portfolio_overlap, compute_max_drawdown, compute_rolling_returns


class SkillMathTests(unittest.TestCase):
    def test_normalize_ticker(self):
        self.assertEqual(normalize_nse_ticker("tcs"), "TCS.NS")
        self.assertEqual(normalize_nse_ticker("POLYCAB.NS"), "POLYCAB.NS")
        self.assertEqual(normalize_nse_ticker("^NSEI"), "^NSEI")

    def test_safe_cagr(self):
        self.assertAlmostEqual(safe_cagr([100.0, 121.0]), 21.0, places=2)
        self.assertIsNone(safe_cagr([100.0]))
        self.assertIsNone(safe_cagr([-50.0, 100.0]))

    def test_scorecard_non_financial_pass(self):
        metrics = {
            "is_financial": False,
            "sales_cagr": 20.0,
            "sales_1y": 25.0,
            "pat_cagr": 22.0,
            "pat_1y": 30.0,
            "opm_1y": 26.0,
            "opm_avg": 23.0,
            "opm_floor": 10.0,
            "roe_1y": 24.0,
            "roe_avg": 21.0,
            "roce_1y": 30.0,
            "roce_avg": 27.0,
            "de": 0.1,
            "cr": 2.4,
            "int_cov": 50.0,
            "rel_pe": 1.1,
            "roa_1y": 15.0,
            "roa_avg": 13.0,
            "roa_min": 8.0,
            "prom_pct": 55.0,
            "public_pct": 12.0,
            "annual": [
                {"rev_cr": 1000, "pat_cr": 150, "opm": 22, "npm": 15, "ret_cr": 500, "debt_cr": 100, "ocf_cr": 140, "ocf_pct": 14, "ddays": 60, "roce": 25, "roe": 20},
                {"rev_cr": 1500, "pat_cr": 240, "opm": 26, "npm": 16, "ret_cr": 800, "debt_cr": 50, "ocf_cr": 250, "ocf_pct": 16.7, "ddays": 50, "roce": 30, "roe": 24},
            ],
            "quarterly": [
                {"rev_cr": 300, "opm": 24}, {"rev_cr": 320, "opm": 24},
                {"rev_cr": 340, "opm": 25}, {"rev_cr": 360, "opm": 25},
                {"rev_cr": 410, "opm": 26},
            ],
        }
        res = compute_scorecard(metrics)
        self.assertTrue(res["stage1_pass"])
        self.assertEqual(res["stage1_score"], 10.0)
        self.assertGreaterEqual(res["stage2_score"], 9.5)
        self.assertGreaterEqual(res["total_score"], 19.5)

    def test_intraday_session_clock_gates(self):
        obs = evaluate_session_clock(dt_time(9, 20))
        self.assertEqual(obs["phase"], "OBSERVATION_AND_MAPPING")
        self.assertFalse(obs["entries_allowed"])

        w1 = evaluate_session_clock(dt_time(10, 0))
        self.assertEqual(w1["phase"], "WINDOW_1_MORNING_PRIME")
        self.assertTrue(w1["entries_allowed"])
        self.assertTrue(w1["breakouts_allowed"])

        chop = evaluate_session_clock(dt_time(12, 0))
        self.assertEqual(chop["phase"], "MIDDAY_CHOP_BLACKOUT")
        self.assertFalse(chop["entries_allowed"])
        self.assertFalse(chop["breakouts_allowed"])

        w2 = evaluate_session_clock(dt_time(13, 45))
        self.assertEqual(w2["phase"], "WINDOW_2_AFTERNOON_MOMENTUM")
        self.assertTrue(w2["entries_allowed"])

        mgmt = evaluate_session_clock(dt_time(14, 45))
        self.assertEqual(mgmt["phase"], "MANAGEMENT_ONLY")
        self.assertFalse(mgmt["entries_allowed"])

        sq = evaluate_session_clock(dt_time(15, 8))
        self.assertEqual(sq["phase"], "HARD_SQUARE_OFF")
        self.assertFalse(sq["entries_allowed"])
        self.assertTrue(sq["square_off_now"])

    def test_intraday_8layer_confluence_and_hard_vetoes(self):
        # Build prior-day + current-day 5m data with clean pullback-to-EMA9/VWAP (healthy RSI reset) & expansion
        d_prev = pd.date_range("2026-12-17 09:15", periods=75, freq="5min", tz="Asia/Kolkata")
        d_curr = pd.date_range("2026-12-18 09:15", periods=16, freq="5min", tz="Asia/Kolkata")
        dates = d_prev.append(d_curr)

        n_prev = len(d_prev)
        prev_c = 500.0 + 1.2 * np.sin(np.linspace(0, 6 * np.pi, n_prev))
        prev_c[-10:] = np.linspace(499.0, 500.0, 10)
        # Morning advance to 505, multi-bar pullback cooling RSI to ~55 near VWAP/EMA9, then controlled expansion close 504.4
        curr_c = np.array([
            501.0, 502.5, 504.2, 505.0, 504.6, 504.1, 503.6, 503.0,
            502.5, 502.1, 501.8, 501.9, 502.2, 502.6, 503.0, 504.4,
        ])
        closes = np.concatenate([prev_c, curr_c])
        curr_o = np.array([
            500.1, 501.0, 502.5, 504.2, 505.0, 504.6, 504.1, 503.6,
            503.0, 502.5, 502.1, 501.8, 501.9, 502.2, 502.6, 503.1,
        ])
        opens = np.concatenate([prev_c - 0.15, curr_o])
        highs = np.maximum(opens, closes) + 0.35
        lows = np.minimum(opens, closes) - 0.35
        # Keep 09:15 opening bar vol=0 to verify ORB isn't accidentally dropped, and dip low to ~EMA9/VWAP before surge
        vols = np.full(len(dates), 25000.0)
        vols[n_prev] = 0.0
        vols[n_prev + 4 : n_prev + 15] = 14000.0  # contracting pullback volume
        vols[-1] = 85000.0                         # RVOL expansion trigger bar
        lows[n_prev] = 499.0                       # 09:15 true ORB low
        highs[-1] = 504.45                         # strong CLV near high (controlled z_vwap <= 1.5)

        df = pd.DataFrame({"Open": opens, "High": highs, "Low": lows, "Close": closes, "Volume": vols}, index=dates)

        # Prior daily history with narrow CPR (<0.3%), cleared PDH (502.5) & open runway to R2 (509.5)
        d_idx = pd.date_range("2026-11-25", periods=16, freq="B", tz="Asia/Kolkata")
        daily_df = pd.DataFrame({
            "Open": np.full(16, 490.0),
            "High": np.full(16, 502.5),
            "Low": np.full(16, 488.5),
            "Close": np.full(16, 495.5),
            "Volume": np.full(16, 1500000.0),
        }, index=d_idx)

        nifty_ctx = {
            "symbol": "^NSEI", "bias": "LONG", "regime": "BULLISH",
            "day_chg_pct": 0.25, "recent_returns": [-0.001, -0.0008, 0.001, 0.0012],
        }
        clock_ctx = evaluate_session_clock(dt_time(10, 30))

        vwap = compute_session_vwap(df)
        self.assertGreater(float(vwap.iloc[-1]), 500.0)
        cpr = compute_daily_cpr_and_pivots(502.5, 488.5, 495.5)
        self.assertLess(cpr["cpr_width_pct"], 0.3)

        res = evaluate_intraday_df(
            "TEST.NS", df, capital=100000.0, risk_pct=1.0,
            daily_df=daily_df, nifty_ctx=nifty_ctx, sector_ctx=nifty_ctx, clock_ctx=clock_ctx,
            min_score=80.0,
        )
        self.assertIsNotNone(res)
        self.assertEqual(res["orb_low"], 499.0)  # Verify 09:15 bar preserved!
        self.assertGreaterEqual(res["score"], 80.0)
        self.assertTrue(res["qualified"])
        self.assertEqual(res["bias"], "LONG")
        self.assertGreaterEqual(len(res["precision_triggers"]), 2)
        self.assertGreater(res["target_1"], res["entry"])
        self.assertGreater(res["be_trigger_1r"], res["entry"])
        self.assertGreater(res["entry"], res["stop_loss"])
        self.assertGreater(res["suggested_qty"], 0)
        self.assertGreater(res["est_charges_rs"], 0.0)

        # Daily ATR exhaustion veto (> 65%)
        tiny_atr_daily = daily_df.copy()
        tiny_atr_daily["High"] = tiny_atr_daily["Open"] + 2.0
        tiny_atr_daily["Low"] = tiny_atr_daily["Open"]
        res_exhausted = evaluate_intraday_df(
            "EXH.NS", df, daily_df=tiny_atr_daily, nifty_ctx=nifty_ctx, clock_ctx=clock_ctx,
        )
        self.assertFalse(res_exhausted["qualified"])
        self.assertTrue(any("exhausted" in v.lower() for v in res_exhausted["vetoes"]))

        # Illiquid turnover / penny stock gate
        low_liq = df.copy()
        low_liq["Volume"] = 100.0
        self.assertIsNone(evaluate_intraday_df("ILLIQ.NS", low_liq, min_price=50.0, min_turnover_cr=2.0))
        self.assertIsNone(evaluate_intraday_df("PENNY.NS", df, min_price=600.0, min_turnover_cr=2.0))

    def test_intraday_rank_allocation_sector_guard_and_mis_charges(self):
        mock = [
            {"ticker": "A.NS", "sector": "Financial Services", "qualified": True, "score": 82.0, "rs_vs_nifty": 1.0, "turnover_cr": 50.0},
            {"ticker": "B.NS", "sector": "Financial Services", "qualified": True, "score": 94.0, "rs_vs_nifty": 2.5, "turnover_cr": 120.0},
            {"ticker": "C.NS", "sector": "Financial Services", "qualified": True, "score": 88.0, "rs_vs_nifty": 1.8, "turnover_cr": 80.0},
            {"ticker": "D.NS", "sector": "Healthcare", "qualified": True, "score": 91.0, "rs_vs_nifty": 2.1, "turnover_cr": 90.0},
            {"ticker": "E.NS", "sector": "Metals", "qualified": False, "score": 65.0, "rs_vs_nifty": 0.4, "turnover_cr": 30.0},
        ]
        # Dynamic max_trades=0 returns all qualifying sorted rank-first, capped at 2 per sector
        selected, skipped = allocate_ranked_setups(mock, max_trades=0, max_per_sector=2)
        self.assertEqual([s["ticker"] for s in selected], ["B.NS", "D.NS", "C.NS"])
        self.assertEqual([s["ticker"] for s in skipped], ["A.NS"])

        # Dynamic max_trades=2 respects user capacity request
        top2, _ = allocate_ranked_setups(mock, max_trades=2, max_per_sector=2)
        self.assertEqual([s["ticker"] for s in top2], ["B.NS", "D.NS"])

        # Realistic NSE MIS cost math: 0.03%-capped vs flat Rs 20/order
        ch_pct = calculate_nse_mis_charges(1000.0, 1020.0, 10, "LONG", flat_brokerage=0.0)
        ch_flat = calculate_nse_mis_charges(1000.0, 1020.0, 10, "LONG", flat_brokerage=20.0)
        self.assertGreater(ch_pct, 5.0)
        self.assertGreater(ch_flat, ch_pct + 30.0)

    def test_mf_overlap_and_rolling_returns(self):
        holdings = {
            "Fund X": {"HDFC Bank Ltd.": 8.0, "ICICI Bank Ltd": 6.0, "TCS Ltd": 5.0},
            "Fund Y": {"HDFCBANK": 7.0, "ICICI BANK LIMITED": 4.0, "Infosys Ltd": 6.0},
        }
        res = calculate_portfolio_overlap(holdings)
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["overlap_pct"], 11.0)
        self.assertEqual(res[0]["common_stock_count"], 2)
        self.assertIn("HIGH DIVERSIFICATION", res[0]["verdict"])

        idx = pd.date_range("2020-01-01", periods=1500, freq="D")
        nav = pd.Series(100.0 * (1.0004 ** np.arange(1500)), index=idx)
        roll_1y = compute_rolling_returns(nav, 1)
        self.assertFalse(roll_1y.empty)
        self.assertLess(abs(float(roll_1y.mean()) - 15.72), 0.5)
        self.assertEqual(compute_max_drawdown(nav), 0.0)

    def test_export_report_md_and_csv(self):
        rows = [{"Ticker": "LUPIN.NS", "Score": 18.5, "MoS_pct": 42.0}]
        with tempfile.TemporaryDirectory() as tmp:
            md_path = os.path.join(tmp, "out.md")
            csv_path = os.path.join(tmp, "out.csv")
            export_report(md_path, "Sample Report", rows, ["Note 1"])
            export_report(csv_path, "Sample Report", rows)
            with open(md_path, "r", encoding="utf-8") as fh:
                md_text = fh.read()
            with open(csv_path, "r", encoding="utf-8") as fh:
                csv_text = fh.read()
            self.assertIn("# Sample Report", md_text)
            self.assertIn("LUPIN.NS", md_text)
            self.assertIn("Ticker,Score,MoS_pct", csv_text)

    def test_adx_macd_and_smc_analysis(self):
        idx = pd.date_range("2026-06-01", periods=90, freq="B")
        base = np.linspace(100.0, 145.0, 90)
        # Inject a clean pullback + bullish rebound around bar 85-89
        base[82:86] = [142.0, 139.0, 138.0, 141.0]
        base[86:90] = [143.0, 146.0, 149.0, 152.0]
        df = pd.DataFrame({
            "Open": base - 0.8,
            "High": base + 1.5,
            "Low": base - 1.5,
            "Close": base,
            "Volume": np.full(90, 500000.0),
        }, index=idx)

        adx, pdi, ndi = compute_adx(df, 14)
        self.assertGreater(float(adx.iloc[-1]), 20.0)
        self.assertGreater(float(pdi.iloc[-1]), float(ndi.iloc[-1]))

        _, _, hist = compute_macd(df["Close"])
        self.assertGreater(float(hist.iloc[-1]), 0.0)

        smc = detect_smc_structure(df)
        self.assertEqual(smc["structure_bias"], "BULLISH")
        self.assertIsNotNone(smc["bos_level"])

        res = analyze_tech_smc(df, ltp=152.0, capital=100000.0, risk_pct=2.0)
        self.assertGreaterEqual(res["tech_score"], 6.0)
        self.assertGreater(res["target_1_3rr"], res["entry"])
        self.assertGreater(res["entry"], res["stop_loss"])
        self.assertGreater(res["qty"], 0)

    def test_swing_buy_guardrails_block_chop_below_200dma_and_falling_obv(self):
        idx = pd.date_range("2026-06-01", periods=90, freq="B")
        # 1) Falling OBV: uptrend in price but zero/negative volume on up days, high volume on a tiny dip
        base = np.linspace(100.0, 145.0, 90)
        vols = np.full(90, 100000.0)
        base[85] = base[84] - 0.5
        vols[85] = 5000000.0
        df_obv = pd.DataFrame({
            "Open": base - 0.5,
            "High": base + 1.0,
            "Low": base - 1.0,
            "Close": base,
            "Volume": vols,
        }, index=idx)
        res_obv = analyze_tech_smc(df_obv, ltp=float(base[-1]), capital=100000.0, risk_pct=2.0)
        self.assertFalse(res_obv["obv_rising"])
        self.assertNotEqual(res_obv["action"], "BUY")

        # 2) Below 200 DMA: price dropped below long-term average
        res_below = analyze_tech_smc(df_obv, ltp=80.0, capital=100000.0, risk_pct=2.0)
        self.assertNotEqual(res_below["action"], "BUY")

        # 3) Sideways chop (ADX < 20)
        chop = 100.0 + np.sin(np.linspace(0, 12 * np.pi, 90)) * 2.0
        df_chop = pd.DataFrame({
            "Open": chop - 0.3,
            "High": chop + 0.8,
            "Low": chop - 0.8,
            "Close": chop,
            "Volume": np.full(90, 500000.0),
        }, index=idx)
        res_chop = analyze_tech_smc(df_chop, ltp=float(chop[-1]), capital=100000.0, risk_pct=2.0)
        self.assertLess(res_chop["adx"], 20.0)
        self.assertNotEqual(res_chop["action"], "BUY")

    def test_financial_bank_stage1_can_pass_and_forensic_gates(self):
        from fundamental_scan import compute_forensic_scores

        bank_sc = compute_scorecard({
            "is_financial": True,
            "sales_cagr": 16.0,
            "sales_1y": 18.0,
            "pat_cagr": 17.0,
            "pat_1y": 20.0,
            "roe_1y": 16.5,
            "roe_avg": 15.0,
            "rel_pe": 0.9,
            "roa_1y": 1.8,
            "roa_avg": 1.6,
            "roa_min": 0.8,
            "annual": [{"rev_cr": 100, "pat_cr": 20, "npm": 20, "ret_cr": 50, "roe": 15, "ddays": None, "ocf_cr": None, "ocf_pct": None, "opm": None, "roce": None}],
            "quarterly": [],
        })
        self.assertTrue(bank_sc["stage1_pass"])
        self.assertGreater(bank_sc["stage1_score"], 5.5)

        weak_cc = compute_forensic_scores([
            {"rev_cr": 100, "pat_cr": 20, "ocf_cr": -5, "assets_cr": 100, "liab_cr": 80, "ca_cr": 20, "cl_cr": 40, "ret_cr": 5, "ebit_cr": 5, "eq_cr": 20}
        ])
        self.assertTrue(weak_cc["forensic_veto"])

    def test_quant_backtest_split_exit_and_bootstrap(self):
        from quant_backtest import (
            block_bootstrap_max_dd,
            compute_deflated_sharpe,
            compute_indian_equity_charges,
            purged_walk_forward_splits,
            simulate_split_exit_trade,
        )

        idx = pd.date_range("2026-12-01 09:30", periods=10, freq="5min")
        bars = pd.DataFrame({
            "Open": [100, 102, 104, 106, 105, 103, 100, 100, 100, 100],
            "High": [102, 104, 106, 107, 105, 103, 101, 101, 101, 101],
            "Low": [100, 101, 103, 104, 102, 99.5, 99, 99, 99, 99],
            "Close": [102, 103, 105, 105, 102, 100, 100, 100, 100, 100],
            "Volume": [1000] * 10,
        }, index=idx)
        res = simulate_split_exit_trade(entry=100.0, sl=98.0, qty=10, direction=1, bars=bars, partial_rr=1.5, mode="MIS")
        # 5 shares hit +1.5R (103.0 -> +15), 5 shares stop at BE (100.0 -> 0) => gross ~ +15
        self.assertTrue(res["scaled"])
        self.assertAlmostEqual(res["gross_pnl"], 15.0, places=1)
        self.assertGreater(compute_indian_equity_charges(1000.0, 1015.0, "MIS"), 0.0)
        self.assertGreater(len(purged_walk_forward_splits(300, 180, 45, 5)), 1)
        self.assertGreater(compute_deflated_sharpe(2.0, 100, 5), 0.5)
        dd = block_bootstrap_max_dd([100, -50, 80, -40, 60, -30], n_paths=200, block_size=2)
        self.assertLessEqual(dd["p95_max_dd"], dd["p50_max_dd"])

    def test_mf_overlap_canonical_aliases_and_score(self):
        from mf_analyzer import compute_mf_score

        res = calculate_portfolio_overlap({
            "Fund A": {"SBIN": 6.0, "LT": 5.0},
            "Fund B": {"State Bank of India Ltd": 4.0, "Larsen & Toubro Limited": 3.0},
        })
        self.assertEqual(res[0]["common_stock_count"], 2)
        self.assertEqual(res[0]["overlap_pct"], 7.0)
        sc = compute_mf_score({"rolling_3y_beat_pct": 90, "rolling_1y_beat_pct": 80, "alpha": 3.5, "info_ratio_3y": 0.6, "sortino": 1.8, "down_capture_pct": 75, "history_years": 8})
        self.assertGreater(sc, 16.0)

    def test_ipo_anchor_fuzzy_scoring_and_econometric_verdict(self):
        ipo_scripts = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "ipo_analyzer", "scripts"))
        if ipo_scripts not in sys.path:
            sys.path.insert(0, ipo_scripts)
        from parse_anchor import score_anchor_rows
        from score_ipo import score_ipo

        anc = score_anchor_rows([
            {"name": "HDFC Mutual Fund - HDFC Mid-Cap Opportunities Fund", "amount_cr": 60.0},
            {"name": "Random Offshore VCC Fund", "amount_cr": 40.0},
        ])
        self.assertEqual(anc["tier_1_pct"], 60.0)
        self.assertEqual(anc["confidence"], "HIGH")

        verdict = score_ipo({
            "ipo_type": "Mainboard",
            "ofs_pct": 15.0,
            "val_discount_pct": 18.0,
            "financials": {"rev_cagr_pct": 25.0, "pat_margin_pct": 14.0, "ocf_to_pat": 1.1},
            "anchor_score": anc,
            "subscription": {"qib_x": 45.0},
        })
        self.assertEqual(verdict["verdict"], "APPLY")
        self.assertGreaterEqual(verdict["score_100"], 70.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
