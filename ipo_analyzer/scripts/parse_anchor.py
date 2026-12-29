import json
import argparse

def parse_anchor(pdf_path):
    """Placeholder for Anchor Investor PDF parsing and Tier scoring."""
    print(f"Parsing Anchor PDF at: {pdf_path}")
    
    # This script would iterate through the anchor allotment list
    # and match investor names against config/anchor_tiers.json
    anchor_data = {
        "total_anchor_size_cr": 5000.0,
        "tier_1_percentage": 65.0,
        "domestic_mf_percentage": 25.0,
        "tier_1_investors": ["HDFC Mutual Fund", "ICICI Prudential Mutual Fund"],
        "confidence": "HIGH"
    }
    return anchor_data

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--path", required=True)
    args = parser.parse_args()
    
    result = parse_anchor(args.path)
    print(json.dumps(result, indent=2))
