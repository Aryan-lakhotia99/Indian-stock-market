import argparse
import json
import sys
import os

# Add the scripts folder itself to path so sibling imports work
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fetch_ipo_data import IPODataFetcher
from parse_rhp import parse_rhp
from parse_anchor import parse_anchor

def run_full_analysis(company_name=None):
    fetcher = IPODataFetcher()
    
    if company_name:
        print(f"Searching for IPO: {company_name}...")
        # Logic to find specific IPO from the list
        ipos = fetcher.get_upcoming_ipos()
        ipo = next((i for i in ipos if company_name.lower() in i["company"].lower()), None)
        if not ipo:
            return {"error": f"IPO {company_name} not found."}
    else:
        print("Fetching latest IPO list...")
        ipos = fetcher.get_upcoming_ipos()
        if not ipos:
            return {"error": "No IPOs found."}
        ipo = ipos[0] # Default to first IPO

    print(f"Analyzing: {ipo['company']}")
    
    # Download RHP
    rhp_path = fetcher.download_pdf(ipo.get("rhp_url"), f"{ipo['company'].replace(' ', '_')}.pdf")
    
    analysis_report = {
        "ipo_details": ipo,
        "financials": None,
        "anchor_score": None,
        "final_verdict": None
    }

    if rhp_path:
        analysis_report["financials"] = parse_rhp(rhp_path)
    
    # Placeholder for anchor analysis if URL provided
    if ipo.get("anchor_url"):
        anchor_path = fetcher.download_pdf(ipo["anchor_url"], f"{ipo['company'].replace(' ', '_')}_anchor.pdf")
        if anchor_path:
            analysis_report["anchor_score"] = parse_anchor(anchor_path)

    # Placeholder for final scoring logic
    if analysis_report["financials"]:
        analysis_report["final_verdict"] = "NEUTRAL (PENDING FULL SCORING)"
    
    output_file = f"ipo_analyzer/cache/{ipo['company'].replace(' ', '_')}_report.json"
    with open(output_file, "w") as f:
        json.dump(analysis_report, f, indent=2)
        
    print(f"Analysis complete. Report saved to {output_file}")
    return analysis_report

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Indian IPO Analyzer")
    parser.add_argument("--company", type=str, help="Name of the company to analyze")
    args = parser.parse_args()
    
    report = run_full_analysis(args.company)
    print(json.dumps(report, indent=2))
