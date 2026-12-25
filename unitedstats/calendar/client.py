"""Read the agencies' release calendars, and pick the releases of a question."""

import re
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from html.parser import HTMLParser
from typing import Literal, NamedTuple
from zoneinfo import ZoneInfo

from unitedstats.bls.constants import NOTICE as BLS_NOTICE
from unitedstats.calendar import dates
from unitedstats.calendar.schemas import CalendarResult, Release
from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, UpstreamError, UpstreamUnavailable
from unitedstats.core.http import get_file
from unitedstats.core.models import Provenance
from unitedstats.core.search import query_words, words

Agency = Literal["bls", "bea", "census", "frb"]

EASTERN = ZoneInfo("America/New_York")
CACHE_SECONDS = 6 * 60 * 60
BEA_FILE = "https://www.bea.gov/news/schedule/ics/online-calendar-subscription.ics"
CENSUS_PAGE = "https://www.census.gov/economic-indicators/calendar-listview.html"
MAX_RELEASES = 40
MAX_FOUND = 8
DEFAULT_DAYS = 14
# With a topic, look ahead far enough to find a yearly release.
SEARCH_DAYS = 400

AGENCIES: dict[Agency, str] = {
    "bls": "U.S. Bureau of Labor Statistics",
    "bea": "U.S. Bureau of Economic Analysis",
    "census": "U.S. Census Bureau",
    "frb": "Board of Governors of the Federal Reserve System",
}
COPIED: frozenset[Agency] = frozenset({"bls", "frb"})

# Start of a title -> the words people use for it.
EVERYDAY = {
    "Consumer Price Index": "cpi inflation cost living price",
    "Employment Situation": "jobs report payroll unemployment rate jobless nonfarm",
    "Producer Price Index": "ppi wholesale inflation",
    "Job Openings": "jolts vacancy quits layoffs hires",
    "Employment Cost Index": "eci wage labor cost",
    "Real Earnings": "wage",
    "Usual Weekly Earnings": "wage",
    "Occupational Employment": "wage by occupation oews",
    "County Employment": "qcew",
    "GDP": "gross domestic product economic growth economy",
    "Gross Domestic Product": "gdp economic growth economy",
    "Personal Income and Outlays": "pce inflation consumer spending price index",
    "Advance Monthly Sales for Retail": "retail sales",
    "New Residential Construction": "housing starts building permits",
    "New Residential Sales": "new home sales house",
    "U.S. International Trade": "trade deficit exports imports balance",
    "FOMC": "fed federal funds reserve meeting rate cut hike policy",
    "Industrial Production": "factory output manufacturing",
    "Consumer Credit": "credit card debt loans",
}
# Words of a question about dates that do not say which release it is about.
COMMON = frozenset(
    words(
        """
        next release released releases releasing date dates calendar schedule scheduled
        upcoming publish published publication come coming out new report data figure
        figures number numbers official week month today tomorrow latest due time
        cuando sale salen proximo proxima fecha dato datos calendario publica publican
        publicacion publicaciones informe cifra
        """
    )
)


class Source(NamedTuple):
    releases: list[Release]
    read_at: datetime


def parse_ics(content: bytes) -> list[Release]:
    # A line that starts with a space continues the one before.
    text = re.sub(r"\r?\n[ \t]", "", content.decode("utf-8-sig"))
    found = []
    for event in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", text, re.DOTALL):
        fields = dict(re.findall(r"^([A-Z]+)[^:\r\n]*:(.*?)\r?$", event, re.MULTILINE))
        title = re.sub(r"\\([,;\\])", r"\1", fields["SUMMARY"]).strip()
        start = datetime.strptime(fields["DTSTART"], "%Y%m%dT%H%M%SZ")
        local = start.replace(tzinfo=UTC).astimezone(EASTERN)
        found.append(
            Release(
                title=title,
                agency=AGENCIES["bea"],
                date=f"{local:%Y-%m-%d}",
                time=f"{local:%H:%M}",
                period=None,
                source="https://www.bea.gov/news/schedule",
            )
        )
    if not found:
        raise ValueError("no events")
    return found


class _Rows(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[str]] = []
        self.in_cell = False

    def handle_starttag(self, tag: str, attrs: object) -> None:
        if tag == "tr":
            self.rows.append([])
        elif tag == "td" and self.rows:
            self.rows[-1].append("")
            self.in_cell = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "td":
            self.in_cell = False

    def handle_data(self, data: str) -> None:
        if self.in_cell:
            self.rows[-1][-1] += data


def parse_census(content: bytes) -> list[Release]:
    page = _Rows()
    page.feed(content.decode("utf-8", errors="replace"))
    found = []
    for row in page.rows:
        cells = [" ".join(cell.split()) for cell in row]
        if len(cells) < 4:
            continue
        try:
            day = datetime.strptime(cells[1], "%B %d, %Y")
            time = datetime.strptime(cells[2], "%I:%M %p")
        except ValueError:
            continue
        found.append(
            Release(
                title=cells[0],
                agency=AGENCIES["census"],
                date=f"{day:%Y-%m-%d}",
                time=f"{time:%H:%M}",
                period=cells[3],
                source=CENSUS_PAGE,
            )
        )
    if not found:
        raise ValueError("no releases")
    return found


def _copied(agency: Agency) -> Source:
    groups = (
        [(dates.BLS, dates.BLS_PAGE)]
        if agency == "bls"
        else [(dates.FRB, dates.OMB_SCHEDULE), (dates.FOMC, dates.FOMC_PAGE)]
    )
    releases = [
        Release(
            title=series.title,
            agency=AGENCIES[agency],
            date=day.isoformat(),
            time=series.time,
            period=period,
            source=page,
        )
        for group, page in groups
        for series in group
        for day, period in series.releases()
    ]
    return Source(releases, datetime.combine(dates.COPIED_ON, datetime.min.time(), UTC))


async def _download(
    url: str, parse: Callable[[bytes], list[Release]], page: bool
) -> Source:
    kept: Source | None = cache.get(url)
    if kept is None:
        content, read_at, _ = await get_file(url, page=page)
        try:
            kept = Source(parse(content), read_at)
        except (LookupError, ValueError) as exc:
            raise UpstreamError(f"{url} is not laid out as expected: {exc}") from exc
        cache.put(url, kept, CACHE_SECONDS)
    return kept


async def read(agency: Agency) -> Source:
    if agency == "bea":
        return await _download(BEA_FILE, parse_ics, False)
    if agency == "census":
        return await _download(CENSUS_PAGE, parse_census, True)
    return _copied(agency)


def _everyday(title: str) -> str:
    return " ".join(v for k, v in EVERYDAY.items() if title.startswith(k))


def matching(releases: list[Release], query: str) -> list[Release]:
    """The releases that have the most words of the question."""
    # Job openings are a report on jobs too, but not the one people call that.
    query = re.sub(r"\bjobs? (report|numbers|data)\b", "payroll", query.lower())
    wanted = {word for word in query_words(query) if word not in COMMON}
    if not wanted:
        return releases
    scores = {
        title: len(wanted & set(words(f"{title} {_everyday(title)}")))
        for title in {release.title for release in releases}
    }
    best = max(scores.values(), default=0)
    return [r for r in releases if best and scores[r.title] == best]


def today() -> date:
    return datetime.now(EASTERN).date()


async def get_calendar(
    query: str | None, agency: Agency | None, from_date: str | None, days: int | None
) -> CalendarResult:
    now = today()
    try:
        start = date.fromisoformat(from_date) if from_date else now
    except ValueError as exc:
        raise InvalidInput("from_date must be a date such as 2027-01-13.") from exc
    end = start + timedelta(days=days or (SEARCH_DAYS if query else DEFAULT_DAYS))
    chosen: list[Agency] = [agency] if agency else [*AGENCIES]
    releases: list[Release] = []
    warnings = []
    read_at = []
    for name in chosen:
        try:
            source = await read(name)
        except (UpstreamError, UpstreamUnavailable) as exc:
            # The other calendars still answer, unless this is the one asked for.
            if agency:
                raise
            warnings.append(f"{AGENCIES[name]} is missing: {exc}")
            continue
        releases += source.releases
        if name not in COPIED:
            read_at.append(source.read_at)
    in_range = [r for r in releases if start.isoformat() <= r.date <= end.isoformat()]
    found = sorted(
        matching(in_range, query) if query else in_range,
        key=lambda r: (r.date, r.time or "", r.title),
    )
    shown = found[: MAX_FOUND if query else MAX_RELEASES]
    agencies = {release.agency for release in shown}
    if any(AGENCIES[name] in agencies for name in COPIED):
        warnings.append(
            f"The BLS and Federal Reserve dates were copied from official calendars on "
            f"{dates.COPIED_ON}. An agency can move a release: for a date that matters, "
            "give the link in `source` too."
        )
    if end > dates.COPIED_UNTIL and set(chosen) & COPIED:
        warnings.append(
            f"The BLS and Federal Reserve dates end on {dates.COPIED_UNTIL}."
        )
    if any(release.title.startswith("FOMC") for release in shown):
        warnings.append(
            "The Fed calls each meeting date tentative until the meeting before it "
            "confirms it."
        )
    if not shown:
        warnings.append(
            "No release matched in these dates. Only BLS, BEA, Census economic "
            "indicators and the main Federal Reserve releases are covered. Do not "
            "guess a date."
        )
    return CalendarResult(
        today=now.isoformat(),
        from_date=start.isoformat(),
        to_date=end.isoformat(),
        releases=shown,
        left_out=len(found) - len(shown),
        citation="; ".join(
            dict.fromkeys(f"{r.agency}, release calendar, {r.source}" for r in shown)
        ),
        warnings=warnings,
        provenance=Provenance(
            source="release-calendars",
            url=BEA_FILE if agency == "bea" else CENSUS_PAGE,
            queried_at=min(read_at, default=datetime.now(UTC)),
            cached=False,
            notice=BLS_NOTICE if AGENCIES["bls"] in agencies else None,
        ),
    )
