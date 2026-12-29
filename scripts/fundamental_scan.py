"""Autonomous NSE Fundamental Discovery (Mode A1) & Single-Stock Audit (Mode A2)."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import sys
from typing import Any

import numpy as np
import pandas as pd
import yfinance as yf

from common import (
    compute_rsi,
    detect_candlestick_patterns,
    export_report,
    fetch_nse_constituents,
    normalize_nse_ticker,
    safe_cagr,
)

# Conservative industry benchmarks (fallback when Screener Industry P/E is not supplied)
SECTOR_DEFAULTS = {
    "Information Technology": {"ind_pe": 26.0, "opm_floor": 22.0, "roa_min": 20.0},
    "Healthcare": {"ind_pe": 32.0, "opm_floor": 25.0, "roa_min": 8.0},
    "Fast Moving Consumer Goods": {"ind_pe": 42.0, "opm_floor": 18.0, "roa_min": 15.0},
    "Automobile and Auto Components": {"ind_pe": 30.0, "opm_floor": 8.0, "roa_min": 8.0},
    "Capital Goods": {"ind_pe": 38.0, "opm_floor": 10.0, "roa_min": 8.0},
    "Consumer Durables": {"ind_pe": 45.0, "opm_floor": 8.0, "roa_min": 8.0},
    "Consumer Services": {"ind_pe": 50.0, "opm_floor": 5.0, "roa_min": 5.0},
    "Chemicals": {"ind_pe": 32.0, "opm_floor": 15.0, "roa_min": 8.0},
    "Financial Services": {"ind_pe": 22.0, "opm_floor": 0.0, "roa_min": 0.8},
    "Oil Gas & Consumable Fuels": {"ind_pe": 16.0, "opm_floor": 8.0, "roa_min": 6.0},
    "Power": {"ind_pe": 22.0, "opm_floor": 15.0, "roa_min": 5.0},
    "Telecommunication": {"ind_pe": 35.0, "opm_floor": 15.0, "roa_min": 4.0},
    "Metals & Mining": {"ind_pe": 16.0, "opm_floor": 12.0, "roa_min": 6.0},
    "Construction": {"ind_pe": 28.0, "opm_floor": 8.0, "roa_min": 5.0},
    "Realty": {"ind_pe": 40.0, "opm_floor": 15.0, "roa_min": 5.0},
    "Other": {"ind_pe": 28.0, "opm_floor": 10.0, "roa_min": 8.0},
}


def _match_sector_defaults(industry_or_sector: str, yf_industry: str = "") -> dict[str, float]:
    """Map NSE/Yahoo sector strings to scorecard floors and fallback industry P/E."""
    text = f"{industry_or_sector} {yf_industry}".lower()
    if any(k in text for k in ["software", "it ", "information tech", "consulting"]):
        return SECTOR_DEFAULTS["Information Technology"]
    if any(k in text for k in ["pharma", "drug", "health", "hospital", "diagnostic"]):
        return SECTOR_DEFAULTS["Healthcare"]
    if any(k in text for k in ["bank", "credit", "nbfc", "finance", "financial"]):
        if "asset management" in text or "capital market" in text or "exchange" in text:
            return {"ind_pe": 35.0, "opm_floor": 40.0, "roa_min": 15.0}
        return SECTOR_DEFAULTS["Financial Services"]
    if any(k in text for k in ["fmcg", "tobacco", "packaged food", "household", "beverage"]):
        return SECTOR_DEFAULTS["Fast Moving Consumer Goods"]
    if any(k in text for k in ["consumer durable", "electronics", "appliance", "jewellery", "footwear"]):
        return SECTOR_DEFAULTS["Consumer Durables"]
    if any(k in text for k in ["auto", "vehicle", "motorcycle", "tractor"]):
        return SECTOR_DEFAULTS["Automobile and Auto Components"]
    if any(k in text for k in ["electrical", "machinery", "aerospace", "defense", "capital", "engineering"]):
        return SECTOR_DEFAULTS["Capital Goods"]
    if any(k in text for k in ["oil", "gas", "petroleum", "refin", "coal"]):
        return SECTOR_DEFAULTS["Oil Gas & Consumable Fuels"]
    if any(k in text for k in ["power", "utilities", "electric utility"]):
        return SECTOR_DEFAULTS["Power"]
    if any(k in text for k in ["telecom", "wireless", "communication"]):
        return SECTOR_DEFAULTS["Telecommunication"]
    if any(k in text for k in ["metal", "steel", "aluminium", "copper", "mining"]):
        return SECTOR_DEFAULTS["Metals & Mining"]
    if any(k in text for k in ["construction", "infrastructure", "cement"]):
        return SECTOR_DEFAULTS["Construction"]
    if any(k in text for k in ["realty", "real estate"]):
        return SECTOR_DEFAULTS["Realty"]
    if any(k in text for k in ["retail", "apparel", "store", "lodging"]):
        return SECTOR_DEFAULTS["Consumer Services"]
    if any(k in text for k in ["chemical", "fertilizer", "paint"]):
        return SECTOR_DEFAULTS["Chemicals"]
    return SECTOR_DEFAULTS["Other"]


def _is_financial_nb_or_bank(yf_industry: str, nse_industry: str) -> bool:
    """Detect pure Banks/Credit NBFCs where D/E & traditional OPM do not apply."""
    text = f"{yf_industry} {nse_industry}".lower()
    if any(k in text for k in ["asset management", "exchange", "broker", "wealth"]):
        return False
    return any(k in text for k in ["bank", "credit services", "mortgage", "housing finance", "nbfc"])


def _first_row(df: pd.DataFrame | None, candidates: list[str]) -> str | None:
    """Find the first matching line-item label in a Yahoo financial statement."""
    if df is None or df.empty:
        return None
    return next((r for r in candidates if r in df.index), None)


def _extract_statements(t: yf.Ticker) -> dict[str, Any]:
    """Compute multi-year annual and quarterly trends from Yahoo statements."""
    inc = t.income_stmt
    bal = t.balance_sheet
    cf = t.cashflow
    qinc = t.quarterly_income_stmt

    annual_rows: list[dict[str, Any]] = []
    if inc is not None and not inc.empty and bal is not None and not bal.empty:
        inc = inc[sorted(inc.columns)]
        bal = bal[sorted(bal.columns)]
        if cf is not None and not cf.empty:
            cf = cf[sorted(cf.columns)]

        rev_r = _first_row(inc, ["Total Revenue", "Operating Revenue"])
        ebit_r = _first_row(inc, ["EBIT", "Operating Income"])
        pat_r = _first_row(inc, ["Net Income", "Net Income Common Stockholders"])
        int_r = _first_row(inc, ["Interest Expense", "Interest Expense Non Operating"])

        eq_r = _first_row(bal, ["Stockholders Equity", "Common Stock Equity", "Total Equity Gross Minority Interest"])
        ret_r = _first_row(bal, ["Retained Earnings"])
        debt_r = _first_row(bal, ["Total Debt"])
        ltd_r = _first_row(bal, ["Long Term Debt", "Long Term Debt And Capital Lease Obligation"])
        as_r = _first_row(bal, ["Total Assets"])
        tl_r = _first_row(bal, ["Total Liabilities Net Minority Interest", "Total Liab"])
        cl_r = _first_row(bal, ["Current Liabilities"])
        ca_r = _first_row(bal, ["Current Assets"])
        cash_r = _first_row(bal, ["Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments"])
        ar_r = _first_row(bal, ["Accounts Receivable", "Receivables"])
        shares_r = _first_row(bal, ["Ordinary Shares Number", "Share Issued"])
        gp_r = _first_row(inc, ["Gross Profit"])
        sga_r = _first_row(inc, ["Selling General And Administration"])
        dep_r = _first_row(cf, ["Depreciation And Amortization", "Depreciation"])
        ocf_r = _first_row(cf, ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"])

        for col in [c for c in inc.columns if c in bal.columns]:
            rev = float(inc.loc[rev_r, col]) if rev_r and pd.notna(inc.loc[rev_r, col]) else np.nan
            ebit = float(inc.loc[ebit_r, col]) if ebit_r and pd.notna(inc.loc[ebit_r, col]) else np.nan
            pat = float(inc.loc[pat_r, col]) if pat_r and pd.notna(inc.loc[pat_r, col]) else np.nan
            intr = abs(float(inc.loc[int_r, col])) if int_r and pd.notna(inc.loc[int_r, col]) else np.nan
            gp = float(inc.loc[gp_r, col]) if gp_r and pd.notna(inc.loc[gp_r, col]) else np.nan
            sga = float(inc.loc[sga_r, col]) if sga_r and pd.notna(inc.loc[sga_r, col]) else np.nan

            eq = float(bal.loc[eq_r, col]) if eq_r and pd.notna(bal.loc[eq_r, col]) else np.nan
            ret = float(bal.loc[ret_r, col]) if ret_r and pd.notna(bal.loc[ret_r, col]) else np.nan
            dbt = float(bal.loc[debt_r, col]) if debt_r and pd.notna(bal.loc[debt_r, col]) else np.nan
            ltd = float(bal.loc[ltd_r, col]) if ltd_r and pd.notna(bal.loc[ltd_r, col]) else np.nan
            asv = float(bal.loc[as_r, col]) if as_r and pd.notna(bal.loc[as_r, col]) else np.nan
            tlv = float(bal.loc[tl_r, col]) if tl_r and pd.notna(bal.loc[tl_r, col]) else np.nan
            clv = float(bal.loc[cl_r, col]) if cl_r and pd.notna(bal.loc[cl_r, col]) else np.nan
            cav = float(bal.loc[ca_r, col]) if ca_r and pd.notna(bal.loc[ca_r, col]) else np.nan
            cashv = float(bal.loc[cash_r, col]) if cash_r and pd.notna(bal.loc[cash_r, col]) else np.nan
            arv = float(bal.loc[ar_r, col]) if ar_r and pd.notna(bal.loc[ar_r, col]) else np.nan
            shv = float(bal.loc[shares_r, col]) if shares_r and pd.notna(bal.loc[shares_r, col]) else np.nan
            dep = float(cf.loc[dep_r, col]) if dep_r and cf is not None and col in cf.columns and pd.notna(cf.loc[dep_r, col]) else np.nan
            ocf = float(cf.loc[ocf_r, col]) if ocf_r and cf is not None and col in cf.columns and pd.notna(cf.loc[ocf_r, col]) else np.nan

            if pd.isna(rev) and pd.isna(pat):
                continue

            annual_rows.append({
                "period": str(col)[:10],
                "rev_cr": round(rev / 1e7, 1) if pd.notna(rev) else None,
                "ebit_cr": round(ebit / 1e7, 1) if pd.notna(ebit) else None,
                "pat_cr": round(pat / 1e7, 1) if pd.notna(pat) else None,
                "gp_cr": round(gp / 1e7, 1) if pd.notna(gp) else None,
                "sga_cr": round(sga / 1e7, 1) if pd.notna(sga) else None,
                "ret_cr": round(ret / 1e7, 1) if pd.notna(ret) else None,
                "eq_cr": round(eq / 1e7, 1) if pd.notna(eq) else None,
                "debt_cr": round(dbt / 1e7, 1) if pd.notna(dbt) else None,
                "ltd_cr": round(ltd / 1e7, 1) if pd.notna(ltd) else None,
                "assets_cr": round(asv / 1e7, 1) if pd.notna(asv) else None,
                "liab_cr": round(tlv / 1e7, 1) if pd.notna(tlv) else None,
                "ca_cr": round(cav / 1e7, 1) if pd.notna(cav) else None,
                "cl_cr": round(clv / 1e7, 1) if pd.notna(clv) else None,
                "cash_cr": round(cashv / 1e7, 1) if pd.notna(cashv) else None,
                "ar_cr": round(arv / 1e7, 1) if pd.notna(arv) else None,
                "shares": shv if pd.notna(shv) else None,
                "dep_cr": round(dep / 1e7, 1) if pd.notna(dep) else None,
                "ocf_cr": round(ocf / 1e7, 1) if pd.notna(ocf) else None,
                "opm": round(ebit / rev * 100.0, 2) if pd.notna(ebit) and pd.notna(rev) and rev > 0 else None,
                "npm": round(pat / rev * 100.0, 2) if pd.notna(pat) and pd.notna(rev) and rev > 0 else None,
                "roe": round(pat / eq * 100.0, 2) if pd.notna(pat) and pd.notna(eq) and eq > 0 else None,
                "roce": round(ebit / (asv - clv) * 100.0, 2) if pd.notna(ebit) and pd.notna(asv) and pd.notna(clv) and (asv - clv) > 0 else None,
                "roa": round(pat / asv * 100.0, 2) if pd.notna(pat) and pd.notna(asv) and asv > 0 else None,
                "de": round(dbt / eq, 2) if pd.notna(dbt) and pd.notna(eq) and eq > 0 else None,
                "cr": round(cav / clv, 2) if pd.notna(cav) and pd.notna(clv) and clv > 0 else None,
                "int_cov": round(ebit / intr, 2) if pd.notna(ebit) and pd.notna(intr) and intr > 0 else None,
                "ddays": round(arv / rev * 365.0, 1) if pd.notna(arv) and pd.notna(rev) and rev > 0 else None,
                "ocf_pct": round(ocf / rev * 100.0, 1) if pd.notna(ocf) and pd.notna(rev) and rev > 0 else None,
            })

    q_rows: list[dict[str, Any]] = []
    if qinc is not None and not qinc.empty:
        qinc = qinc[sorted(qinc.columns)]
        rev_r = _first_row(qinc, ["Total Revenue", "Operating Revenue"])
        ebit_r = _first_row(qinc, ["EBIT", "Operating Income"])
        pat_r = _first_row(qinc, ["Net Income", "Net Income Common Stockholders"])
        for col in qinc.columns:
            rev = float(qinc.loc[rev_r, col]) if rev_r and pd.notna(qinc.loc[rev_r, col]) else np.nan
            ebit = float(qinc.loc[ebit_r, col]) if ebit_r and pd.notna(qinc.loc[ebit_r, col]) else np.nan
            pat = float(qinc.loc[pat_r, col]) if pat_r and pd.notna(qinc.loc[pat_r, col]) else np.nan
            if pd.isna(rev) and pd.isna(pat):
                continue
            q_rows.append({
                "period": str(col)[:10],
                "rev_cr": round(rev / 1e7, 1) if pd.notna(rev) else None,
                "pat_cr": round(pat / 1e7, 1) if pd.notna(pat) else None,
                "opm": round(ebit / rev * 100.0, 2) if pd.notna(ebit) and pd.notna(rev) and rev > 0 else None,
            })

    return {"annual": annual_rows, "quarterly": q_rows}


def compute_forensic_scores(ann_rows: list[dict[str, Any]], is_financial: bool = False) -> dict[str, Any]:
    """Compute Piotroski F-Score, Beneish M-Score, Altman Z''-Score, Sloan Accrual & Cash Conversion."""
    out: dict[str, Any] = {
        "piotroski_f": None,
        "beneish_m": None,
        "altman_z2": None,
        "sloan_accrual": None,
        "cash_conversion_3y": None,
        "forensic_flags": [],
        "forensic_veto": False,
    }
    if not ann_rows:
        return out

    flags: list[str] = []
    cur = ann_rows[-1]
    prev = ann_rows[-2] if len(ann_rows) >= 2 else None

    # 3Y Cash Conversion = sum(OCF) / sum(PAT) across paired years
    paired = [(r["ocf_cr"], r["pat_cr"]) for r in ann_rows[-3:] if r.get("ocf_cr") is not None and r.get("pat_cr") is not None]
    if not is_financial and paired and sum(p for _, p in paired) > 0:
        ocf_sum = sum(o for o, _ in paired)
        pat_sum = sum(p for _, p in paired)
        cc = round(ocf_sum / pat_sum, 2)
        out["cash_conversion_3y"] = cc
        if ocf_sum <= 0:
            flags.append(f"Negative 3Y OCF={round(ocf_sum, 1)} vs positive PAT")
            out["forensic_veto"] = True
        elif cc < 0.70:
            flags.append(f"Weak 3Y OCF/PAT={cc} (<0.70)")

    if is_financial:
        out["forensic_flags"] = flags
        return out

    # Piotroski F-Score (0-9)
    if cur.get("assets_cr") and cur["assets_cr"] > 0 and prev and prev.get("assets_cr") and prev["assets_cr"] > 0:
        f_pts = 0
        ta0, ta1 = prev["assets_cr"], cur["assets_cr"]
        roa1 = (cur.get("pat_cr") or 0) / ta1
        roa0 = (prev.get("pat_cr") or 0) / ta0
        cfo1 = (cur.get("ocf_cr") or 0) / ta1
        if roa1 > 0:
            f_pts += 1
        if cfo1 > 0:
            f_pts += 1
        if roa1 > roa0:
            f_pts += 1
        if cfo1 > roa1:
            f_pts += 1
        ltd1 = (cur.get("ltd_cr") if cur.get("ltd_cr") is not None else (cur.get("debt_cr") or 0)) / ta1
        ltd0 = (prev.get("ltd_cr") if prev.get("ltd_cr") is not None else (prev.get("debt_cr") or 0)) / ta0
        if ltd1 <= ltd0:
            f_pts += 1
        if cur.get("cr") is not None and prev.get("cr") is not None and cur["cr"] > prev["cr"]:
            f_pts += 1
        if cur.get("shares") and prev.get("shares") and cur["shares"] <= prev["shares"] * 1.005:
            f_pts += 1
        gm1 = (cur.get("gp_cr") or 0) / cur["rev_cr"] if cur.get("rev_cr") else 0
        gm0 = (prev.get("gp_cr") or 0) / prev["rev_cr"] if prev.get("rev_cr") else 0
        if gm1 > gm0:
            f_pts += 1
        at1 = (cur.get("rev_cr") or 0) / ta1
        at0 = (prev.get("rev_cr") or 0) / ta0
        if at1 > at0:
            f_pts += 1
        out["piotroski_f"] = f_pts
        if f_pts < 4:
            flags.append(f"Piotroski F-Score={f_pts}/9 (<4 distress)")
            out["forensic_veto"] = True

    # Altman Z''-Score (Emerging Markets)
    if cur.get("assets_cr") and cur["assets_cr"] > 0 and cur.get("liab_cr") and cur["liab_cr"] > 0:
        ta = cur["assets_cr"]
        wc = (cur.get("ca_cr") or 0) - (cur.get("cl_cr") or 0)
        re = cur.get("ret_cr") or 0
        ebit = cur.get("ebit_cr") or 0
        eq = cur.get("eq_cr") or 0
        z2 = round(6.56 * (wc / ta) + 3.26 * (re / ta) + 6.72 * (ebit / ta) + 1.05 * (eq / cur["liab_cr"]), 2)
        out["altman_z2"] = z2
        if z2 < 1.23:
            flags.append(f"Altman Z''={z2} (<1.23 distress)")
            out["forensic_veto"] = True

    # Sloan Accrual Ratio
    if prev and cur.get("assets_cr") and prev.get("assets_cr"):
        avg_ta = 0.5 * (cur["assets_cr"] + prev["assets_cr"])
        if avg_ta > 0 and cur.get("ca_cr") is not None and prev.get("ca_cr") is not None and cur.get("cl_cr") is not None and prev.get("cl_cr") is not None:
            dca = (cur["ca_cr"] - (cur.get("cash_cr") or 0)) - (prev["ca_cr"] - (prev.get("cash_cr") or 0))
            dcl = cur["cl_cr"] - prev["cl_cr"]
            accrual = (dca - dcl - (cur.get("dep_cr") or 0)) / avg_ta
            out["sloan_accrual"] = round(accrual, 3)
            if accrual > 0.10:
                flags.append(f"High Sloan Accrual={round(accrual, 2)} (>0.10)")

    # Beneish M-Score (8-Var, conservative risk flag)
    if prev and cur.get("rev_cr") and prev.get("rev_cr") and cur.get("assets_cr") and prev.get("assets_cr"):
        r1, r0 = cur["rev_cr"], prev["rev_cr"]
        ta1, ta0 = cur["assets_cr"], prev["assets_cr"]
        dsri = ((cur.get("ar_cr") or 0) / r1) / max(1e-4, ((prev.get("ar_cr") or 0) / r0)) if prev.get("ar_cr") else 1.0
        gmi = ((prev.get("gp_cr") or r0 * 0.3) / r0) / max(1e-4, ((cur.get("gp_cr") or r1 * 0.3) / r1))
        aqi = max(0.5, (1.0 - ((cur.get("ca_cr") or 0) / ta1)) / max(1e-4, (1.0 - ((prev.get("ca_cr") or 0) / ta0))))
        sgi = r1 / r0
        tata = ((cur.get("pat_cr") or 0) - (cur.get("ocf_cr") or 0)) / ta1
        m_score = round(-4.84 + 0.920 * dsri + 0.528 * gmi + 0.404 * aqi + 0.892 * sgi + 0.115 * 1.0 - 0.172 * 1.0 - 0.327 * 1.0 + 4.679 * tata, 2)
        out["beneish_m"] = m_score
        if m_score > -1.78 and (dsri > 1.3 or tata > 0.05):
            flags.append(f"Beneish M={m_score} (>-1.78 w/ DSRI={round(dsri, 2)}, TATA={round(tata, 2)})")

    out["forensic_flags"] = flags
    return out


def compute_scorecard(metrics: dict[str, Any]) -> dict[str, Any]:
    """Apply the 20-Point Master Scorecard (Stage 1: 10 pts + Stage 2: 10 pts)."""
    is_fin = metrics["is_financial"]
    s1_breakdown: dict[str, float] = {}

    # 1. Sales Growth (1Y vs multi-year CAGR)
    s1_sales = 0.0
    s_5y, s_1y = metrics.get("sales_cagr"), metrics.get("sales_1y")
    if s_5y is not None and s_1y is not None and s_5y > 0 and s_1y > 0:
        s1_sales += 0.5
        if s_1y > s_5y:
            s1_sales += 0.5
    s1_breakdown["sales_growth"] = s1_sales

    # 2. Profit Growth
    s1_pat = 0.0
    p_5y, p_1y = metrics.get("pat_cagr"), metrics.get("pat_1y")
    if p_5y is not None and p_1y is not None and p_5y > 0 and p_1y > 0:
        s1_pat += 0.5
        if p_1y > p_5y:
            s1_pat += 0.5
    s1_breakdown["profit_growth"] = s1_pat

    # 3. OPM %
    s1_opm = 0.0
    opm_1y, opm_avg, opm_floor = metrics.get("opm_1y"), metrics.get("opm_avg"), metrics.get("opm_floor", 10.0)
    if not is_fin and opm_1y is not None and opm_avg is not None:
        if opm_1y >= opm_floor and opm_avg >= opm_floor:
            s1_opm += 0.5
        elif opm_1y >= opm_floor:
            s1_opm += 0.25
        if opm_1y > opm_avg:
            s1_opm += 0.5
    s1_breakdown["opm"] = s1_opm

    # 4. ROE %
    s1_roe = 0.0
    roe_1y, roe_avg = metrics.get("roe_1y"), metrics.get("roe_avg")
    if roe_1y is not None:
        if roe_1y > 20.0:
            s1_roe += 0.5
        elif roe_1y >= 10.0:
            s1_roe += 0.25
        if roe_avg is not None and roe_1y > roe_avg:
            s1_roe += 0.5
    s1_breakdown["roe"] = s1_roe

    # 5. ROCE %
    s1_roce = 0.0
    roce_1y, roce_avg = metrics.get("roce_1y"), metrics.get("roce_avg")
    if not is_fin and roce_1y is not None:
        if roce_1y > 15.0:
            s1_roce += 0.5
        elif roce_1y >= 10.0:
            s1_roce += 0.25
        if roce_avg is not None and roce_1y > roce_avg:
            s1_roce += 0.25
        if roe_1y is not None and roce_1y >= roe_1y:
            s1_roce += 0.25
    s1_breakdown["roce"] = s1_roce

    # 6. Debt-to-Equity
    s1_de = 0.0
    de = metrics.get("de")
    if not is_fin and de is not None:
        if de < 0.5:
            s1_de = 1.0
        elif de <= 1.25:
            s1_de = 0.5
    s1_breakdown["debt_to_equity"] = s1_de

    # 7. Current Ratio
    s1_cr = 0.0
    cr = metrics.get("cr")
    if not is_fin and cr is not None:
        if cr > 2.0:
            s1_cr = 1.0
        elif cr >= 1.0:
            s1_cr = 0.5
    s1_breakdown["current_ratio"] = s1_cr

    # 8. Interest Coverage
    s1_ic = 0.0
    ic = metrics.get("int_cov")
    if not is_fin and ic is not None:
        if ic > 10.0:
            s1_ic = 1.0
        elif ic >= 5.0:
            s1_ic = 0.5
        elif ic >= 3.0:
            s1_ic = 0.25
    s1_breakdown["interest_coverage"] = s1_ic

    # 9. Relative P/E
    s1_pe = 0.0
    rel_pe = metrics.get("rel_pe")
    if rel_pe is not None and rel_pe > 0:
        if rel_pe <= 2.0:
            s1_pe = 1.0
        elif rel_pe <= 2.5:
            s1_pe = 0.5
        elif rel_pe <= 3.0:
            s1_pe = 0.25
    s1_breakdown["relative_pe"] = s1_pe

    # 10. ROA %
    s1_roa = 0.0
    roa_1y, roa_avg, roa_min = metrics.get("roa_1y"), metrics.get("roa_avg"), metrics.get("roa_min", 8.0)
    if roa_1y is not None:
        if roa_1y >= roa_min:
            s1_roa += 0.5
        if roa_avg is not None and roa_1y > roa_avg:
            s1_roa += 0.5
    s1_breakdown["roa"] = s1_roa

    # Rescale Stage 1 for Financials (Banks/NBFCs): only 5 valid criteria exist (sales, pat, roe, rel_pe, roa)
    # so normalize their 0-5 sum to 0-10 instead of capping them at 5.0/10 below the 5.5 gate.
    if is_fin:
        s1_total = round(sum(s1_breakdown.values()) * 2.0, 2)
    else:
        s1_total = round(sum(s1_breakdown.values()), 2)
    gate_floor = 5.5 if is_fin else 6.5
    passed_s1 = s1_total >= gate_floor

    # --- Stage 2: Deep Trend Analysis (10 Points) ---
    s2_breakdown: dict[str, float] = {}
    q_rows = metrics.get("quarterly", [])
    ann_rows = metrics.get("annual", [])

    # Quarterly Trend (2 pts)
    q_sales_pts = 0.0
    q_opm_pts = 0.0
    if len(q_rows) >= 5:
        revs = [r["rev_cr"] for r in q_rows if r["rev_cr"] is not None]
        if len(revs) >= 5 and revs[-5] > 0 and revs[-1] > revs[-5]:
            q_sales_pts = 1.0
    if is_fin:
        q_opm_pts = 0.5 if q_sales_pts > 0 else 0.0
    else:
        opms = [r["opm"] for r in q_rows if r["opm"] is not None]
        if len(opms) >= 3:
            q_opm_pts = 1.0 if opms[-1] >= np.mean(opms[:-1]) - 1.5 else 0.25
    s2_breakdown["quarterly_trend"] = round(q_sales_pts + q_opm_pts, 2)

    # Annual P&L (3 pts)
    ann_pts = 0.0
    revs_a = [r["rev_cr"] for r in ann_rows if r["rev_cr"] is not None]
    opms_a = [r["opm"] for r in ann_rows if r["opm"] is not None]
    pats_a = [r["pat_cr"] for r in ann_rows if r["pat_cr"] is not None]
    npms_a = [r["npm"] for r in ann_rows if r["npm"] is not None]
    if len(revs_a) >= 2 and revs_a[-1] > revs_a[0]:
        ann_pts += 1.0
    if is_fin:
        ann_pts += 0.5 if (len(npms_a) >= 2 and npms_a[-1] >= npms_a[0] - 2.0) else 0.0
    elif len(opms_a) >= 2 and opms_a[-1] >= opms_a[0] - 1.0:
        ann_pts += 1.0
    if len(pats_a) >= 2 and pats_a[-1] > pats_a[0] and len(npms_a) >= 2 and npms_a[-1] >= npms_a[0] - 1.0:
        ann_pts += 1.0
    s2_breakdown["annual_pnl"] = round(ann_pts, 2)

    # Balance Sheet (1 pt)
    bs_pts = 0.0
    rets = [r["ret_cr"] for r in ann_rows if r["ret_cr"] is not None]
    debts = [r["debt_cr"] for r in ann_rows if r.get("debt_cr") is not None]
    if len(rets) >= 2 and rets[-1] > rets[0]:
        if is_fin:
            bs_pts = 0.5
        elif len(debts) >= 2:
            if debts[-1] < debts[0]:
                bs_pts = 1.0
            elif debts[-1] <= debts[0] * 1.15 or (de is not None and de <= 0.05):
                bs_pts = 0.75
            elif de is not None and de < 0.5:
                bs_pts = 0.5
    s2_breakdown["balance_sheet"] = bs_pts

    # Cash Flow (1 pt)
    cf_pts = 0.0
    ocfs = [r["ocf_cr"] for r in ann_rows if r["ocf_cr"] is not None]
    ocf_pcts = [r["ocf_pct"] for r in ann_rows if r["ocf_pct"] is not None]
    if is_fin:
        cf_pts = 0.25  # NBFC/Bank operating cash flow reflects loan book growth
    elif len(ocfs) >= 2 and ocfs[-1] > 0:
        if ocfs[-1] > ocfs[0] and len(ocf_pcts) >= 2 and ocf_pcts[-1] >= ocf_pcts[0] - 1.0:
            cf_pts = 1.0
        else:
            cf_pts = 0.5
    s2_breakdown["cash_flow"] = cf_pts

    # Efficiency Ratios (2 pts): Debtor Days <= 120 (1 pt) + ROCE trend (1 pt)
    eff_pts = 0.0
    ddays = [r["ddays"] for r in ann_rows if r["ddays"] is not None]
    if ddays and ddays[-1] <= 120.0:
        if len(ddays) == 1 or ddays[-1] <= ddays[0] + 15.0:
            eff_pts += 1.0
        else:
            eff_pts += 0.5
    roces = [r["roce"] for r in ann_rows if r["roce"] is not None]
    if is_fin:
        roes = [r["roe"] for r in ann_rows if r["roe"] is not None]
        if len(roes) >= 2 and roes[-1] >= roes[0] - 1.0:
            eff_pts += 0.5
    elif len(roces) >= 2 and roces[-1] >= roces[0] - 1.0:
        eff_pts += 1.0
    s2_breakdown["efficiency"] = round(eff_pts, 2)

    # Shareholding (1 pt): Public < 50% (verified further via Screener)
    sh_pts = 0.0
    prom = metrics.get("prom_pct")
    pub = metrics.get("public_pct")
    if pub is not None and pub < 50.0:
        sh_pts = 0.75 if (prom is not None and prom >= 40.0) else 0.5
    elif prom is not None and prom >= 40.0:
        sh_pts = 0.5
    s2_breakdown["shareholding"] = sh_pts

    s2_total = round(sum(s2_breakdown.values()), 2)
    return {
        "stage1_score": s1_total,
        "stage1_pass": passed_s1,
        "stage1_gate": gate_floor,
        "stage1_detail": s1_breakdown,
        "stage2_score": s2_total,
        "stage2_detail": s2_breakdown,
        "total_score": round(s1_total + s2_total, 2),
    }


def analyze_stock(
    ticker: str,
    nse_industry: str = "Other",
    ind_pe_override: float | None = None,
    sales_5y_override: float | None = None,
    pat_5y_override: float | None = None,
    prom_pct_override: float | None = None,
    public_pct_override: float | None = None,
) -> dict[str, Any] | None:
    """Pull complete fundamentals, valuation, consensus targets, and candle posture."""
    sym = normalize_nse_ticker(ticker)
    try:
        t = yf.Ticker(sym)
        info = t.info or {}
        cmp = info.get("currentPrice") or info.get("regularMarketPrice")
        if not cmp:
            return None

        yf_ind = info.get("industry", "")
        is_fin = _is_financial_nb_or_bank(yf_ind, nse_industry)
        defaults = _match_sector_defaults(nse_industry, yf_ind)
        ind_pe = ind_pe_override or defaults["ind_pe"]

        stmts = _extract_statements(t)
        ann = stmts["annual"]
        revs = [r["rev_cr"] for r in ann if r["rev_cr"] is not None]
        pats = [r["pat_cr"] for r in ann if r["pat_cr"] is not None]
        opms = [r["opm"] for r in ann if r["opm"] is not None]
        roes = [r["roe"] for r in ann if r["roe"] is not None]
        roces = [r["roce"] for r in ann if r["roce"] is not None]
        roas = [r["roa"] for r in ann if r["roa"] is not None]

        sales_cagr = sales_5y_override if sales_5y_override is not None else safe_cagr(revs)
        pat_cagr = pat_5y_override if pat_5y_override is not None else safe_cagr(pats)
        sales_1y = ((revs[-1] / revs[-2] - 1.0) * 100.0) if len(revs) >= 2 and revs[-2] > 0 else None
        pat_1y = ((pats[-1] / pats[-2] - 1.0) * 100.0) if len(pats) >= 2 and pats[-2] > 0 else None

        pe = info.get("trailingPE")
        pb = info.get("priceToBook")
        eps = info.get("trailingEps")
        rel_pe = (pe / ind_pe) if (pe and ind_pe) else None

        # Yahoo insider/inst percentages (note: verify exact Promoter/Public/Pledge on Screener.in)
        insiders = info.get("heldPercentInsiders")
        inst = info.get("heldPercentInstitutions")
        prom_pct = prom_pct_override if prom_pct_override is not None else (round(insiders * 100, 2) if insiders is not None else None)
        if public_pct_override is not None:
            public_pct = public_pct_override
        elif prom_pct is not None and inst is not None:
            public_pct = round(max(0.0, 100.0 - prom_pct - inst * 100.0), 2)
        else:
            public_pct = None

        latest = ann[-1] if ann else {}
        metrics = {
            "is_financial": is_fin,
            "sales_cagr": round(sales_cagr, 2) if sales_cagr is not None else None,
            "sales_1y": round(sales_1y, 2) if sales_1y is not None else None,
            "pat_cagr": round(pat_cagr, 2) if pat_cagr is not None else None,
            "pat_1y": round(pat_1y, 2) if pat_1y is not None else None,
            "opm_1y": opms[-1] if opms else None,
            "opm_avg": round(float(np.mean(opms)), 2) if opms else None,
            "opm_floor": defaults["opm_floor"],
            "roe_1y": roes[-1] if roes else (round(info["returnOnEquity"] * 100, 2) if info.get("returnOnEquity") else None),
            "roe_avg": round(float(np.mean(roes)), 2) if roes else None,
            "roce_1y": roces[-1] if roces else None,
            "roce_avg": round(float(np.mean(roces)), 2) if roces else None,
            "de": latest.get("de") if latest.get("de") is not None else (round(info["debtToEquity"] / 100, 2) if info.get("debtToEquity") is not None else None),
            "cr": latest.get("cr") if latest.get("cr") is not None else info.get("currentRatio"),
            "int_cov": latest.get("int_cov"),
            "rel_pe": round(rel_pe, 2) if rel_pe else None,
            "roa_1y": roas[-1] if roas else (round(info["returnOnAssets"] * 100, 2) if info.get("returnOnAssets") else None),
            "roa_avg": round(float(np.mean(roas)), 2) if roas else None,
            "roa_min": defaults["roa_min"],
            "prom_pct": prom_pct,
            "public_pct": public_pct,
            "annual": ann,
            "quarterly": stmts["quarterly"],
        }
        scorecard = compute_scorecard(metrics)
        forensic = compute_forensic_scores(ann, is_financial=is_fin)
        if forensic.get("forensic_veto"):
            scorecard["stage1_pass"] = False
        scorecard["forensic"] = forensic

        # Valuation metrics
        fair_price = round(eps * ind_pe, 1) if (eps and eps > 0 and ind_pe) else None
        mos_pct = round((fair_price - cmp) / fair_price * 100.0, 1) if fair_price else None
        peg = round(pe / pat_cagr, 2) if (pe and pat_cagr and pat_cagr > 0 and not is_fin) else None
        target_3y = (
            round(eps * ((1.0 + (2.0 / 3.0) * (pat_cagr / 100.0)) ** 3) * ind_pe, 1)
            if (eps and eps > 0 and pat_cagr is not None and pat_cagr > -30 and ind_pe)
            else None
        )

        # Daily & Weekly Candlestick Posture
        h1d = t.history(period="6mo", interval="1d")
        h1w = t.history(period="2y", interval="1wk")
        d_rsi = round(float(compute_rsi(h1d["Close"]).iloc[-1]), 1) if len(h1d) >= 15 else None
        w_rsi = round(float(compute_rsi(h1w["Close"]).iloc[-1]), 1) if len(h1w) >= 15 else None
        sma20 = round(float(h1d["Close"].rolling(20).mean().iloc[-1]), 1) if len(h1d) >= 20 else None
        sma50 = round(float(h1d["Close"].rolling(50).mean().iloc[-1]), 1) if len(h1d) >= 50 else None
        d_patterns = detect_candlestick_patterns(h1d, lookback=4)
        w_patterns = detect_candlestick_patterns(h1w, lookback=4)

        # Street / Institutional Consensus Targets from Yahoo Finance
        street_targets = {
            "mean": info.get("targetMeanPrice"),
            "median": info.get("targetMedianPrice"),
            "high": info.get("targetHighPrice"),
            "low": info.get("targetLowPrice"),
            "analysts": info.get("numberOfAnalystOpinions"),
            "recommendation": info.get("recommendationKey"),
        }

        return {
            "ticker": sym,
            "name": info.get("shortName", sym),
            "sector": nse_industry,
            "yf_industry": yf_ind,
            "is_financial": is_fin,
            "cmp": round(float(cmp), 2),
            "mcap_cr": round(float(info["marketCap"]) / 1e7, 0) if info.get("marketCap") else None,
            "pe": round(float(pe), 2) if pe else None,
            "ind_pe_assumed": ind_pe,
            "pb": round(float(pb), 2) if pb else None,
            "eps": round(float(eps), 2) if eps else None,
            "peg": peg,
            "fair_price": fair_price,
            "mos_pct": mos_pct,
            "target_3y": target_3y,
            "sales_cagr": metrics["sales_cagr"],
            "sales_1y": metrics["sales_1y"],
            "pat_cagr": metrics["pat_cagr"],
            "pat_1y": metrics["pat_1y"],
            "roe_1y": metrics["roe_1y"],
            "roce_1y": metrics["roce_1y"],
            "opm_1y": metrics["opm_1y"],
            "de": metrics["de"],
            "cr": metrics["cr"],
            "int_cov": metrics["int_cov"],
            "ddays": latest.get("ddays"),
            "ocf_pct": latest.get("ocf_pct"),
            "prom_pct_yf": prom_pct,
            "public_pct_est": public_pct,
            "scorecard": scorecard,
            "street_targets": street_targets,
            "technicals": {
                "52w_high": info.get("fiftyTwoWeekHigh"),
                "52w_low": info.get("fiftyTwoWeekLow"),
                "sma20": sma20,
                "sma50": sma50,
                "daily_rsi": d_rsi,
                "weekly_rsi": w_rsi,
                "daily_patterns": d_patterns,
                "weekly_patterns": w_patterns,
            },
            "annual_history": ann,
            "quarterly_history": stmts["quarterly"],
        }
    except Exception:
        return None


def _passes_discovery_filter(rec: dict[str, Any]) -> bool:
    """Apply slightly relaxed discovery gate (verified strictly via Screener.in later)."""
    if not rec:
        return False
    is_fin = rec["is_financial"]
    s_ok = (rec["sales_cagr"] or 0) >= 9.0
    p_ok = (rec["pat_cagr"] or 0) >= 13.0
    roe_ok = (rec["roe_1y"] or 0) >= 14.0
    roce_ok = is_fin or (rec["roce_1y"] or 0) >= 14.0
    de_ok = is_fin or (rec["de"] is None or rec["de"] <= 0.6)
    prom_ok = (rec["prom_pct_yf"] or 0) >= 35.0
    return s_ok and p_ok and roe_ok and roce_ok and de_ok and prom_ok


def _print_single_audit(rec: dict[str, Any]) -> None:
    """Format a rich terminal report for single-stock Mode A2 audit."""
    sc = rec["scorecard"]
    tech = rec["technicals"]
    st = rec["street_targets"]

    print("=" * 92)
    print(f"{rec['name']} ({rec['ticker']}) | Sector: {rec['sector']} ({rec['yf_industry']})")
    print(f"CMP: Rs {rec['cmp']} | MCap: Rs {rec['mcap_cr']} Cr | 52W Range: {tech['52w_low']} - {tech['52w_high']}")
    print(f"PRELIMINARY SCORECARD: {sc['total_score']}/20  [Stage 1: {sc['stage1_score']}/10 ({'PASS' if sc['stage1_pass'] else 'FAIL'} vs {sc['stage1_gate']} gate) | Stage 2: {sc['stage2_score']}/10]")
    print("-" * 92)
    print("Stage 1 Breakdown:", json.dumps(sc["stage1_detail"]))
    print("Stage 2 Breakdown:", json.dumps(sc["stage2_detail"]))
    print("-" * 92)
    print(
        f"Valuation (Assumed Ind P/E {rec['ind_pe_assumed']}x): P/E={rec['pe']} | P/B={rec['pb']} | "
        f"PEG={rec['peg']} | EPS=Rs {rec['eps']} | Fair Price=Rs {rec['fair_price']} | "
        f"MoS={rec['mos_pct']}% | 3Y Target=Rs {rec['target_3y']}"
    )
    print(
        f"Street Consensus (Yahoo Finance): Rating={st['recommendation']} | Mean=Rs {st['mean']} | "
        f"Range=Rs {st['low']}-{st['high']} | Analysts={st['analysts']}"
    )
    print("  [Reminder: Run web search for named Big-Player targets (JP Morgan / Morgan Stanley / Jefferies / Motilal) & verify Screener.in 5Y CAGR, Pledge %, and Industry P/E.]")
    print("-" * 92)
    print("Annual Financials (oldest -> newest):")
    for row in rec["annual_history"]:
        print(
            f"  {row['period']} | Rev:{row['rev_cr']} Cr | PAT:{row['pat_cr']} Cr | OPM:{row['opm']}% | "
            f"ROE:{row['roe']}% | ROCE:{row['roce']}% | DE:{row['de']} | CR:{row['cr']} | DDays:{row['ddays']} | OCF:{row['ocf_cr']} Cr ({row['ocf_pct']}%)"
        )
    print("-" * 92)
    print(f"Technicals -> SMA20: {tech['sma20']} | SMA50: {tech['sma50']} | Daily RSI: {tech['daily_rsi']} | Weekly RSI: {tech['weekly_rsi']}")
    print("  Daily Patterns (last 4):", tech["daily_patterns"] or "None (Consolidation/Trend)")
    print("  Weekly Patterns (last 4):", tech["weekly_patterns"] or "None (Consolidation/Trend)")


def main() -> int:
    """CLI entrypoint for Mode A1 universe scan or Mode A2 single-stock audit."""
    parser = argparse.ArgumentParser(description="NSE Long-Term Fundamental Screener & Auditor")
    parser.add_argument("--ticker", type=str, help="Audit a specific NSE stock (Mode A2), e.g., POLYCAB or TCS.NS")
    parser.add_argument("--universe", type=str, default="nifty500", choices=["nifty50", "nifty100", "nifty200", "nifty500", "all_nse"], help="Index universe for discovery")
    parser.add_argument("--limit", type=int, default=0, help="Max constituents to scan (0 = all)")
    parser.add_argument("--top", type=int, default=12, help="Top N discovery candidates to print")
    parser.add_argument("--workers", type=int, default=12, help="Concurrent fetch workers")
    parser.add_argument("--industry-pe", type=float, default=None, help="Override Industry P/E (single-stock audit)")
    parser.add_argument("--sales-5y", type=float, default=None, help="Override 5Y Sales CAGR pct (from Screener)")
    parser.add_argument("--pat-5y", type=float, default=None, help="Override 5Y Profit CAGR pct (from Screener)")
    parser.add_argument("--prom-pct", type=float, default=None, help="Override Promoter pct (from Screener)")
    parser.add_argument("--public-pct", type=float, default=None, help="Override Public pct (from Screener)")
    parser.add_argument("--out", type=str, default=None, help="Export results to .md or .csv report file")
    parser.add_argument("--json", action="store_true", help="Print structured JSON output")
    args = parser.parse_args()

    if args.ticker:
        rec = analyze_stock(
            args.ticker,
            ind_pe_override=args.industry_pe,
            sales_5y_override=args.sales_5y,
            pat_5y_override=args.pat_5y,
            prom_pct_override=args.prom_pct,
            public_pct_override=args.public_pct,
        )
        if not rec:
            print(f"Error: Could not fetch fundamentals for {args.ticker}", file=sys.stderr)
            return 1
        if args.out:
            sc = rec["scorecard"]
            st = rec["street_targets"]
            row = [{
                "Ticker": rec["ticker"], "Name": rec["name"], "Sector": rec["sector"],
                "CMP": rec["cmp"], "P/E": rec["pe"], "Ind_PE": rec["ind_pe_assumed"],
                "PEG": rec["peg"], "P/B": rec["pb"], "Score_20": sc["total_score"],
                "S1_10": sc["stage1_score"], "S2_10": sc["stage2_score"],
                "Fair_Price": rec["fair_price"], "MoS_pct": rec["mos_pct"],
                "Target_3Y": rec["target_3y"], "Street_Mean": st.get("mean"),
                "Daily_RSI": rec["technicals"]["daily_rsi"], "Weekly_RSI": rec["technicals"]["weekly_rsi"],
            }]
            export_report(args.out, f"Fundamental Audit: {rec['name']} ({rec['ticker']})", row, [f"Stage 1 Pass: {sc['stage1_pass']} (Gate {sc['stage1_gate']})", f"Street Consensus ({st.get('analysts')} analysts): Rs {st.get('mean')} ({st.get('recommendation')})"])
        if args.json:
            print(json.dumps(rec, indent=2))
        else:
            _print_single_audit(rec)
        return 0

    constituents = fetch_nse_constituents(args.universe)
    if args.limit > 0:
        constituents = constituents[: args.limit]
    records: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(analyze_stock, item["ticker"], item["industry"]): item for item in constituents}
        for fut in as_completed(futures):
            res = fut.result()
            if res:
                records.append(res)

    passing = [r for r in records if _passes_discovery_filter(r) and r["scorecard"]["stage1_pass"]]
    passing.sort(key=lambda r: (r["scorecard"]["total_score"], r["mos_pct"] or -999), reverse=True)
    top_picks = passing[: args.top]

    if args.out:
        export_rows = [{
            "Ticker": r["ticker"], "Sector": r["sector"], "CMP": r["cmp"],
            "PE": r["pe"], "PEG": r["peg"], "Score_20": r["scorecard"]["total_score"],
            "Fair_Price": r["fair_price"], "MoS_pct": r["mos_pct"],
            "Target_3Y": r["target_3y"], "Daily_RSI": r["technicals"]["daily_rsi"],
            "Street_Mean": r["street_targets"].get("mean"),
        } for r in top_picks]
        export_report(args.out, f"NSE Long-Term Fundamental Discovery ({args.universe})", export_rows, [f"Scanned {len(records)} tickers; {len(passing)} passed discovery & Stage 1 gate."])

    if args.json:
        print(json.dumps({"scanned": len(records), "qualified": len(passing), "top": top_picks}, indent=2))
        return 0

    print(f"Scanned {len(records)} NSE tickers ({args.universe}) | Passed discovery & Stage 1 gate: {len(passing)}")
    print("-" * 115)
    print(f"{'Ticker':14s} | {'Sector':18s} | {'CMP':8s} | {'P/E':6s} | {'PEG':5s} | {'Score':7s} | {'Fair':8s} | {'MoS%':7s} | {'D-RSI':5s} | {'Consensus':10s}")
    print("-" * 115)
    for r in top_picks:
        sc = r["scorecard"]
        st = r["street_targets"]
        cons = f"Rs {st['mean']}" if st.get("mean") else "N/A"
        print(
            f"{r['ticker']:14s} | {r['sector'][:18]:18s} | {str(r['cmp']):8s} | {str(r['pe']):6s} | "
            f"{str(r['peg']):5s} | {sc['total_score']:5.2f}/20 | {str(r['fair_price']):8s} | {str(r['mos_pct']):6s}% | "
            f"{str(r['technicals']['daily_rsi']):5s} | {cons:10s}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
