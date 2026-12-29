"""TOC-Guided RHP / DRHP Deterministic Parser (PyMuPDF + pdfplumber).

Slices large 400-700 page prospectuses to relevant financial, object, and litigation pages
without dumping raw PDFs into an LLM, and computes ratios/CAGRs strictly in Python.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from typing import Any

import fitz  # PyMuPDF
import pdfplumber


TARGET_SECTIONS = {
    "financials": ["summary of financial", "restated financial", "restated consolidated", "financial information"],
    "objects": ["objects of the offer", "objects of the issue", "offer for sale"],
    "risks": ["risk factors"],
    "litigation": ["outstanding litigation", "material developments"],
}


def _find_section_pages(doc: fitz.Document) -> dict[str, list[int]]:
    """Locate page ranges via PDF TOC bookmarks, falling back to early-page keyword scan."""
    pages_by_sec: dict[str, list[int]] = {k: [] for k in TARGET_SECTIONS}
    toc = doc.get_toc(simple=True) or []
    if toc:
        for idx, (_lvl, title, pno) in enumerate(toc):
            low = str(title).lower()
            next_p = toc[idx + 1][2] if idx + 1 < len(toc) else min(len(doc), pno + 15)
            for sec, kws in TARGET_SECTIONS.items():
                if any(kw in low for kw in kws):
                    start_p = max(0, pno - 1)
                    end_p = min(len(doc), max(start_p + 1, min(next_p, start_p + 12)))
                    pages_by_sec[sec].extend(range(start_p, end_p))
    if not any(pages_by_sec.values()):
        for pno in range(min(len(doc), 120)):
            txt = doc[pno].get_text("text")[:1500].lower()
            for sec, kws in TARGET_SECTIONS.items():
                if any(kw in txt for kw in kws) and len(pages_by_sec[sec]) < 8:
                    pages_by_sec[sec].append(pno)
    return {k: sorted(set(v))[:12] for k, v in pages_by_sec.items()}


def _parse_num(cell: str | None) -> float | None:
    if not cell:
        return None
    s = str(cell).strip().replace(",", "").replace("₹", "").replace("Rs.", "")
    if not s or s in ("-", "--", "NA", "N.A."):
        return None
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    m = re.search(r"-?\d+(?:\.\d+)?", s)
    if not m:
        return None
    val = float(m.group(0))
    return -val if neg else val


def _extract_financial_series(pdf_path: str, page_indices: list[int]) -> dict[str, list[float]]:
    """Extract Revenue, PAT, EBITDA, Net Worth, Debt, and OCF series from pdfplumber tables."""
    series: dict[str, list[float]] = {
        "revenue": [],
        "pat": [],
        "ebitda": [],
        "net_worth": [],
        "total_debt": [],
        "ocf": [],
    }
    if not page_indices:
        return series
    label_map = {
        "revenue": ["revenue from operations", "total income", "total revenue"],
        "pat": ["profit after tax", "profit for the year", "profit/(loss) for the period", "net profit"],
        "ebitda": ["ebitda", "operating profit"],
        "net_worth": ["net worth", "total equity"],
        "total_debt": ["total borrowings", "total debt"],
        "ocf": ["net cash generated from operating", "cash flow from operating"],
    }
    with pdfplumber.open(pdf_path) as pdf:
        for idx in page_indices:
            if idx >= len(pdf.pages):
                continue
            for tbl in pdf.pages[idx].extract_tables() or []:
                for row in tbl:
                    if not row or not row[0]:
                        continue
                    lbl = str(row[0]).lower().strip()
                    for key, patterns in label_map.items():
                        if not series[key] and any(p in lbl for p in patterns):
                            nums = [_parse_num(c) for c in row[1:]]
                            clean = [n for n in nums if n is not None]
                            if len(clean) >= 2:
                                series[key] = clean[:4]
    return series


def parse_rhp(pdf_path: str) -> dict[str, Any]:
    """Deterministically parse an RHP/DRHP PDF into structured financials and red-flag checks."""
    if not pdf_path or not os.path.exists(pdf_path):
        return {"error": f"PDF not found: {pdf_path}", "status": "DATA_NOT_PUBLISHED"}

    doc = fitz.open(pdf_path)
    cover_text = "\n".join(doc[i].get_text("text") for i in range(min(3, len(doc))))
    is_drhp = "draft red herring prospectus" in cover_text.lower() and "red herring prospectus" not in cover_text.lower().replace("draft red herring prospectus", "")
    sec_pages = _find_section_pages(doc)

    litigation_hits = 0
    for pno in sec_pages.get("litigation", []):
        txt = doc[pno].get_text("text").lower()
        litigation_hits += txt.count("criminal") + txt.count("tax proceeding")

    doc.close()

    series = _extract_financial_series(pdf_path, sec_pages.get("financials", []))

    def _cagr(vals: list[float]) -> float | None:
        if len(vals) < 2 or vals[0] <= 0 or vals[-1] <= 0:
            return None
        return round(((vals[-1] / vals[0]) ** (1.0 / (len(vals) - 1)) - 1.0) * 100.0, 2)

    rev = series["revenue"]
    pat = series["pat"]
    ocf = series["ocf"]
    nw = series["net_worth"]
    debt = series["total_debt"]

    pat_margin = round((pat[-1] / rev[-1]) * 100.0, 2) if (rev and pat and rev[-1] > 0) else "DATA_NOT_PUBLISHED"
    ocf_to_pat = round((ocf[-1] / pat[-1]), 2) if (ocf and pat and pat[-1] > 0) else "DATA_NOT_PUBLISHED"
    de_ratio = round((debt[-1] / nw[-1]), 2) if (debt and nw and nw[-1] > 0) else "DATA_NOT_PUBLISHED"

    return {
        "source_pdf": os.path.basename(pdf_path),
        "doc_type": "DRHP" if is_drhp else "RHP",
        "preliminary_warning": "[PRELIMINARY — DRHP ONLY: Price band & final numbers pending]" if is_drhp else None,
        "section_pages": sec_pages,
        "financials": {
            "rev_cagr_pct": _cagr(rev) if rev else "DATA_NOT_PUBLISHED",
            "pat_cagr_pct": _cagr(pat) if pat else "DATA_NOT_PUBLISHED",
            "pat_margin_pct": pat_margin,
            "ocf_to_pat": ocf_to_pat,
            "debt_equity": de_ratio,
            "raw_series": series,
        },
        "red_flags": {
            "litigation_mentions": litigation_hits,
            "negative_ocf_vs_positive_pat": isinstance(ocf_to_pat, float) and ocf_to_pat < 0.6,
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Deterministic RHP/DRHP PDF Parser")
    parser.add_argument("--path", required=True)
    args = parser.parse_args()
    res = parse_rhp(args.path)
    out_path = os.path.splitext(args.path)[0] + ".json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(res, f, indent=2)
    print(json.dumps(res, indent=2))
