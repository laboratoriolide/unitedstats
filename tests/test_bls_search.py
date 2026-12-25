"""Series IDs built from codes: what they mean, and how words find them."""

import asyncio

import pytest

from unitedstats.bls import client
from unitedstats.bls.catalogue import INDUSTRIES, STATES, describe
from unitedstats.bls.occupations import OCCUPATIONS
from unitedstats.bls.search import INDUSTRY_WORDS
from unitedstats.bls.tools import bls_search_series
from unitedstats.core import cache


def ids(query):
    return [m.series_id for m in bls_search_series(query).matches]


# The JOLTS and LAUS examples are the ones BLS gives in its own format pages. HI is
# Hires and LD Layoffs and Discharges in bls.gov/help/one_screen/jt.htm, and FRED names
# the source of CIVPART and EMRATIO: fred.stlouisfed.org/graph/?g=1WKc3.
@pytest.mark.parametrize(
    "series_id, title, units, adjusted",
    [
        (
            "JTU110099000000000HIL",
            "Hires, mining and logging",
            "Thousands",
            False,
        ),
        ("JTS000000000000000JOR", "Job openings rate, total nonfarm", "Percent", True),
        ("JTS000000000000000HIL", "Hires, total nonfarm", "Thousands", True),
        (
            "JTS000000000000000LDL",
            "Layoffs and discharges, total nonfarm",
            "Thousands",
            True,
        ),
        (
            "LNS11300000",
            "Labor force participation rate, 16 years and over",
            "Percent",
            True,
        ),
        (
            "LNS12300000",
            "Employment-population ratio, 16 years and over",
            "Percent",
            True,
        ),
        ("LAUST480000000000003", "Unemployment rate, Texas", "Percent", False),
        (
            "OEUS480000000000029114113",
            "Median annual wage, Registered Nurses, Texas, May estimate",
            "Dollars per year",
            None,
        ),
        (
            "OEUN000000000000000000001",
            "Employment, All Occupations, United States, May estimate",
            "Persons",
            None,
        ),
    ],
)
def test_describe(series_id, title, units, adjusted):
    series = describe(series_id)
    assert (series.title, series.units) == (title, units)
    assert series.seasonally_adjusted is adjusted


@pytest.mark.parametrize(
    "series_id",
    [
        "LAUMT482642000000003",  # a metropolitan area
        "JTS000000990000000JOL",  # no such state
        "OEUN000000000000099999901",  # no such occupation
        "OEUM000040000000000000001",  # a metropolitan area
        "CUUR0000SA0E",
    ],
)
def test_no_title_rather_than_a_wrong_one(series_id):
    assert describe(series_id) is None


@pytest.mark.parametrize(
    "query, first",
    [
        ("core cpi", "CUSR0000SA0L1E"),
        ("wages", "CES0500000003"),
        ("job openings", "JTS000000000000000JOL"),
        ("quits rate retail", "JTS440000000000000QUR"),
        ("nondurable goods openings", "JTS340000000000000JOR"),
        ("hires in the Midwest", "JTS000000MW0000000HIR"),
        ("unemployment rate West Virginia", "LASST540000000000003"),
        ("labor force participation Puerto Rico", "LASST720000000000008"),
        ("what do electricians earn in Ohio", "OEUS390000000000047211113"),
        ("software engineer salary", "OEUN000000000000015125213"),
        ("how many economists are there", "OEUN000000000000019301113"),
        ("29-1141", "OEUN000000000000029114113"),
    ],
)
def test_first_match(query, first):
    assert ids(query)[0] == first


def test_similar_names_are_not_confused():
    assert "LASST510000000000003" not in ids("unemployment rate West Virginia")
    assert "LASST050000000000003" not in ids("unemployment rate Kansas")
    assert not [i for i in ids("consumer prices") if i.startswith("OE")]


def test_every_state():
    found = ids("unemployment rate by state")
    assert found[: len(STATES)] == [f"LASST{code}0000000000003" for code in STATES]


def test_industry_within_a_state_is_not_invented():
    result = bls_search_series("layoffs in construction in Texas")
    assert "JTS230000480000000LDR" not in [m.series_id for m in result.matches]
    assert "no figures for an industry within a state" in result.notes[0]


def test_only_states_are_said_to_be_yearly():
    texas, midwest = map(bls_search_series, ("quits Texas", "quits Midwest"))
    assert "once a year" in texas.notes[0]
    assert "once a year" not in " ".join(midwest.notes)


def test_long_result_says_it_was_cut():
    result = bls_search_series(
        "wages of nurses, teachers and truck drivers in Texas, Ohio and Iowa"
    )
    assert len(result.matches) == 60 and "series fit" in result.notes[-2]


def test_tables_agree():
    assert set(INDUSTRY_WORDS) <= set(INDUSTRIES)
    assert len(STATES) == 51 and len(OCCUPATIONS) == 853


def test_yearly_series_is_cited_without_seasonal_adjustment(monkeypatch):
    cache.clear()
    series_id = "OEUN000000000000025202108"
    note = "Reported as annual salaries."
    row = {"year": "2025", "period": "A01", "value": "-", "footnotes": [{"text": note}]}

    async def post(url, body):
        return {
            "status": "REQUEST_SUCCEEDED",
            "message": [],
            "Results": {"series": [{"seriesID": series_id, "data": [row]}]},
        }

    monkeypatch.setattr(client, "post_json", post)
    series = asyncio.run(client.get_latest([series_id])).series[0]
    assert "seasonally" not in series.citation
    assert series.observations[0].period == "2025"
    assert series.observations[0].value is None
    assert series.observations[0].footnotes == [note]


def test_productivity_changes_say_what_they_compare():
    units = {s.series_id: s.units for s in bls_search_series("productivity").matches}
    assert units == {
        "PRS85006092": "Percent change from previous quarter at annual rate",
        "PRS85006091": "Percent change from same quarter a year earlier",
    }
