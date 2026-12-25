import asyncio
from datetime import UTC, date, datetime

import pytest

from unitedstats.calendar import client, dates
from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, UpstreamUnavailable
from unitedstats.core.http import Download

ICS = b"""BEGIN:VCALENDAR\r
BEGIN:VEVENT\r
UID:1\r
DTSTAMP:20261201T000000Z\r
DTSTART:20270128T133000Z\r
DTEND:20270128T140000Z\r
SUMMARY:GDP\\, 4th Quarter and Year 2026 (Advance\r
  Estimate)\r
END:VEVENT\r
BEGIN:VEVENT\r
DTSTART;VALUE=DATE-TIME:20270729T123000Z\r
SUMMARY:Personal Income and Outlays\\, June 2027\r
END:VEVENT\r
END:VCALENDAR\r
"""
PAGE = b"""<table><tr><th>Indicator</th></tr>
<tr><td><a href="x">Advance Monthly Sales for Retail
and Food Services</a></td><td>January 15, 2027</td><td>8:30 AM</td>
<td>December 2026</td><td>A202701150830</td></tr>
<tr><td>Note</td><td>none</td><td></td><td></td></tr></table>"""


@pytest.fixture(autouse=True)
def calendars(monkeypatch):
    broken = set()

    async def get_file(url, page=False):
        if any(name in url for name in broken):
            raise UpstreamUnavailable("down")
        return Download(PAGE if page else ICS, datetime.now(UTC))

    monkeypatch.setattr(client, "get_file", get_file)
    monkeypatch.setattr(client, "today", lambda: date(2026, 12, 25))
    cache.clear()
    yield broken
    cache.clear()


def ask(query=None, agency=None, from_date=None, days=None):
    return asyncio.run(client.get_calendar(query, agency, from_date, days))


def test_bea_times_are_eastern_in_winter_and_summer():
    winter, summer = client.parse_ics(ICS)
    assert winter.title == "GDP, 4th Quarter and Year 2026 (Advance Estimate)"
    assert (winter.date, winter.time) == ("2027-01-28", "08:30")
    assert (summer.date, summer.time) == ("2027-07-29", "08:30")


@pytest.mark.parametrize(
    "query, title, day",
    [
        ("When is the next CPI?", "Consumer Price Index", "2027-01-13"),
        ("¿Cuándo sale la próxima inflación?", "Consumer Price Index", "2027-01-13"),
        ("jobs report", "Employment Situation", "2027-01-08"),
        ("GDP", "GDP, 4th Quarter", "2027-01-28"),
        ("retail sales", "Advance Monthly Sales", "2027-01-15"),
        ("next Fed meeting", "FOMC", "2027-01-27"),
    ],
)
def test_next_release_of_a_topic(query, title, day):
    first = ask(query).releases[0]
    assert first.title.startswith(title) and first.date == day


def test_without_a_topic_lists_the_next_two_weeks():
    result = ask()
    found = [r.date for r in result.releases]
    assert found == sorted(found) and found[0] == "2027-01-05"
    assert result.to_date == "2027-01-08"
    assert any("copied" in w for w in result.warnings)


def test_a_calendar_that_fails_is_named(calendars):
    calendars.add("bea.gov")
    result = ask("retail sales")
    assert result.releases and "Economic Analysis is missing" in result.warnings[0]
    with pytest.raises(UpstreamUnavailable):
        ask(agency="bea")


def test_says_when_there_is_no_date():
    result = ask("volcano eruptions")
    assert not result.releases and "Do not guess" in result.warnings[-1]
    assert any("end on 2027-12-31" in w for w in ask("cpi").warnings)
    with pytest.raises(InvalidInput):
        ask(from_date="soon")


def test_copied_dates_are_weekdays_in_order():
    for series in (*dates.BLS, *dates.FRB, *dates.FOMC):
        days = [day for day, _ in series.releases()]
        assert days == sorted(set(days)), series.title
        assert all(day.weekday() < 5 for day in days), series.title
