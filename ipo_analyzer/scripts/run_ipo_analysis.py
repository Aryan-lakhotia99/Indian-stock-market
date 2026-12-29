"""Master CLI Entrypoint for Indian IPO Intelligence (`ipo_analyzer`)."""

from __future__ import annotations

import argparse
import json
import os
import sys

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
if CURRENT_DIR not in sys.path:
    sys.path.insert(0, CURRENT_DIR)

from fetch_ipo_data import IPODataFetcher
from parse_anchor import parse_anchor
from parse_rhp import parse_rhp
from score_ipo import score_ipo
from sme_risk import SMEIssue, compute_sme_risk_score


def run_full_analysis(company_name: str | None = None, rhp_pdf: str | None = None, anchor_pdf: str | None = None) -> dict:
    fetcher = IPODataFetcher()
    ipos = fetcher.get_upcoming_ipos()

    ipo = None
    if company_name:
        ipo = next((i for i in ipos if company_name.lower() in i["company"].lower()), None)
        if not ipo:
            ipo = {
                "company": company_name,
                "ipo_type": "Mainboard",
                "status": "MANUAL_OR_NOT_IN_LIVE_LIST",
            }
    elif ipos:
        ipo = ipos[0]
    else:
        return {"error": "DATA_NOT_PUBLISHED: No live IPOs found and no --company provided."}

    rhp_path = rhp_pdf or fetcher.download_pdf(ipo.get("rhp_url"), f"{ipo['company'].replace(' ', '_')}.pdf") or fetcher.find_manual_pdf(ipo["company"], "rhp")
    anchor_path = anchor_pdf or fetcher.download_pdf(ipo.get("anchor_url"), f"{ipo['company'].replace(' ', '_')}_anchor.pdf") or fetcher.find_manual_pdf(ipo["company"], "anchor")

    rhp_data = parse_rhp(rhp_path) if rhp_path else {"status": "DATA_NOT_PUBLISHED"}
    anchor_data = parse_anchor(anchor_path) if anchor_path else {"status": "DATA_NOT_PUBLISHED"}

    sme_data = None
    if "SME" in str(ipo.get("ipo_type", "")).upper():
        size = ipo.get("issue_size_cr")
        size_f = float(size) if isinstance(size, (int, float)) else 25.0
        sme_data = compute_sme_risk_score(
            SMEIssue(
                company=ipo["company"],
                exchange=ipo.get("exchange", "NSE Emerge"),
                issue_size_cr=size_f,
                promoter_holding_pre_pct=75.0,
                promoter_holding_post_pct=65.0,
                public_float_cr=size_f,
                company_age_years=4.0,
                is_profitable=True,
                lot_size_shares=int(ipo.get("lot_size")) if isinstance(ipo.get("lot_size"), int) else 1000,
                price_band_low=0.0,
                price_band_high=0.0,
                min_ticket_inr=130000.0,
            )
        )

    report = {
        "ipo_details": ipo,
        "ipo_type": ipo.get("ipo_type", "Mainboard"),
        "financials": rhp_data.get("financials") if isinstance(rhp_data, dict) else {},
        "red_flags": rhp_data.get("red_flags") if isinstance(rhp_data, dict) else {},
        "anchor_score": anchor_data,
        "subscription": ipo.get("subscription") or {},
        "sme_risk": sme_data,
    }
    report["scoring"] = score_ipo(report)
    report["final_verdict"] = report["scoring"]["verdict"]

    out_file = os.path.join(fetcher.cache_dir, f"{ipo['company'].replace(' ', '_')}_report.json")
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, default=str)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Indian IPO Analyzer CLI")
    parser.add_argument("--company", type=str, help="Company name to analyze")
    parser.add_argument("--rhp", type=str, help="Optional path to local RHP/DRHP PDF")
    parser.add_argument("--anchor", type=str, help="Optional path to local Anchor PDF")
    args = parser.parse_args()
    print(json.dumps(run_full_analysis(args.company, args.rhp, args.anchor), indent=2, default=str))
