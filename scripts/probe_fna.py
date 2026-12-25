"""Temporary: shows the layout of the older SNAP workbooks."""

import io
import re
import zipfile
from collections import Counter

import httpx
import xlrd
from openpyxl import load_workbook

from unitedstats.core.http import USER_AGENT

URL = "https://www.fna.usda.gov/sites/default/files/resource-files/snap-zip-fy69tocurrent-12.zip"
client = httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=120, follow_redirects=True)
archive = zipfile.ZipFile(io.BytesIO(client.get(URL).content))


def sheets(name):
    content = archive.read(name)
    if name.endswith(".xlsx"):
        book = load_workbook(io.BytesIO(content), data_only=True)
        return {s.title: [list(r) for r in s.iter_rows(values_only=True)] for s in book}
    book = xlrd.open_workbook(file_contents=content)
    return {s.name: [s.row_values(i) for i in range(s.nrows)] for s in book.sheets()}


def short(row):
    while row and row[-1] in (None, ""):
        row = row[:-1]
    return row


first = sheets(archive.namelist()[0])
for name, rows in first.items():
    print("=====1969", name, len(rows))
    for r in [short(r) for r in rows if short(r)][:45] + [["..."]] + [short(r) for r in rows if short(r)][-30:]:
        print(r)
seen = Counter()
for name in sorted(archive.namelist()[1:]):
    book = sheets(name)
    print("=====", name, {k: len(v) for k, v in book.items()})
    labels, notes = [], []
    for title, rows in book.items():
        for r in rows:
            r = short(r)
            if not r:
                continue
            if len(r) == 1 or all(c in (None, "") for c in r[1:]):
                (labels if len(str(r[0])) < 45 else notes).append(str(r[0]))
            elif not re.match(r"[A-Z][a-z]{2} \d{4}$|Total$", str(r[0])):
                notes.append(str(r))
    print("labels", labels)
    for n in notes:
        if not seen[n]:
            print("note", n[:600])
        seen[n] += 1
    if name in ("FY89.xls", "FY04.xls", "FY19.xls"):
        rows = next(iter(book.values()))
        for r in rows[:24]:
            print(r)
        for r in list(book.values())[-1]:
            print(r)
