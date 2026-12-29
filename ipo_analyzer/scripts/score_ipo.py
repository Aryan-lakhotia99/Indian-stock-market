import json
import argparse

def score_ipo(json_data_path):
    """Deterministic 100-point rubric for IPO verdict."""
    with open(json_data_path, "r") as f:
        data = json.load(f)
    
    # Simple scoring logic
    score = 50 
    if float(data["financials"]["pat_margin"].strip('%')) > 10:
        score += 20
    
    verdict = "NEUTRAL"
    if score > 70:
        verdict = "APPLY"
    elif score < 40:
        verdict = "AVOID"
    
    return {"score": score, "verdict": verdict}

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", required=True)
    args = parser.parse_args()
    
    print(score_ipo(args.json))
