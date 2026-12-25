"""Temporary: print how each year's SAIPE file is laid out."""

import hashlib

import httpx
import xlrd

BASE = "https://www2.census.gov/programs-surveys/saipe/datasets"
before: dict = {}
for year in [1989, 1993, *range(1995, 2026)]:
    found = None
    for name in (f"est{year % 100:02}all.xls", f"est{year % 100:02}ALL.xls"):
        url = f"{BASE}/{year}/{year}-state-and-county/{name}"
        reply = httpx.get(url, timeout=60)
        if reply.status_code == 200:
            found = reply
            break
        print(year, name, reply.status_code)
    if not found:
        continue
    book = xlrd.open_workbook(file_contents=found.content)
    sheet = book.sheet_by_index(0)
    print("=====", year, url, len(found.content), found.headers.get("last-modified"))
    print(book.sheet_names(), sheet.nrows, sheet.ncols)
    start = next(
        n for n in range(20) if str(sheet.row_values(n)[3]).strip() == "United States"
    )
    heading = [
        [str(v).strip() for v in sheet.row_values(n)] for n in range(start)
    ]
    mark = hashlib.md5(repr(heading[-1]).encode()).hexdigest()[:6]
    print("start", start, "heading", mark)
    for row in heading:
        if year in (1989, 2003, 2004, 2005, 2012, 2024, 2025) or len(set(row)) < 4:
            print("   ", [v for v in row if v] if len(set(row)) < 4 else row)
    print("  US", sheet.row_values(start))
    rows = [sheet.row_values(n) for n in range(start + 1, sheet.nrows)]
    print("  state", rows[0])
    print("  county", rows[1])
    print("  last", rows[-1])
    print("  types", {type(v).__name__ + str(i) for r in rows for i, v in enumerate(r[:2])})
    print("  texts", {str(v) for r in rows for v in r[4:] if isinstance(v, str)})
    odd = [r[:5] for r in rows if any(isinstance(v, str) for v in r[4:25])]
    print("  rows with text in a county column", odd[:4], len(odd))
    places = {
        (str(r[0]).split(".")[0].zfill(2), str(r[1]).split(".")[0].zfill(3)): r[3]
        for r in rows
    }
    print("  places", len(places), "states", sum(c == "000" for _, c in places))
    if before:
        gone = {k: v for k, v in before.items() if k not in places}
        new = {k: v for k, v in places.items() if k not in before}
        print("  gone", dict(list(gone.items())[:14]), len(gone))
        print("  new", dict(list(new.items())[:14]), len(new))
    before = places
