"""Temporary: shows the terms and layout of the Philadelphia Fed's payroll files."""

import io
import re
import time
import zipfile

import httpx
import openpyxl

from unitedstats.core.http import USER_AGENT

B = "https://www.philadelphiafed.org"
D = B + "/-/media/FRBP/Assets/Surveys-And-Data/real-time-data/data-files/"

c = httpx.Client(
    headers={"User-Agent": USER_AGENT}, timeout=120, follow_redirects=True
)


def clean(content):
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(content)) as old, zipfile.ZipFile(out, "w") as new:
        for name in old.namelist():
            if name != "docProps/core.xml":
                new.writestr(name, old.read(name))
    out.seek(0)
    return out


r = c.get(B + "/surveys-and-data/real-time-data-research/employ")
print("LINKS", re.findall(r'href="([^"]*(?:xls|pdf)[^"]*)"', r.text))
for f in ("xlsx/employMvMd.xlsx", "xlsx/employ_level_first_second_third.xlsx"):
    r = c.get(D + f)
    h = r.headers
    print("FILE", f, r.status_code, len(r.content), h.get("last-modified"), h.get("etag"))
    start = time.time()
    book = openpyxl.load_workbook(clean(r.content), data_only=True, read_only=True)
    for ws in book:
        rows = list(ws.iter_rows(values_only=True))
        print("SHEET", ws.title, len(rows), {len(x) for x in rows}, time.time() - start)
        for row in rows[:8]:
            print(row[:7], "...", row[-3:])
        print("TEXTS", {v for x in rows[1:] for v in x[1:] if isinstance(v, str)})
        if "MvMd" not in f:
            for row in rows[-20:]:
                print(row)
            continue
        print("KINDS", {type(v).__name__ for x in rows[1:] for v in x[1:]})
        heads = rows[0]
        print("HEADERS", " ".join(map(str, heads)))
        for row in rows[1:]:
            if str(row[0]) >= "2023:12":
                print("ROW", row[0], *[v for v in row[-36:]])
        # The first release and the present figure of a few well-known months.
        for m in ("1970:01", "1995:12", "1996:01", "2009:01", "2013:09", "2024:03"):
            row = next(x for x in rows if x[0] == m)
            k = next(i for i, v in enumerate(row) if i and isinstance(v, (int, float)))
            print("FIRST", m, heads[k], row[k], heads[-1], row[-1])
