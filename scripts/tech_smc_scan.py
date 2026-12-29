"""Unified Fundamental + Classical Technical + SMC Scanner with Free Live NSE Hybrid."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
from typing import Any

import yfinance as yf

from common import (
    analyze_tech_smc,
    detect_smc_structure,
    export_report,
    fetch_nse_constituents,
    fetch_nse_live_quote,
    normalize_nse_ticker,
)
from fundamental_scan import analyze_stock


def _evaluate_unified(
    ticker_or_meta: str | dict[str, str],
    capital: float = 100000.0,
    risk_pct: float = 2.0,
    overrides: dict[str, Any] | None = None,
    fetch_live: bool = False,
) -> dict[str, Any] | None:
    """Evaluate a stock across Fundamentals (/20), Classical/SMC (/10), and optional Live NSE LTP."""
    if isinstance(ticker_or_meta, dict):
        ticker = ticker_or_meta["ticker"]
        nse_ind = ticker_or_meta.get("industry", "Other")
    else:
        ticker = ticker_or_meta
        nse_ind = "Other"

    ov = overrides or {}
    fund = analyze_stock(
        ticker,
        nse_industry=nse_ind,
        ind_pe_override=ov.get("ind_pe"),
        sales_5y_override=ov.get("sales_5y"),
        pat_5y_override=ov.get("pat_5y"),
        prom_pct_override=ov.get("prom_pct"),
        public_pct_override=ov.get("public_pct"),
    )
    if not fund:
        return None

    sym = fund["ticker"]
    try:
        t = yf.Ticker(sym)
        daily_df = t.history(period="1y", interval="1d", auto_adjust=True)
        weekly_df = t.history(period="2y", interval="1wk", auto_adjust=True)
        if daily_df is None or len(daily_df) < 30:
            return None
    except Exception:
        return None

    live_quote = fetch_nse_live_quote(sym) if fetch_live else None
    fast_ltp = None
    if not live_quote:
        try:
            fast_ltp = t.fast_info.get("lastPrice")
        except Exception:
            fast_ltp = None
    ltp = live_quote["ltp"] if live_quote and live_quote.get("ltp") else (round(float(fast_ltp), 2) if fast_ltp else fund["cmp"])

    tech = analyze_tech_smc(daily_df, weekly_df, ltp=ltp, capital=capital, risk_pct=risk_pct)

    m15_bias = "N/A"
    m30_bias = "N/A"
    if fetch_live:
        try:
            m30_df = t.history(period="15d", interval="30m", auto_adjust=True)
            if m30_df is not None and len(m30_df) >= 20:
                m30_smc = detect_smc_structure(m30_df)
                m30_bias = f"{m30_smc['structure_bias']} (IDM {'Swept' if m30_smc['idm_swept'] else 'Pending'})"
        except Exception:
            pass
        try:
            m15_df = t.history(period="5d", interval="15m", auto_adjust=True)
            if m15_df is not None and len(m15_df) >= 20:
                m15_smc = detect_smc_structure(m15_df)
                m15_bias = f"{m15_smc['structure_bias']} (IDM {'Swept' if m15_smc['idm_swept'] else 'Pending'})"
        except Exception:
            pass

    f_score = fund["scorecard"]["total_score"]
    t_score = tech["tech_score"]
    combined_score = round(f_score + t_score, 2)

    # Combined verdict combining Stage 1 fundamental gate + Positive MoS + Technical/SMC action
    mos = fund["mos_pct"]
    if not fund["scorecard"]["stage1_pass"]:
        final_verdict = "STOP / AVOID (Stage 1 Fundamental Fail)"
    elif (mos is None or mos <= 0) and tech["action"] == "BUY":
        final_verdict = "WAIT / OVERVALUED (Good Chart, Negative MoS)"
    elif tech["action"] == "BUY":
        final_verdict = "BUY (Fundamental + Tech/SMC Aligned)"
    elif tech["action"] == "WAIT":
        final_verdict = "WAIT FOR TRIGGER"
    else:
        final_verdict = "AVOID / EXIT (Weak Tech/SMC)"

    return {
        "fundamental": fund,
        "tech_smc": tech,
        "live_quote": live_quote,
        "live_ltp": ltp,
        "m30_bias": m30_bias,
        "m15_bias": m15_bias,
        "combined_score": combined_score,
        "final_verdict": final_verdict,
    }


def _evaluate_tech_only(
    ticker_or_meta: str | dict[str, str],
    capital: float = 100000.0,
    risk_pct: float = 2.0,
    fetch_live: bool = False,
) -> dict[str, Any] | None:
    """Evaluate a stock purely on Classical Technical + SMC (1W/1D/30m/15m) + Live NSE Quote."""
    if isinstance(ticker_or_meta, dict):
        sym = ticker_or_meta["ticker"]
        name = ticker_or_meta.get("name", sym)
        sector = ticker_or_meta.get("industry", "NSE Equity")
    else:
        sym = normalize_nse_ticker(ticker_or_meta)
        name = sym
        sector = "NSE Equity"

    try:
        t = yf.Ticker(sym)
        daily_df = t.history(period="1y", interval="1d", auto_adjust=True)
        weekly_df = t.history(period="2y", interval="1wk", auto_adjust=True)
        if daily_df is None or len(daily_df) < 60:
            return None
    except Exception:
        return None

    live_quote = fetch_nse_live_quote(sym) if fetch_live else None
    fast_ltp = None
    if not live_quote:
        try:
            fast_ltp = t.fast_info.get("lastPrice")
        except Exception:
            fast_ltp = None
    ltp = live_quote["ltp"] if live_quote and live_quote.get("ltp") else (round(float(fast_ltp), 2) if fast_ltp else round(float(daily_df["Close"].iloc[-1]), 2))

    tech = analyze_tech_smc(daily_df, weekly_df, ltp=ltp, capital=capital, risk_pct=risk_pct)

    m30_bias = "N/A"
    m15_bias = "N/A"
    if fetch_live:
        try:
            m30_df = t.history(period="15d", interval="30m", auto_adjust=True)
            if m30_df is not None and len(m30_df) >= 20:
                m30_smc = detect_smc_structure(m30_df)
                m30_bias = f"{m30_smc['structure_bias']} (IDM {'Swept' if m30_smc['idm_swept'] else 'Pending'})"
        except Exception:
            pass
        try:
            m15_df = t.history(period="5d", interval="15m", auto_adjust=True)
            if m15_df is not None and len(m15_df) >= 20:
                m15_smc = detect_smc_structure(m15_df)
                m15_bias = f"{m15_smc['structure_bias']} (IDM {'Swept' if m15_smc['idm_swept'] else 'Pending'})"
        except Exception:
            pass

    return {
        "ticker": sym,
        "name": name,
        "sector": sector,
        "live_quote": live_quote,
        "live_ltp": ltp,
        "tech_smc": tech,
        "m30_bias": m30_bias,
        "m15_bias": m15_bias,
    }


def attach_cross_sectional_alpha(candidates: list[dict[str, Any]]) -> None:
    """Attach Winsorized Cross-Sectional Z-Score Composite Alpha across candidates."""
    if len(candidates) < 3:
        for r in candidates:
            r["quant_alpha_z"] = 0.0
        return

    import numpy as np

    def _winsor_z(vals: list[float], invert: bool = False) -> list[float]:
        arr = np.array([v if v is not None else np.nan for v in vals], dtype=float)
        valid = arr[~np.isnan(arr)]
        if len(valid) < 3:
            return [0.0] * len(vals)
        lo, hi = np.percentile(valid, [1, 99])
        arr = np.clip(arr, lo, hi)
        mu = float(np.nanmean(arr))
        sd = float(np.nanstd(arr))
        if sd < 1e-9:
            return [0.0] * len(vals)
        z = np.where(np.isnan(arr), 0.0, (arr - mu) / sd)
        return [round(float(-v if invert else v), 3) for v in z]

    z_roe = _winsor_z([r["fundamental"].get("roe_1y") for r in candidates])
    z_pe = _winsor_z([r["fundamental"].get("pe") for r in candidates], invert=True)
    z_mos = _winsor_z([r["fundamental"].get("mos_pct") for r in candidates])
    z_adx = _winsor_z([r["tech_smc"].get("adx") for r in candidates])
    z_tech = _winsor_z([r["tech_smc"].get("tech_score") for r in candidates])

    for i, r in enumerate(candidates):
        r["quant_alpha_z"] = round(
            0.25 * z_tech[i] + 0.25 * z_roe[i] + 0.20 * z_mos[i] + 0.15 * z_pe[i] + 0.15 * z_adx[i],
            3,
        )


def _print_format1_discovery(results: list[dict[str, Any]], universe: str, scanned_count: int) -> None:
    """Format 1 output: Autonomous Unified Fundamental + Technical/SMC discovery table."""
    print(f"\nFORMAT 1 — AUTONOMOUS NSE UNIFIED DISCOVERY ({universe}, scanned {scanned_count} tickers)")
    print("=" * 128)
    print(
        f"{'Rank':<4} | {'Ticker':<13} | {'LTP (Src)':<16} | {'Fund':<7} | {'Tech':<7} | {'Total':<7} | "
        f"{'PEG':<5} | {'MoS%':<6} | {'ADX / Regime':<20} | {'Entry -> SL -> T1 (1:3)':<26} | {'Verdict'}"
    )
    print("-" * 128)
    for idx, rec in enumerate(results, start=1):
        f = rec["fundamental"]
        t = rec["tech_smc"]
        src = "NSE" if rec["live_quote"] else "YF"
        ltp_str = f"Rs {rec['live_ltp']} ({src})"
        f_str = f"{f['scorecard']['total_score']}/20"
        t_str = f"{t['tech_score']}/10"
        tot_str = f"{rec['combined_score']}/30"
        peg_str = str(f["peg"] if f["peg"] is not None else "-")
        mos_str = f"{f['mos_pct']}%" if f["mos_pct"] is not None else "-"
        reg_str = f"{t['adx']} {t['regime'][:14]}"
        levels = f"{t['entry']} -> {t['stop_loss']} -> {t['target_1_3rr']}"
        print(
            f"{idx:<4} | {f['ticker']:<13} | {ltp_str:<16} | {f_str:<7} | {t_str:<7} | {tot_str:<7} | "
            f"{peg_str:<5} | {mos_str:<6} | {reg_str:<20} | {levels:<26} | {rec['final_verdict']}"
        )

    print("\nTOP CANDIDATE EXECUTION PLANS (2% Risk Rule | Free No-Broker Hybrid):")
    for idx, rec in enumerate(results[:5], start=1):
        f = rec["fundamental"]
        t = rec["tech_smc"]
        smc = t["smc"]
        lq = rec["live_quote"]
        ts_note = f"NSE Live @ {lq['last_update_time']}" if lq and lq.get("last_update_time") else "Yahoo Feed (verify live LTP on broker)"
        print(f"\n[{idx}] {f['name']} ({f['ticker']}) — {rec['final_verdict']} [{ts_note}]")
        print(
            f"    SMC: {smc['structure_bias']} | BOS: {smc['bos_level']} | CHoCH: {smc['choch_level']} | "
            f"IDM: {smc['idm_level']} ({'Swept' if smc['idm_swept'] else 'Pending'}) | OB: {smc['demand_ob']} | FVG: {smc['fvg_zone']} | 15m: {rec['m15_bias']}"
        )
        plan_prefix = "Plan" if rec["final_verdict"].startswith("BUY") else "Plan [DO NOT ENTER — VETOED]"
        print(
            f"    {plan_prefix}: Entry Rs {t['entry']} | Stop-Loss Rs {t['stop_loss']} | T1 (1:3) Rs {t['target_1_3rr']} | "
            f"T2 Rs {t['target_2']} | Qty: {t['qty']} sh | Trail Exit: {t['trailing_exit']}"
        )
        if t["reasons_pro"]:
            print("    + Bullish:", "; ".join(t["reasons_pro"][:4]))
        if t["reasons_warn"]:
            print("    - Caution:", "; ".join(t["reasons_warn"][:3]))


def _print_format2_single(rec: dict[str, Any]) -> None:
    """Format 2 output: Single-stock Unified Fundamental + Technical/SMC Audit."""
    f = rec["fundamental"]
    t = rec["tech_smc"]
    smc = t["smc"]
    lq = rec["live_quote"]
    sc = f["scorecard"]

    print("=" * 96)
    print(f"FORMAT 2 — UNIFIED AUDIT: {f['name']} ({f['ticker']}) | Sector: {f['sector']}")
    if lq:
        print(
            f"LIVE HYBRID QUOTE (NSE India @ {lq.get('last_update_time')}): LTP Rs {lq['ltp']} ({lq['pchange']}%) | "
            f"Day Range: {lq.get('day_low')} - {lq.get('day_high')} | Prev Close: {lq.get('prev_close')}"
        )
    else:
        print(f"QUOTE (Yahoo Finance fallback — confirm live LTP on broker): Rs {rec['live_ltp']}")
    print(
        f"UNIFIED SCORE: {rec['combined_score']}/30  [Fundamental: {sc['total_score']}/20 ({'PASS' if sc['stage1_pass'] else 'FAIL'} Stage 1) | "
        f"Technical+SMC: {t['tech_score']}/10]"
    )
    print(f"FINAL VERDICT: {rec['final_verdict']}")
    print("-" * 96)
    print(
        f"Fundamentals: P/E={f['pe']} (Ind {f['ind_pe_assumed']}x) | PEG={f['peg']} | "
        f"Fair Price=Rs {f['fair_price']} | MoS={f['mos_pct']}% | ROE={f['roe_1y']}% | ROCE={f['roce_1y']}% | D/E={f['de']}"
    )
    forensic = sc.get("forensic") or {}
    if forensic:
        f_flags = ", ".join(forensic.get("forensic_flags") or []) or "Clean"
        print(
            f"Forensic: Piotroski F={forensic.get('piotroski_f')}/9 | Altman Z''={forensic.get('altman_z2')} | "
            f"Beneish M={forensic.get('beneish_m')} | 3Y OCF/PAT={forensic.get('cash_conversion_3y')} | Flags: {f_flags}"
        )
    if lq and lq.get("delivery_pct") is not None:
        print(f"NSE Delivery: {lq['delivery_pct']}% (Qty: {lq.get('delivery_qty')})")
    print(
        f"Classical Tech: Regime={t['regime']} | ADX={t['adx']} (+DI {t['plus_di']} / -DI {t['minus_di']}) | "
        f"Railway={t['railway']} | DMA 8/20/50/200: {t['dma8']} / {t['dma20']} / {t['dma50']} / {t['dma200']}"
    )
    print(
        f"Momentum: Daily RSI={t['daily_rsi']} | Weekly RSI={t['weekly_rsi']} | MACD Hist={t['macd_hist']} | "
        f"OBV={'Rising' if t['obv_rising'] else 'Flat/Falling'} | Pattern={t['bull_pattern'] or t['bear_pattern'] or 'None'}"
    )
    print(
        f"SMC Structure: Bias={smc['structure_bias']} | BOS={smc['bos_level']} | CHoCH={smc['choch_level']} | "
        f"IDM={smc['idm_level']} ({'Swept' if smc['idm_swept'] else 'Not Swept'}) | Demand OB={smc['demand_ob']} | "
        f"FVG={smc['fvg_zone']} | PDH/PDL={smc['pdh_pdl_sweep']} | 15m={rec['m15_bias']}"
    )
    print("-" * 96)
    plan_label = "EXECUTION PLAN (2% Risk Rule)" if rec["final_verdict"].startswith("BUY") else "EXECUTION PLAN [DO NOT ENTER — VETOED]"
    print(
        f"{plan_label}: Entry=Rs {t['entry']} | Mechanical SL=Rs {t['stop_loss']} | "
        f"Target 1 (1:3)=Rs {t['target_1_3rr']} | Target 2=Rs {t['target_2']} | Qty={t['qty']} shares"
    )
    print(f"EXIT / TRAILING RULE: {t['trailing_exit']} | 5-Day Swing Time Stop if stalled.")
    if t["reasons_pro"]:
        print("Why Enter / Strengths:", "; ".join(t["reasons_pro"]))
    if t["reasons_warn"]:
        print("Why Wait / Stop / Risks:", "; ".join(t["reasons_warn"]))


def main() -> int:
    """CLI entrypoint for Unified Fundamental + Technical/SMC Scanner."""
    parser = argparse.ArgumentParser(description="Unified NSE Fundamental + Technical/SMC + Live Hybrid Scanner")
    parser.add_argument("--ticker", help="Format 2: Audit a specific NSE stock, e.g., ACE or TCS.NS")
    parser.add_argument("--universe", default="nifty500", choices=["nifty50", "nifty100", "nifty200", "nifty500", "all_nse"])
    parser.add_argument("--tech-only", action="store_true", help="Scan/audit purely on Technical + SMC without fundamental filter")
    parser.add_argument("--limit", type=int, default=0, help="Max constituents to scan (0 = all)")
    parser.add_argument("--top", type=int, default=8, help="Top N stocks for Format 1 discovery")
    parser.add_argument("--workers", type=int, default=10, help="Concurrent fetch workers")
    parser.add_argument("--capital", type=float, default=100000.0, help="Trading capital in INR")
    parser.add_argument("--risk-pct", type=float, default=2.0, help="Max risk per trade (pct)")
    parser.add_argument("--max-peg", type=float, default=None, help="Optional max PEG filter for discovery")
    parser.add_argument("--min-mos", type=float, default=None, help="Optional min Margin of Safety (pct) filter")
    parser.add_argument("--buy-only", action="store_true", help="Return only fully aligned BUY setups (Stage 1 PASS, MoS > 0, Tech BUY)")
    parser.add_argument("--industry-pe", type=float, default=None, help="Override Industry P/E (single stock)")
    parser.add_argument("--sales-5y", type=float, default=None, help="Override 5Y Sales CAGR pct")
    parser.add_argument("--pat-5y", type=float, default=None, help="Override 5Y Profit CAGR pct")
    parser.add_argument("--prom-pct", type=float, default=None, help="Override Promoter pct")
    parser.add_argument("--public-pct", type=float, default=None, help="Override Public pct")
    parser.add_argument("--out", help="Export results to .md or .csv")
    parser.add_argument("--json", action="store_true", help="Print structured JSON output")
    args = parser.parse_args()

    if args.ticker and args.tech_only:
        rec = _evaluate_tech_only(
            normalize_nse_ticker(args.ticker),
            capital=args.capital,
            risk_pct=args.risk_pct,
            fetch_live=True,
        )
        if not rec:
            print(f"ERROR: Could not fetch technical data for {args.ticker}")
            return 1
        if args.json:
            print(json.dumps(rec, indent=2, default=str))
            return 0
        t = rec["tech_smc"]
        smc = t["smc"]
        lq = rec["live_quote"]
        print("=" * 96)
        print(f"TECHNICAL + SMC ONLY AUDIT: {rec['name']} ({rec['ticker']})")
        if lq:
            print(f"LIVE HYBRID QUOTE (NSE India @ {lq.get('last_update_time')}): Rs {lq['ltp']} ({lq['pchange']}%)")
        else:
            print(f"QUOTE (Yahoo Feed — confirm live LTP on broker): Rs {rec['live_ltp']}")
        print(f"TECH+SMC SCORE: {t['tech_score']}/10 | VERDICT: {t['action']}")
        print(
            f"Classical: Regime={t['regime']} | ADX={t['adx']} (+DI {t['plus_di']} / -DI {t['minus_di']}) | "
            f"Railway={t['railway']} | DMA 8/20/50/200: {t['dma8']} / {t['dma20']} / {t['dma50']} / {t['dma200']}"
        )
        print(f"Momentum: Daily RSI={t['daily_rsi']} | Weekly RSI={t['weekly_rsi']} | MACD Hist={t['macd_hist']} | OBV={'Rising' if t['obv_rising'] else 'Flat/Falling'}")
        print(
            f"SMC: Bias={smc['structure_bias']} | BOS={smc['bos_level']} | CHoCH={smc['choch_level']} | "
            f"IDM={smc['idm_level']} ({'Swept' if smc['idm_swept'] else 'Pending'}) | OB={smc['demand_ob']} | FVG={smc['fvg_zone']} | 30m={rec['m30_bias']} | 15m={rec['m15_bias']}"
        )
        print(f"Plan (2% Risk): Entry Rs {t['entry']} | SL Rs {t['stop_loss']} | T1 (1:3) Rs {t['target_1_3rr']} | T2 Rs {t['target_2']} | Qty {t['qty']} sh | Trail: {t['trailing_exit']}")
        if t["reasons_pro"]:
            print("Bullish:", "; ".join(t["reasons_pro"]))
        if t["reasons_warn"]:
            print("Caution / Stop Reasons:", "; ".join(t["reasons_warn"]))
        return 0

    if args.ticker:
        overrides = {
            k: v for k, v in {
                "ind_pe": args.industry_pe,
                "sales_5y": args.sales_5y,
                "pat_5y": args.pat_5y,
                "prom_pct": args.prom_pct,
                "public_pct": args.public_pct,
            }.items() if v is not None
        }
        rec = _evaluate_unified(
            normalize_nse_ticker(args.ticker),
            capital=args.capital,
            risk_pct=args.risk_pct,
            overrides=overrides,
            fetch_live=True,
        )
        if not rec:
            print(f"ERROR: Could not fetch unified data for {args.ticker}")
            return 1
        if args.json:
            print(json.dumps(rec, indent=2, default=str))
        else:
            _print_format2_single(rec)
        return 0

    constituents = fetch_nse_constituents(args.universe)
    if args.limit > 0:
        constituents = constituents[:args.limit]

    if args.tech_only:
        tech_hits: list[dict[str, Any]] = []
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futs = {pool.submit(_evaluate_tech_only, meta, args.capital, args.risk_pct, False): meta for meta in constituents}
            for fut in as_completed(futs):
                rec = fut.result()
                if rec and rec["tech_smc"]["action"] == "BUY":
                    tech_hits.append(rec)
        tech_hits.sort(
            key=lambda r: (
                r["tech_smc"]["tech_score"],
                1 if r["tech_smc"]["smc"]["idm_swept"] else 0,
                1 if r["tech_smc"]["railway"] == "BULL_RAILWAY" else 0,
                -abs(r["tech_smc"]["adx"] - 28.0),
            ),
            reverse=True,
        )
        enriched_tech: list[dict[str, Any]] = []
        for rec in tech_hits[:args.top]:
            refreshed = _evaluate_tech_only(rec["ticker"], capital=args.capital, risk_pct=args.risk_pct, fetch_live=True)
            enriched_tech.append(refreshed or rec)
        if args.json:
            print(json.dumps({"scanned": len(constituents), "qualified": len(tech_hits), "top": enriched_tech}, indent=2, default=str))
            return 0
        print(f"\nFORMAT 1 (TECHNICAL + SMC ONLY) — {args.universe} (scanned {len(constituents)} tickers, BUY setups: {len(tech_hits)})")
        print("=" * 124)
        print(f"{'Rank':<4} | {'Ticker':<13} | {'LTP (Src)':<16} | {'Tech':<7} | {'ADX / Regime':<21} | {'Railway':<13} | {'30m SMC':<22} | {'Entry -> SL -> T1 (1:3)'}")
        print("-" * 124)
        for i, rec in enumerate(enriched_tech, start=1):
            t = rec["tech_smc"]
            src = "NSE" if rec["live_quote"] else "YF"
            ltp_s = f"Rs {rec['live_ltp']} ({src})"
            score_s = f"{t['tech_score']}/10"
            reg_s = f"{t['adx']} {t['regime'][:15]}"
            print(
                f"{i:<4} | {rec['ticker']:<13} | {ltp_s:<16} | {score_s:<7} | "
                f"{reg_s:<21} | {t['railway']:<13} | {rec['m30_bias'][:22]:<22} | "
                f"{t['entry']} -> {t['stop_loss']} -> {t['target_1_3rr']} ({t['qty']} sh)"
            )
        return 0

    candidates: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futs = {
            pool.submit(_evaluate_unified, meta, args.capital, args.risk_pct, None, False): meta
            for meta in constituents
        }
        for fut in as_completed(futs):
            rec = fut.result()
            if not rec:
                continue
            f = rec["fundamental"]
            if not f["scorecard"]["stage1_pass"]:
                continue
            if args.max_peg is not None and (f["peg"] is None or f["peg"] > args.max_peg):
                continue
            if args.min_mos is not None and (f["mos_pct"] is None or f["mos_pct"] < args.min_mos):
                continue
            if args.buy_only and not rec["final_verdict"].startswith("BUY"):
                continue
            candidates.append(rec)

    attach_cross_sectional_alpha(candidates)
    # Sort by full BUY verdict priority + combined score + cross-sectional quant alpha
    candidates.sort(
        key=lambda r: (
            1 if r["final_verdict"].startswith("BUY") else 0,
            r["combined_score"],
            r.get("quant_alpha_z", 0.0),
        ),
        reverse=True,
    )
    top_hits = candidates[:args.top]

    # Enrich shortlisted top picks with Live NSE Quote & 15m SMC confirmation (Free No-Broker Hybrid)
    enriched: list[dict[str, Any]] = []
    for rec in top_hits:
        refreshed = _evaluate_unified(
            rec["fundamental"]["ticker"],
            capital=args.capital,
            risk_pct=args.risk_pct,
            fetch_live=True,
        )
        enriched.append(refreshed or rec)

    if args.json:
        print(json.dumps({"scanned": len(constituents), "qualified": len(candidates), "top": enriched}, indent=2, default=str))
    else:
        _print_format1_discovery(enriched, args.universe, len(constituents))

    if args.out and enriched:
        export_rows = [
            {
                "Ticker": r["fundamental"]["ticker"],
                "Live_LTP": r["live_ltp"],
                "Fund_Score_20": r["fundamental"]["scorecard"]["total_score"],
                "Tech_SMC_10": r["tech_smc"]["tech_score"],
                "Total_30": r["combined_score"],
                "PEG": r["fundamental"]["peg"],
                "MoS_pct": r["fundamental"]["mos_pct"],
                "ADX": r["tech_smc"]["adx"],
                "SMC_Bias": r["tech_smc"]["smc"]["structure_bias"],
                "Entry": r["tech_smc"]["entry"],
                "Stop_Loss": r["tech_smc"]["stop_loss"],
                "Target_1_3RR": r["tech_smc"]["target_1_3rr"],
                "Qty_2pct": r["tech_smc"]["qty"],
                "Verdict": r["final_verdict"],
            }
            for r in enriched
        ]
        saved = export_report(args.out, f"Unified NSE Discovery ({args.universe})", export_rows)
        print(f"\nReport exported to: {saved}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
