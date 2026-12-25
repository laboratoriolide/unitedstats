"""Temporary: shows the terms and layout of the Philadelphia Fed's payroll files."""

import html
import io
import re

import httpx
import openpyxl

from unitedstats.core.http import USER_AGENT

B = "https://www.philadelphiafed.org"
D = B + "/-/media/FRBP/Assets/Surveys-And-Data/real-time-data/data-files/"

c = httpx.Client(
    headers={"User-Agent": USER_AGENT}, timeout=120, follow_redirects=True
)
r = c.get(B + "/robots.txt")
print("ROBOTS", r.status_code, r.text[:3000])
r = c.get(B + "/about-us/privacy-notice")
print("TERMS", r.status_code)
t = re.sub(r"<(script|style).*?</\1>", "", r.text, flags=re.S)
t = html.unescape(re.sub(r"<[^>]+>", "\n", t))
print(re.sub(r"\s*\n\s*", "\n", t)[:14000])
for f in (
    "xlsx/employMvMd.xlsx",
    "xlsx/employ_level_first_second_third.xlsx",
    "documentation/Release_-Dates-Employment_Situation-BLS.xls",
):
    r = c.get(D + f)
    print("FILE", f, r.status_code, len(r.content), dict(r.headers))
    if not f.endswith("xlsx") or r.status_code != 200:
        continue
    for ws in openpyxl.load_workbook(io.BytesIO(r.content), data_only=True):
        rows = list(ws.iter_rows(values_only=True))
        print("SHEET", ws.title, ws.dimensions)
        for row in rows[:9]:
            print(row[:6], "...", row[-4:])
        for row in rows[-28:]:
            print(row[:3], "...", row[-16:])
        print("HEADERS", len(rows[0]), rows[0][-30:])
        print("TEXTS", {v for row in rows[1:] for v in row[1:] if isinstance(v, str)})
