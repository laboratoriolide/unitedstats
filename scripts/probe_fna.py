"""Temporary: shows whether the USDA nutrition site answers, and its files' layout."""

import io
import re
import zipfile

import httpx
from openpyxl import load_workbook

from unitedstats.core.http import USER_AGENT

SITE = "https://www.fna.usda.gov"
client = httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=120, follow_redirects=True)
for old in ("https://www.fns.usda.gov", SITE):
    r = client.get(old + "/pd/supplemental-nutrition-assistance-program-snap")
    print(r.status_code, r.url, r.headers.get("location"), len(r.content))
text = re.sub(r"(?s)<(script|style).*?</\1>", "", r.text)
for href in sorted(set(re.findall(r'href="([^"]*resource-files[^"]*)"', text))):
    print(href)
for href in sorted(set(re.findall(r'href="([^"]*(?:polic|disclaim|terms)[^"]*)"', text))):
    print("policy", href)
print(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text))[1500:9000])
i=text.find("snap-annualsummary"); print(text[i-1500:i+3500])


def dump(name, content, rows):
    try:
        book = load_workbook(io.BytesIO(content), data_only=True)
    except Exception as e:
        print("cannot read", name, repr(e), content[:8])
        return
    print("=====", name, book.sheetnames)
    for sheet in book.worksheets:
        print("---", sheet.title, sheet.dimensions, sheet.sheet_state)
        lines = [r for r in sheet.iter_rows(values_only=True) if any(c is not None for c in r)]
        for line in lines[:rows] + [("...",)] + lines[rows:][-6:]:
            print(line)


for stem, rows in (
    ("annualsummary", 80),
    ("4fymonthly", 75),
    ("persons", 65),
    ("households", 12),
    ("benefits", 65),
):
    href = re.search(rf'href="([^"]*snap-{stem}-\d+\.xlsx)"', text)
    if not href:
        print("no link", stem)
        continue
    r = client.get(httpx.URL(SITE).join(href[1]))
    print(r.status_code, r.url, [(h.status_code, h.headers["location"]) for h in r.history], r.headers.get("last-modified"), len(r.content))
    dump(stem, r.content, rows)
href = re.search(r'href="([^"]*snap-zip-fy69[^"]*\.zip)"', text)
r = client.get(httpx.URL(SITE).join(href[1]))
print(r.status_code, r.url, [(h.status_code, h.headers["location"]) for h in r.history], r.headers.get("last-modified"), len(r.content))
archive = zipfile.ZipFile(io.BytesIO(r.content))
for i in archive.infolist():
    print(i.filename, i.file_size)
names = [n for n in archive.namelist() if n.lower().endswith((".xls", ".xlsx"))]
for n in (names[0], names[len(names) // 2], names[-2], names[-1]):
    dump(n, archive.read(n), 22)
