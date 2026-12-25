"""check_answer on the agencies with a stand-in for their API or files."""

import asyncio
from datetime import UTC, date, datetime

import cdc_api
import dhs_files
import fdic_api
import pytest
import test_fema
import test_irs
import usaspending_api

from unitedstats.answer_check.periods import parts, write
from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.cdc import client as cdc
from unitedstats.cdc.constants import BASE as CDC
from unitedstats.core import cache
from unitedstats.core.errors import NotFound
from unitedstats.core.http import Download
from unitedstats.dhs import encounters, yearbook
from unitedstats.fdic import client as fdic
from unitedstats.fdic import industry
from unitedstats.fdic.constants import BASE as FDIC
from unitedstats.fema import client as fema
from unitedstats.fema.constants import BASE as FEMA
from unitedstats.irs import files as irs
from unitedstats.usaspending import client as usaspending
from unitedstats.usaspending.constants import API

NOW = datetime(2026, 12, 24, tzinfo=UTC)


@pytest.fixture(autouse=True)
def agencies(monkeypatch):
    cache.clear()

    async def cdc_json(url, params):
        return cdc_api.answer(url.removeprefix(CDC).removesuffix(".json"), params)

    async def dhs_page(url):
        return Download(dhs_files.PAGES[url], NOW)

    async def fema_json(url, params):
        return test_fema.answer(url.removeprefix(FEMA), params)

    async def fdic_json(url, params):
        return fdic_api.answer(url.removeprefix(FDIC), params)

    async def irs_file(url):
        if url not in test_irs.FILES:
            raise NotFound(url)
        return Download(test_irs.FILES[url], NOW)

    async def awards(url, body, timeout):
        return usaspending_api.answer(url.removeprefix(API), body)

    monkeypatch.setattr(cdc, "get_json", cdc_json)
    monkeypatch.setattr(yearbook, "get_page", dhs_page)
    monkeypatch.setattr(encounters, "get_page", dhs_page)
    monkeypatch.setattr(encounters, "get_file", dhs_page)
    monkeypatch.setattr(fema, "get_json", fema_json)
    monkeypatch.setattr(fdic, "get_json", fdic_json)
    monkeypatch.setattr(industry, "this_year", lambda: 2026)
    monkeypatch.setattr(industry, "newest_deposits_year", lambda today: 2026)
    monkeypatch.setattr(irs, "get_file", irs_file)
    monkeypatch.setattr(usaspending, "post_json", awards)
    monkeypatch.setattr(usaspending, "today", lambda: date(2026, 12, 24))
    yield
    cache.clear()


def check(source, series_id, value, period, question=None, **more):
    # Naming the year in the question keeps an older period from being flagged.
    question = question or f"What was it in {period}?"
    figure = CitedFigure(
        source=source, series_id=series_id, value=value, period=period, **more
    )
    return asyncio.run(check_answer(question, [figure]))


def notes(result):
    return " ".join(n.note for n in result.notes)


AGI_US = 50 * (100 + 2023)


@pytest.mark.parametrize(
    ("source", "series_id", "value", "period", "more"),
    [
        ("cdc", "deaths/United States", "3.1", "2025", {"unit": "million"}),
        ("cdc", "covid-19-deaths/United States", "1,039", "2026-11", {}),
        # New York and New York City together.
        ("cdc", "deaths/New York", "159,388", "2025", {}),
        ("cdc", "births/texas", "30,467", "2024-06", {}),
        ("cdc", "births-12-month/United States", "3.594", "2023", {"unit": "million"}),
        ("cdc", "birth-rate/General Fertility Rates", "53.2", "2025", {}),
        ("cdc", "birth-rate/Teen Birth Rates/18-19 years", "21.9", "2025-12", {}),
        ("cdc", "death-rate/drug overdose", "20.1", "2025", {}),
        ("cdc", "death-rate-1-month/All causes", "646.4", "2026-08", {}),
        ("cdc", "infant-mortality/Infant mortality", "5.38", "2025-12", {}),
        ("cdc", "life-expectancy/United States", "79.3", "2025", {}),
        ("cdc", "life-expectancy/United States/Male", "46.3", "1900", {}),
        ("cdc", "life-expectancy/Texas/Female", "81.1", "2024", {}),
        ("cdc", "life-expectancy/texas", "78.5", "2018", {}),
        ("cdc", "maternal-mortality/All ages", "16.4", "2026-08", {}),
        ("cdc", "state-death-rate/Heart disease/Alaska", "123.8", "2025-Q3", {}),
        ("cdc", "final-deaths/Cancer/United States", "599,108", "2017", {}),
        (
            "cdc",
            "final-deaths/Cancer/United States",
            "1,070",
            "2017",
            {"measure": "change"},
        ),
        ("cdc", "final-death-rate/Alzheimer's disease/Texas", "38.5", "2017", {}),
        ("dhs", "permanent_residents/Ecuador", "13,800", "FY2024", {}),
        (
            "dhs",
            "naturalizations/Ecuador",
            "2,500",
            "FY2024",
            {"measure": "change"},
        ),
        ("dhs", "green-card-class/refugees and asylees/Ecuador", "470", "FY2024", {}),
        ("dhs", "encounters/all/Ecuador", "612", "FY2025", {}),
        ("dhs", "encounters/southwest/Ecuador", "30", "2026-11", {}),
        ("dhs", "expulsions/all/Ecuador", "9", "FY2024", {}),
        ("fema", "declarations/United States", "4", "2017", {}),
        ("fema", "declarations/Texas/Hurricane", "1", "2017", {}),
        ("fema", "declarations/Texas", "0", "2018", {}),
        ("fema", "public_assistance/FL", "2.9", "2022", {"unit": "billion dollars"}),
        ("fema", "disaster/4827/people_approved", "161,046", "2024", {}),
        ("fdic", "industry/institutions/United States", "4,205", "2026-Q3", {}),
        (
            "fdic",
            "industry/net_income/United States",
            "84.8",
            "2026-Q3",
            {"unit": "billion"},
        ),
        # The year's income is the fourth quarter's total since January.
        (
            "fdic",
            "industry/net_income/United States",
            "295",
            "2025",
            {"unit": "billion"},
        ),
        ("fdic", "bank/628/assets", "4.17", "2026-Q3", {"unit": "trillion dollars"}),
        ("fdic", "bank/628/cet1_ratio", "14.2", "2026-Q3", {"unit": "percent"}),
        ("fdic", "commercial/branches/united states", "69,167", "2025", {}),
        ("fdic", "failures/count/United States", "2", "2023", {}),
        ("fdic", "failures/count/California", "1", "2023", {}),
        ("fdic", "deposits/Fairfax City, Virginia", "500,000", "2026", {}),
        ("irs", "income/agi/amount/US", str(AGI_US), "2023", {"unit": "thousand"}),
        ("irs", "income/income_tax/percent_of_agi/US", "2", "2023", {}),
        ("irs", "migration/stayed_people/Texas", "90,000", "2023-2024", {}),
        ("usaspending", "total/all", "5.32", "FY2025", {"unit": "trillion dollars"}),
        ("usaspending", "contracts/country/Ecuador", "26,202,595.82", "FY2020", {}),
        ("usaspending", "total/recipient-country/Ecuador", "5,138,170", "2026-11", {}),
    ],
)
def test_right_figures_are_confirmed(source, series_id, value, period, more):
    result = check(source, series_id, value, period, **more)
    assert result.confirmed == [0], result


@pytest.mark.parametrize(
    ("source", "series_id", "value", "period", "more", "kind", "text"),
    [
        ("cdc", "deaths/New York", "104,028", "2025", {}, "value", "159,388"),
        ("cdc", "births/New York", "9,197", "2024-06", {}, "series", "New York City"),
        ("cdc", "birth-rate/Teen Birth Rates", "11.7", "2025", {}, "series", "18-19"),
        ("cdc", "death-rate/Boredom", "1", "2025", {}, "series", "Suicide"),
        (
            "cdc",
            "death-rate/Drug overdose",
            "18",
            "2026-08",
            {},
            "not_published",
            "Reliable estimate",
        ),
        (
            "cdc",
            "deaths/United States",
            "3,105,433",
            "2025",
            {"geography": "Texas"},
            "geography",
            "Texas",
        ),
        ("dhs", "permanent_residents/Ecuador", "11,300", "FY2024", {}, "value", "13,800"),
        ("dhs", "permanent_residents/Ivory Coast", "5", "FY2020", {}, "not_published", "prints no"),
        ("dhs", "encounters/all/Ecuador", "612", "2025", {}, "period", "FY20"),
        ("dhs", "encounters/all/Narnia", "1", "FY2025", {}, "series", "Narnia"),
        (
            "dhs",
            "encounters/southwest/Ecuador",
            "-540",
            "FY2027",
            {"measure": "change"},
            "period",
            "not over",
        ),
        ("fema", "disaster/9999/total_assistance", "1", "2024", {}, "series", "9999"),
        ("fema", "total_assistance/Texas", "1", "1953", {}, "not_published", "no amount"),
        (
            "fdic",
            "industry/net_income/United States",
            "84.8",
            "2026-Q3",
            {"unit": "million"},
            "scale",
            "84,827,134,000",
        ),
        ("fdic", "bank/JPMorgan/assets", "1", "2026-Q3", {}, "series", "fdic_search_banks"),
        ("irs", "income/wages/amount/Texas", "1", "2023", {}, "value", "not 1"),
        ("irs", "migration/net_people/Texas", "1", "2024", {}, "period", "2023-2024"),
        ("irs", "migration/net_people/Wyoming/Delaware", "3", "2023-2024", {}, "not_published", "withholds"),
        ("usaspending", "total/agency/Moon", "1", "FY2025", {}, "series", "Moon"),
        ("usaspending", "total/agency", "1", "FY2025", {}, "series", "total/all"),
    ],
)  # fmt: skip
def test_wrong_figures_are_reported(source, series_id, value, period, more, kind, text):
    result = check(source, series_id, value, period, **more)
    found = {p.check: p.problem + p.fix for p in result.problems}
    assert kind in found, result
    assert text in found[kind]


def test_changes_between_migration_years():
    people = [
        sum(
            test_irs.flow_value(year, code, "48")
            - test_irs.flow_value(year, "48", code)
            for code in test_irs.FIPS.values()
            if code != "48"
        )
        for year in (2023, 2024)
    ]
    ID = "migration/net_people/Texas"
    level = check("irs", ID, people[1], "2023-2024")
    assert level.confirmed == [0], level
    change = check("irs", ID, people[1] - people[0], "2023-2024", measure="change")
    assert change.confirmed == [0], change
    assert (parts("2023-2024").number, parts("2020-2024").number) == (1, 4)
    assert write(2024, "R", 4) == "2020-2024"


def test_unfinished_periods_and_provisional_figures_are_noted():
    fiscal = check("dhs", "encounters/all/Ecuador", "62", "FY2027")
    assert fiscal.confirmed == [0] and "2026-10 to 2026-11" in notes(fiscal)
    month = check("cdc", "deaths/United States", "62,000", "2026-12")
    assert "2026-12-12" in notes(month) and "preliminary" in notes(month)
    failures = check("fdic", "failures/count/United States", "2", "2026")
    assert failures.confirmed == [0] and "not over" in notes(failures)


def test_a_fiscal_quarter_is_cited_by_the_calendar():
    result = check(
        "usaspending", "contracts/recipient-country/Ecuador", "241,071", "2026-Q4"
    )
    assert result.confirmed == [0], result
    # Defense contracts arrive 90 days late, and this figure includes them.
    assert "preliminary" in notes(result) and "not over" in notes(result)


def test_national_counts_are_not_for_a_state():
    question = "How many Ecuadorians did the border patrol stop in Texas in FY2025?"
    result = check("dhs", "encounters/all/Ecuador", "612", "FY2025", question)
    assert [p.check for p in result.problems] == ["geography"]


@pytest.mark.parametrize(
    "source, series_id, period",
    [
        ("dhs", "naturalizations/Ecuador", "FY2024"),
        ("dhs", "encounters/southwest/Ecuador", "FY2026"),
        ("usaspending", "total/country/Ecuador", "FY2026"),
    ],
)
def test_one_country_is_not_another(source, series_id, period):
    result = check(source, series_id, "1", period, geography="Colombia")
    assert "geography" in [p.check for p in result.problems]
    result = check(source, series_id, "1", period, geography="Ecuador")
    assert "geography" not in [p.check for p in result.problems]
