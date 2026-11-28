"""Parse IHMCL 'VC Wise Monthly ETC FASTag' PDFs into one tidy parquet.

Usage: python -I scripts/parse_ihmcl.py data/raw/ihmcl data/processed/fastag_vc_monthly.parquet
Output: one row per (month, plaza, vehicle_class) with count and amount (INR).
"""
import re
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
import pdfplumber

CLASSES = ["CAR_JEEP", "LCV", "BUS_TRUCK", "3_AXLE", "4_6_AXLE", "OSV"]
MONTH_RE = re.compile(r"Month of\s+([A-Za-z]+)\s*[-, ]?\s*(\d{4})")


def num(s):
    s = (s or "").replace(" ", "").replace(",", "").replace("\n", "")
    return 0 if s in ("", "-") else int(float(s))


def parse_month(text):
    m = MONTH_RE.search(text or "")
    if not m:
        return None
    return datetime.strptime(f"{m.group(1)[:3]} {m.group(2)}", "%b %Y").date().replace(day=1)


def parse_pdf(path):
    rows, header, month = [], None, None
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            month = month or parse_month(page.extract_text())
            for table in page.extract_tables():
                for r in table:
                    cells = [(c or "").strip() for c in r]
                    if "PLAZA_NAME" in cells:
                        header = [c.replace("-", "_") for c in cells]  # Sep 2026 file says "4-6_AXLE_CNT"
                        continue
                    if not header or not cells[0] or len(cells) != len(header):
                        continue
                    rec = dict(zip(header, cells))
                    if "CAR_JEEP_CNT" not in rec:
                        continue
                    missing = [f"{vc}_CNT" for vc in CLASSES if f"{vc}_CNT" not in rec]
                    assert not missing, f"{path.name}: header lacks {missing}"  # never silently read 0
                    for vc in CLASSES:
                        rows.append({
                            "month": month, "plaza_name": rec["PLAZA_NAME"].replace("\n", " "),
                            "piu": rec.get("PIU", ""), "ro": rec.get("RO", ""),
                            "vehicle_class": vc,
                            "count": num(rec.get(f"{vc}_CNT")), "amount": num(rec.get(f"{vc}_AMT")),
                            "total_cnt_reported": num(rec.get("TOTAL_CNT")),
                            "total_amt_reported": num(rec.get("TOTAL_AMT")),
                            "source_file": path.name,
                        })
    return rows, header


def main(src, out):
    all_rows = []
    for f in sorted(Path(src).rglob("*.pdf")):
        rows, header = parse_pdf(f)
        print(f"{f.name:45s} month={rows[0]['month'] if rows else None} rows={len(rows)}"
              + ("" if rows else f"  SKIPPED header={header}"))
        all_rows += rows
    df = pd.DataFrame(all_rows)
    # same month can appear in two files (re-uploads); keep the first copy
    df = df.drop_duplicates(["month", "plaza_name", "piu", "vehicle_class"])
    # integrity check: class columns must sum to the reported total
    g = df.groupby(["month", "plaza_name", "piu"]).agg(
        c=("count", "sum"), a=("amount", "sum"),
        tc=("total_cnt_reported", "first"), ta=("total_amt_reported", "first"))
    bad = g[(g.c != g.tc) | ((g.a - g.ta).abs() > 1)]
    print(f"\nrows={len(df)} plaza-months={len(g)} months={df.month.nunique()} "
          f"plazas={df.plaza_name.nunique()} total-mismatch plaza-months={len(bad)}")
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out, index=False)  # reported totals kept for integrity checks


if __name__ == "__main__":
    main(*sys.argv[1:3])
