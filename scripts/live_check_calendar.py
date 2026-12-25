"""Read the real release calendars, and compare the copied dates with OMB's schedule.

Exits with an error if a calendar does not read, a copied date differs from the
schedule, or the copied dates are about to run out.
"""

import asyncio
import io
import re
import sys
from datetime import timedelta

from pypdf import PdfReader

from unitedstats.calendar import client, dates
from unitedstats.core.http import get_file

# Name in the OMB schedule -> title here.
SAME = {
    "The Employment Situation": "Employment Situation",
    "Consumer Price Index": "Consumer Price Index",
    "Producer Price Indexes": "Producer Price Index",
    "Real Earnings": "Real Earnings",
    "U.S. Import and Export Price Indexes": "U.S. Import and Export Price Indexes",
    "Industrial Production and Capacity Utilization": (
        "Industrial Production and Capacity Utilization (G.17)"
    ),
    "Consumer Credit": "Consumer Credit (G.19)",
}
QUERIES = {
    "inflation": "Consumer Price Index",
    "GDP": "GDP",
    "retail sales": "Advance Monthly Sales for Retail and Food Services",
    "housing starts": "New Residential Construction",
    "jobs report": "Employment Situation",
    "¿Cuándo sale el próximo dato de inflación?": "Consumer Price Index",
    "next Fed meeting": "FOMC interest rate decision",
}


def omb_days(text: str, name: str) -> list[int] | None:
    """The day of each month, from the row that starts with `name`."""
    for match in re.finditer(re.escape(name).replace(r"\ ", r"\s+"), text):
        after = re.sub(r"\([^)]*\)", " ", text[match.end() : match.end() + 400])
        row = re.search(r"(?:\b\d{1,2}\b\s+){11}\d{1,2}\b", after)
        if row:
            return [int(day) for day in row[0].split()]
    return None


async def main() -> None:
    problems = []

    def check(what: str, good: bool, found: object) -> None:
        print("ok  " if good else "FAIL", what, found)
        if not good:
            problems.append(what)

    for agency in ("bea", "census"):
        releases = (await client.read(agency)).releases
        print(f"\n{agency}: {len(releases)} releases")
        ahead = [r for r in releases if r.date >= client.today().isoformat()]
        for release in sorted(ahead, key=lambda r: r.date)[:25]:
            print("    ", release.date, release.time, release.title, release.period)
        check(f"{agency} has releases ahead", len(ahead) > 5, len(ahead))

    print()
    for query, title in QUERIES.items():
        result = await client.get_calendar(query, None, None, None)
        for release in result.releases[:4]:
            print("    ", release.date, release.title, "|", release.period)
        found = [r.title for r in result.releases]
        check(query, any(t.startswith(title) for t in found), found[:3])
        check(
            f"{query}: no calendar missing", "missing" not in str(result.warnings), ""
        )

    print()
    content = (await get_file(dates.OMB_SCHEDULE)).content
    text = "\n".join(
        page.extract_text() for page in PdfReader(io.BytesIO(content)).pages
    )
    copied = {series.title: series for series in (*dates.BLS, *dates.FRB)}
    for name, title in SAME.items():
        ours = [day.day for day, _ in copied[title].releases()]
        theirs = omb_days(text, name)
        check(f"{title} as in the OMB schedule", ours == theirs, theirs)

    left = dates.COPIED_UNTIL - client.today()
    check("copied dates last two months more", left > timedelta(days=60), left)
    if problems:
        sys.exit("FAILED: " + "; ".join(problems))
    print("OK")


asyncio.run(main())
