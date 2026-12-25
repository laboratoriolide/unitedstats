"""Print how each table of the poverty and insurance reports is laid out."""
import asyncio
from io import BytesIO

from openpyxl import load_workbook

from unitedstats.census import constants
from unitedstats.core.http import get_file

URLS = [f"{constants.POVERTY_FILES}/{n}.xlsx" for n in constants.POVERTY_TABLES] + [
    f"{constants.INSURANCE_FILES}/table{n}.xlsx" for n in range(1, 9)
]


async def main() -> None:
    for url in URLS:
        try:
            content, *_ = await get_file(url)
            book = load_workbook(BytesIO(content), rich_text=True)
        except Exception as exc:
            print("==", url, repr(exc))
            continue
        print("==", url, [(s.title, s.dimensions, s.sheet_state) for s in book.worksheets])
        sheet = book.worksheets[0]
        spans = sorted(str(r) for r in sheet.merged_cells.ranges if r.min_row < 9)
        print("  merged:", spans[:30])
        for row in sheet.iter_rows(min_row=1, max_row=10, max_col=8):
            print("  ", [str(c.value)[:60] for c in row if c.value is not None])
        text = [
            c.row
            for c in sheet["A"]
            if c.value is not None
            and all(o.value is None for o in sheet[c.row][1:])
        ]
        print("  rows with only a label:", text[:40])
        odd = {
            c.value[:20]
            for r in sheet.iter_rows(min_row=8, min_col=2)
            for c in r
            if isinstance(c.value, str)
        }
        print("  text among values:", sorted(odd)[:15])
        print("  formats:", sorted({c.number_format for r in sheet.iter_rows(min_row=8, min_col=2) for c in r})[:12])


asyncio.run(main())
