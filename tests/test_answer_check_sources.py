"""check_answer on every source but BLS, with the small files of the other tests."""

import asyncio
from datetime import UTC, date, datetime, timedelta

import census_files
import pytest
import treasury_api
from frb_files import G17, G19, H15
from test_fhfa import CONTENT
from test_population import COUNTIES_2025, STATES_2025, STATES_2026

from unitedstats.answer_check import periods
from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.bls import catalogue
from unitedstats.bls.checks import _adjusted_twin, _place
from unitedstats.census import acs, files, population, trade
from unitedstats.census import constants as census
from unitedstats.census.checks import _column
from unitedstats.core import cache
from unitedstats.core.errors import NotFound, UpstreamUnavailable
from unitedstats.core.http import Download
from unitedstats.fhfa import client as fhfa
from unitedstats.frb import client as frb
from unitedstats.nyfed import client as nyfed
from unitedstats.treasury import client as treasury
from unitedstats.treasury.constants import BASE

NOW = datetime(2026, 12, 24, tzinfo=UTC)
# Friday to Tuesday, with the weekend between, and the year before.
RATES = {
    "2025-12-19": 3.60,
    "2026-12-18": 4.13,
    "2026-12-21": 4.14,
    "2026-12-22": 4.16,
}


class Today(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW


@pytest.fixture(autouse=True)
def agencies(monkeypatch):
    cache.clear()
    monkeypatch.setattr(census, "TRADE_FILE", "/country.xlsx")
    monkeypatch.setattr(census, "ACS_FILES", "/acs")
    monkeypatch.setattr(census, "REPORT_FILES", "/report")
    for module in (acs, population, periods, nyfed):
        monkeypatch.setattr(module, "datetime", Today)
    served = census_files.files() | {
        population.url(2026, False): STATES_2026.encode(),
        population.url(2025, False): STATES_2025.encode(),
        population.url(2025, True): COUNTIES_2025.encode(),
    }

    async def census_file(url):
        if url not in served:
            raise NotFound(url)
        return Download(served[url], NOW)

    async def first_lines(url, past_end):
        kept = []
        for line in (await census_file(url)).content.split(b"\n"):
            if past_end(line):
                break
            kept.append(line)
        return Download(b"\n".join(kept), NOW)

    async def fhfa_file(url):
        return Download(CONTENT, NOW)

    async def frb_file(url):
        return Download({"g17": G17, "g19": G19, "h15": H15}[url.split("/")[4]], NOW)

    async def treasury_json(url, params):
        return treasury_api.answer(url.removeprefix(BASE), params)

    async def nyfed_json(url, params):
        first, last = params.get("startDate", "2026-12-22"), params.get("endDate", "9")
        return {
            "refRates": [
                {
                    "effectiveDate": day,
                    "percentRate": rate,
                    "targetRateFrom": 4.0,
                    "targetRateTo": 4.25,
                }
                for day, rate in RATES.items()
                if first <= day <= last
            ]
        }

    monkeypatch.setattr(files, "get_file", census_file)
    monkeypatch.setattr(files, "get_lines", first_lines)
    monkeypatch.setattr(fhfa, "get_file", fhfa_file)
    monkeypatch.setattr(frb, "get_file", frb_file)
    monkeypatch.setattr(treasury, "get_json", treasury_json)
    monkeypatch.setattr(nyfed, "get_json", nyfed_json)
    yield
    cache.clear()


def check(source, series_id, value, period, question=None, **more):
    figure = CitedFigure(
        source=source, series_id=series_id, value=value, period=period, **more
    )
    # Naming the year keeps the check for newer periods quiet.
    question = question or f"In {period.removeprefix('FY')}?"
    return asyncio.run(check_answer(question, [figure]))


@pytest.mark.parametrize(
    "load, address, release",
    [
        (lambda: frb._load("G17"), frb.RELEASES["G17"].url, "14:20"),
        (lambda: frb._load("G19"), frb.RELEASES["G19"].url, "20:05"),
        (lambda: frb._load("H15"), frb.RELEASES["H15"].url, "21:20"),
        (fhfa._load, fhfa.constants.FILE, "14:05"),
        (lambda: trade.get_trade(["world"], 2026, 2026, "annual"), None, "13:35"),
    ],
)
def test_the_old_file_goes_when_the_agency_publishes(
    monkeypatch, load, address, release
):
    released = datetime.fromisoformat(f"2026-12-23T{release}+00:00")

    class HourBefore(datetime):
        @classmethod
        def now(cls, tz=None):
            return released - timedelta(hours=1)

    monkeypatch.setattr(cache, "datetime", HourBefore)
    monkeypatch.setattr(cache.time, "monotonic", lambda: 0.0)
    asyncio.run(load())
    assert cache._store[address or census.TRADE_FILE].expires == 60 * 60


LEVEL, CHANGE = {"measure": "level"}, {"measure": "change"}
YEARLY = {"measure": "percent_change_12_months"}


@pytest.mark.parametrize(
    "source, series_id, value, period, more",
    [
        ("census", "acs1/B19013_001/United States", "84,780", "2025", {}),
        ("census", "acs5/B19013_001/United States", "80,000", "2020-2024", {}),
        ("census", "acs1/B03001_021/United States", "1.07", "2025", {"unit": "million"}),
        ("census", "trade/balance/Ecuador", "-543.3", "2025", {"unit": "million"}),
        ("census", "trade/exports/Ecuador", "8.5", "2025", {"unit": "billion dollars"}),
        ("census", "trade/imports/Ecuador", "916.5", "2026-10", {"unit": "million"}),
        ("census", "population/population/Texas", "31,931,417", "2026", LEVEL),
        ("census", "population/percent_change/Texas", "0.6", "2026", LEVEL),
        (
            "census",
            "population/births/Autauga County, Alabama",
            "730",
            "2025",
            LEVEL,
        ),
        ("census", "report/1/Median income/All households", "87,460", "2025", {}),
        ("census", "report/1/Median income/All households", "85,210", "2024", {}),
        ("census", "report/1/Number/All households", "137.1", "2025", {"unit": "million"}),
        ("census", "report/1/Percent change/All households", "2.6", "2025", {}),
        ("nyfed", "EFFR", "4.16", "2026-12-22", {"unit": "percent"}),
        ("nyfed", "effr/target_high", "4.25", "2026-12-22", {}),
        # The day before is Friday; the year before, the last day with a rate.
        ("nyfed", "EFFR", "0.01", "2026-12-21", CHANGE),
        ("nyfed", "EFFR", "0.54", "2026-12-21", {"measure": "change_12_months"}),
        ("treasury", "debt/total", "7.78", "2005-04-05", {"unit": "trillion dollars"}),
        ("treasury", "debt/total", "7,782,816,546,352.29", "2005-04-05", {}),
        ("treasury", "debt/held_by_public", "4.57", "2005-03", {"unit": "trillion"}),
        ("treasury", "debt/total", "40.2", "FY2026", {"unit": "trillion"}),
        ("treasury", "debt/total", "6.7", "FY2026", YEARLY),
        ("treasury", "budget/deficit", "1.99", "FY2026", {"unit": "trillion"}),
        ("treasury", "budget/receipts", "357.1", "2026-11", {"unit": "billion"}),
        ("treasury", "breakdown/outlays/Net Interest", "107", "2026-11", {"unit": "billion"}),
        ("treasury", "rates/Treasury Bills", "4.101", "2026-11", {}),
        ("treasury", "interest/total", "700", "FY2026", {"unit": "billion"}),
        ("fhfa", "purchase-only/TX", "301", "2026-Q3", {"seasonally_adjusted": True}),
        ("fhfa", "purchase-only/Texas", "7.1", "2026-Q3", YEARLY),
        ("fhfa", "purchase-only-nsa/USA", "413", "2026-09", {}),
        ("frb", "IP.B50001.S", "102.3", "2026-11", {}),
        ("frb", "DTCTL.M", "5.22", "2026-10", {"unit": "trillion dollars"}),
        ("frb", "RIFLGFCY10_N.B", "5.02", "2026-12-22", {"unit": "percent"}),
        # From Friday to Monday, and the Board's averages of a month and a year.
        ("frb", "RIFLGFCY10_N.B", "0.04", "2026-12-21", CHANGE),
        ("frb", "RIFLGFCY10_N.B", "4.97", "2026-11", {}),
        ("frb", "RIFLGFCY10_N.B", "4.29", "2025", {}),
    ],
)  # fmt: skip
def test_right_figures_are_confirmed(source, series_id, value, period, more):
    result = check(source, series_id, value, period, **more)
    assert result.confirmed == [0], result
    assert not result.problems and not result.not_checked and result.provenance


@pytest.mark.parametrize(
    "source, series_id, value, period, more, kind, text",
    [
        ("census", "trade/balance/Ecuador", "543.3", "2025", {"unit": "million"}, "value", "sign"),
        ("census", "trade/exports/Ecuador", "8,505.6", "2025", {}, "scale", "8,505,563"),
        ("census", "trade/exports/Ecuador", "20", "2026", YEARLY, "period", "January to October"),
        ("census", "acs1/B19013_001/United States", "87,460", "2025", {}, "value", "84,780"),
        ("census", "acs1/B19013_001/United States", "84,780", "2025", {"margin_of_error": "300"}, "margin_of_error", "±215"),
        ("census", "acs1/B19013_001/Texas", "80,000", "2025", {"geography": "California"}, "geography", "Texas, not California"),
        ("census", "acs1/B19013_001/United States", "80,000", "2025", {"question": "Income in Texas in 2025?", "value": "84,780"}, "geography", "Texas"),
        ("census", "acs1/B19013_001/Atlantis", "1", "2025", {}, "series", "Atlantis"),
        ("census", "acs1/B19013/Texas", "1", "2025", {}, "series", "B19013_001"),
        ("census", "acs5/B19013_001/United States", "80,000", "2024", {}, "period", "2020-2024"),
        ("census", "acs1/B19013_001/Doña Ana County, New Mexico", "50,000", "2025", {}, "not_published", "too few"),
        ("census", "population/births/Atlantis", "1", "2025", {}, "series", "Atlantis"),
        ("census", "report/1/Median income/Nobody", "1", "2025", {}, "series", "All households"),
        ("census", "budget/deficit", "1", "2025", {}, "series", "acs1"),
        ("census", "acs1", "1", "2025", {}, "series", "Write it as"),
        ("nyfed", "EFFR", "4.10", "2026-12-22", {}, "value", "4.16"),
        ("nyfed", "EFFR", "4.13", "2026-12-20", {}, "not_published", "weekends"),
        ("nyfed", "EFFR", "4.13", "2026-12", {}, "period", "2026-12-22"),
        ("nyfed", "PRIME", "7", "2026-12-22", {}, "series", "SOFR"),
        ("treasury", "debt/total", "7.78", "2005-04-05", {"unit": "billion"}, "scale", "7,782,816,546,352.29"),
        ("treasury", "debt/held_by_public", "30", "FY2026", {"unit": "trillion"}, "not_published", "September"),
        ("treasury", "budget/deficit", "1.99", "2026", {"unit": "trillion"}, "period", "FY20"),
        ("treasury", "budget/deficit", "-70", "FY2027", YEARLY, "period", "2 of its 12"),
        ("treasury", "breakdown/outlays/Ships", "1", "2026-11", {}, "series", "Net Interest"),
        ("treasury", "rates/Bonds of Mars", "1", "2026-11", {}, "series", "Treasury Bills"),
        ("fhfa", "purchase-only/TX", "296", "2026-Q3", {}, "value", "301"),
        ("fhfa", "purchase-only/TX", "301", "2026-09", {}, "period", "2026-Q3"),
        ("fhfa", "best/TX", "301", "2026-Q3", {}, "series", "purchase-only"),
        ("fhfa", "purchase-only-nsa/TX", "1.69", "2026-Q3", {"measure": "percent_change"}, "seasonal_adjustment", "seasonal"),
        ("frb", "DTCTL.M", "5,224,398", "2026-10", {"unit": "dollars"}, "scale", "5,224,398,150,000"),
        ("frb", "DTCTL.M", "5,224,398", "2026", {}, "period", "2026-10"),
        ("frb", "RIFLGFCY10_N.B", "4.90", "2026-12-22", {}, "value", "5.02"),
        ("frb", "RIFLGFCY10_N.B", "5.02", "2026-12-20", {}, "not_published", "weekends"),
        ("frb", "NOPE.M", "1", "2026-10", {}, "series", "NOPE.M"),
        ("frb", "CAPUTL.B50001.S", "76.7", "2026-11", {"question": "Factories in Ohio?"}, "geography", "Ohio"),
    ],
)  # fmt: skip
def test_wrong_figures_are_reported(source, series_id, value, period, more, kind, text):
    value = more.pop("value", value)
    result = check(source, series_id, value, period, **more)
    assert [p.check for p in result.problems] == [kind], result
    assert text in result.problems[0].problem and not result.confirmed


def notes(result):
    return " ".join(n.note for n in result.notes)


def test_a_change_within_the_margin_of_error_is_flagged():
    result = check(
        "census", "acs1/B03001_021/United States", "24,896", "2025", **CHANGE
    )
    assert result.confirmed == [0]
    assert "not statistically significant" in notes(result)
    assert "±54,080" in notes(result)


def test_report_columns_with_a_year_and_no_name():
    assert _column("2025") == ("2025", "Estimate", False)
    assert _column("2025 | Estimate") == ("2025", "Estimate", False)
    assert _column("2025 | Margin of error (±)") == ("2025", "Estimate", True)


def test_margins_are_asked_for_and_checked_in_the_same_unit():
    income = "acs1/B19013_001/United States"
    assert "±215" in notes(check("census", income, "84,780", "2025"))
    given = check("census", income, "84,780", "2025", margin_of_error="215")
    assert given.confirmed == [0] and "±" not in notes(given)
    origin = "acs1/B03001_021/United States"
    million = {"unit": "million", "margin_of_error": "0.04"}
    assert check("census", origin, "1.07", "2025", **million).confirmed == [0]


def test_unfinished_years_are_noted():
    trade = check("census", "trade/balance/Ecuador", "1,024.8", "2026", unit="million")
    assert trade.confirmed == [0] and "January to October" in notes(trade)
    budget = check("treasury", "budget/deficit", "587", "FY2027", unit="billion")
    assert budget.confirmed == [0] and "2 of its 12 months" in notes(budget)


def test_newest_full_period_is_suggested():
    now = "What is the fed funds rate?"
    old = check("nyfed", "EFFR", "4.14", "2026-12-21", now)
    assert [p.check for p in old.problems] == ["newer_period"]
    assert "2026-12-22" in old.problems[0].problem
    # An unfinished fiscal year is not a newer one.
    deficit = check(
        "treasury", "budget/deficit", "1.99", "FY2026", "Deficit?", unit="trillion"
    )
    assert deficit.confirmed == [0]  # fmt: skip


def test_what_this_server_cannot_read_is_not_called_unpublished():
    old = check("census", "acs1/B19013_001/United States", "60,000", "2016")
    assert old.not_checked and not old.problems and not old.confirmed
    overlap = check(
        "census", "acs5/B19013_001/United States", "1", "2020-2024", **CHANGE
    )
    assert overlap.not_checked  # fmt: skip


def test_one_bad_id_or_outage_does_not_stop_the_rest(monkeypatch):
    async def down(url, params):
        raise UpstreamUnavailable("Treasury is down")

    monkeypatch.setattr(treasury, "get_json", down)
    figures = [
        {"source": "treasury", "series_id": "debt/total", "period": "2026-11"},
        {"source": "nyfed", "series_id": "PRIME", "period": "2026-12-22"},
        {"source": "nyfed", "series_id": "EFFR", "period": "2026-12-22"},
    ]
    cited = [CitedFigure(value="4.16", **f) for f in figures]
    result = asyncio.run(check_answer("In 2026?", cited))
    assert result.confirmed == [2] and [p.figure for p in result.problems] == [1]
    assert [(n.figure, n.note) for n in result.not_checked] == [(0, "Treasury is down")]


def test_trade_with_the_country_of_georgia_is_not_the_state():
    ecuador = "trade/exports/Ecuador"
    state = check(
        "census", ecuador, "8.5", "2025", "Exports from Texas in 2025?", unit="billion"
    )
    assert [p.check for p in state.problems] == ["geography"]  # fmt: skip


def test_bls_series_built_from_codes():
    texas = catalogue.local_id("03", "48")
    assert _place(catalogue.describe(texas).title) == "Texas"
    nurses = catalogue.wages_id("13", "29-1141")
    assert _place(catalogue.describe(nurses).title) == "United States"
    midwest = catalogue.turnover_id("TS", "L", place="MW")
    assert _place(catalogue.describe(midwest).title) == "Midwest"
    assert _adjusted_twin(texas.replace("LAS", "LAU")) == texas
    assert _adjusted_twin("CUUR0000SA0") == "CUSR0000SA0"
    assert _adjusted_twin(nurses) is None and _adjusted_twin(texas) is None


def test_periods():
    assert periods.year_before("2024-02-29") == date(2023, 2, 28)
    assert not periods.is_real("2026-02-30") and periods.is_real("2020-2024")
    ends = ["2026-Q2", "2026-06-30", "FY2026", "2026", "2026-12"]
    assert [periods.period_end(p)[:2] for p in ends] == [
        (2026, 6),
        (2026, 6),
        (2026, 9),
        (2026, 12),
        (2026, 12),
    ]


def test_a_larger_area_or_another_partner_is_not_confirmed():
    income, births = (
        "acs1/B19013_001/Texas",
        "population/births/Autauga County, Alabama",
    )
    wrong = [
        check("census", income, "80,000", "2025", geography="Harris County, Texas"),
        check("census", income, "80,000", "2025", "Income in Harris County, Texas in 2025?"),
        check("census", births, "730", "2025", geography="Alabama", **LEVEL),
        check("census", births, "730", "2025", "Births in Alabama in 2025?", **LEVEL),
        check("census", "trade/balance/Ecuador", "-543.3", "2025", unit="mn", geography="Colombia"),
        check("census", "trade/balance/Ecuador", "-543.3", "2025", "Trade with Colombia in 2025?", unit="mn"),
    ]  # fmt: skip
    assert [[p.check for p in r.problems] for r in wrong] == [["geography"]] * 6
    for place in ("Ecuador", "United States"):
        right = check(
            "census",
            "trade/balance/Ecuador",
            "-543.3",
            "2025",
            unit="mn",
            geography=place,
        )
        assert right.confirmed == [0]
    # The town has the county's name, but may not be the county.
    town = check("census", births, "730", "2025", geography="Autauga, Alabama", **LEVEL)
    assert not town.confirmed and not town.problems
