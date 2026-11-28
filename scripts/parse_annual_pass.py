"""Parse IHMCL monthly FASTag Annual Pass PDFs (trips per plaza) into parquet.

Usage: python -I scripts/parse_annual_pass.py data/raw/ihmcl/annual_pass data/processed/annual_pass_monthly.parquet
"""
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
import pdfplumber


def num(s):
    s = (s or "").replace(",", "").replace(" ", "")
    return 0 if s in ("", "-") else int(float(s))


def parse_month(s):
    # 2026 files: "Aug-26"; 2025 files: "Dec-25" or "15–31 Aug 2025" (pass launched 15 Aug 2025)
    try:
        return datetime.strptime(s, "%b-%y").date()
    except ValueError:
        return datetime.strptime(" ".join(s.split()[-2:])[:3] + s[-4:], "%b%Y").date()


def main(src, out):
    rows = []
    for f in sorted(Path(src).glob("*.pdf")):
        n = 0
        with pdfplumber.open(f) as pdf:
            for page in pdf.pages:
                for table in page.extract_tables():
                    for r in table:
                        c = [(x or "").strip().replace("\n", " ") for x in r]
                        if len(c) not in (5, 7) or not c[0] or c[0].startswith("Month"):
                            continue
                        try:
                            month = parse_month(c[0])
                        except ValueError:
                            continue  # grand-total or stray rows
                        # total trips is always the last column
                        rows.append({"month": month, "plaza_name": c[1], "piu": c[2], "ro": c[3],
                                     "ap_trips": num(c[-1]), "source_file": f.name})
                        n += 1
        print(f"{f.name:40s} rows={n}")
    df = pd.DataFrame(rows).drop_duplicates(["month", "plaza_name"])
    print(f"rows={len(df)} months={sorted(df.month.astype(str).unique())}")
    df.to_parquet(out, index=False)


if __name__ == "__main__":
    main(*sys.argv[1:3])
