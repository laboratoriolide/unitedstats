"""The poverty and health insurance reports, read from small copies."""

import asyncio
from datetime import UTC, datetime

import pytest
import report_files

from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.census import constants, files, report
from unitedstats.census.checks import _report_units
from unitedstats.census.questions import counties
from unitedstats.census.schemas import ReportRow
from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, UpstreamError
from unitedstats.core.http import Download
from unitedstats.planner.tools import plan_query

NOW = datetime(2026, 12, 25, tzinfo=UTC)


@pytest.fixture(autouse=True)
def served(monkeypatch):
    found = report_files.files()

    async def get_file(url):
        return Download(found[url], NOW, None)

    monkeypatch.setattr(files, "get_file", get_file)
    monkeypatch.setattr(constants, "REPORT_FILES", "/income")
    monkeypatch.setattr(constants, "POVERTY_FILES", "/poverty")
    monkeypatch.setattr(constants, "INSURANCE_FILES", "/insurance")
    cache.clear()
    return found


def get(table, kind="poverty", rows=None):
    return asyncio.run(report.get_report_table(table, rows, kind))


def check(series_id, value, period="2025", question="", **more):
    figure = CitedFigure(
        source="census", series_id=series_id, value=value, period=period, **more
    )
    return asyncio.run(check_answer(question or f"In {period}?", [figure]))


def test_official_poverty_rate():
    table = get(1, rows="Total")
    row = table.rows[0]
    figures = dict(zip(table.columns, row.values, strict=True))
    assert figures["2025 | Below poverty | Percent"] == 10.2
    assert figures["2024 | Below poverty | Number"] == 36030
    assert row.significant == ["Change | Percent"] and row.section == "PEOPLE"
    assert "official poverty rate" in table.measure and "P60-290" in table.citation
    # Z is Census's sign for a figure that rounds to zero.
    assert get(1, rows="Under 18").rows[0].values[-1] == 0
    with pytest.raises(InvalidInput, match="1 to 18"):
        get(19)


def test_heading_over_the_columns_is_the_first_section():
    table = get(12)
    assert [(r.section, r.label) for r in table.rows][3:5] == [
        ("All Races", "2017"),
        ("White Alone", "2025"),
    ]
    assert table.rows[1].footnotes == ["2"] and table.rows[-1].values[0] is None
    assert table.title.startswith("Table 12.")


def test_years_and_measures_in_the_rows():
    sections = [(r.section, r.label) for r in get(16).rows]
    assert sections == [
        ("2025 > Official+", "All people"),
        ("2025 > Official+ > Age", "Under 18 years"),
        ("2025 > SPM", "All people"),
        ("2024 > Official+", "All people"),
    ]
    assert len(get(16, rows="Official+").rows) == 3
    regions = [(r.section, r.label) for r in get(3, "health_insurance").rows]
    assert regions[0] == ("2025", "Total")
    assert regions[-1] == ("2024 > Region", "South")


def test_columns_of_signs_are_left_out():
    table = get(17, rows="Alabama")
    assert table.columns[2] == "SPM | Percent" and len(table.columns) == 4
    assert table.rows[0].values == [15.2, 1.6, 14.4, 1.4]
    assert "hold no numbers: 1" in table.warnings[0]


def test_insurance_tables():
    table = get(1, "health_insurance")
    assert table.title.startswith("Table 1. Number of People")
    medicaid = table.rows[1]
    assert medicaid.values[-1] == -1418 and medicaid.significant == ["Year-to-year"]
    assert "whole calendar year" in table.measure
    panels = get(5, "health_insurance").rows
    assert [r.section for r in panels] == [
        "Under 19 Years",
        "Under 19 Years > Region",
        "19 to 64 Years",
        "19 to 64 Years > Region",
    ]


def test_rows_with_the_same_name_say_what_they_are_under():
    rows = get(7, "health_insurance", rows="Below 100").rows
    assert [(r.section, r.values[0]) for r in rows] == [
        ("Under 19 years", 10.3),
        ("19 to 64 years", 23.7),
    ]
    name = "health-insurance/7/Percent/19 to 64 years > Below 100 percent of poverty"
    assert check(name, "23.7", "2024").confirmed == [0]
    vague = check(
        "health-insurance/7/Percent/Below 100 percent of poverty", "10.3", "2024"
    )
    assert "Name one row" in vague.problems[0].problem


def test_indented_rows_say_what_they_are_part_of():
    rows = get(1, "income", rows="householder").rows
    family, alone = "Family households", "Nonfamily households"
    assert [(r.section, r.values[0]) for r in rows] == [
        (f"Type of Household > {family}", 63530),
        (f"Type of Household > {alone}", 45430),
    ]
    # A new heading ends the part before it.
    assert get(1, "income", rows="Northeast").rows[0].section == "Region"
    name = f"report/1/Median income (dollars)/Type of Household > {alone}"
    assert check(f"{name} > Female householder", "45,430").confirmed == [0]


def test_rows_are_under_every_row_they_are_part_of():
    def row(label):
        return ReportRow(
            section="PEOPLE", label=label, values=[], significant=[], footnotes=[]
        )

    labels = ["In primary families", "In couples", "Under 18", "Under 6", "Alone"]
    rows = report._with_parents([row(name) for name in labels], [0, 3, 6, 9, 0])
    assert [r.section for r in rows] == [
        "PEOPLE",
        "PEOPLE > In primary families",
        "PEOPLE > In primary families > In couples",
        "PEOPLE > In primary families > In couples > Under 18",
        "PEOPLE",
    ]


def test_two_kinds_of_income_in_one_table():
    rows = get(5, "income", rows="Gini").rows
    assert [(r.section, r.values[2]) for r in rows] == [
        ("MONEY INCOME > Summary Measures", 0.49),
        ("EQUIVALENCE-ADJUSTED INCOME > Summary Measures", 0.468),
    ]
    assert len(get(5, "income", rows="money income").rows) == 2
    gini = "Summary Measures > Gini index of income inequality"
    adjusted = check(f"report/5/Estimate/EQUIVALENCE-ADJUSTED INCOME > {gini}", "0.468")
    assert adjusted.confirmed == [0]
    vague = check("report/5/Estimate/Gini index of income inequality", "0.468")
    assert "Name one row" in vague.problems[0].problem


def test_two_groups_of_workers_in_one_table():
    assert [(r.section, r.label) for r in get(11, "income").rows] == [
        ("PEOPLE WITH EARNINGS", "Total"),
        ("PEOPLE WITH EARNINGS > Sex", "Male"),
        ("FULL-TIME, YEAR-ROUND WORKERS", "Total"),
        ("FULL-TIME, YEAR-ROUND WORKERS > Sex", "Male"),
    ]


def test_units_of_the_columns():
    def units(name, section=None, basis=""):
        return _report_units(name, section, basis)

    assert units("Income at selected percentiles (dollars) | 10th percentile") == (
        "Dollars"
    )
    assert units("Estimate", "Shares by Percentile (Percent)") == "Percent"
    assert units("Threshold", None, "In nominal dollars") == "Dollars"


def test_unknown_text_among_the_figures_is_an_error(served):
    book = report_files._book(
        [("Table 1. X",), ("Year", "Percent"), (2025, 1.0), (2024, "about 3")]
        + [(2023, 2.0)]
    )
    served["/poverty/table_1_opm_person.xlsx"] = book
    with pytest.raises(UpstreamError, match="about 3"):
        get(1)


@pytest.mark.parametrize(
    "series_id, value, period, more, note",
    [
        ("poverty/1/Below poverty | Percent/Total", "10.2", "2025", {}, "official"),
        ("poverty/1/Below poverty | Number/Total", "34.5", "2025",
         {"unit": "million people", "margin_of_error": None}, "official"),
        ("poverty/12/All people | Percent/All Races", "10.7", "2024", {}, "official"),
        ("poverty/16/Less than 0.50/SPM > All people", "4.7", "2025", {}, "not the official"),
        ("poverty/16/Less than 0.50/Official+ > All people", "5.0", "2024", {}, "Official+"),
        ("poverty/17/SPM | Percent/Alabama", "14.4", "2023-2025",
         {"geography": "Alabama"}, "not the official"),
        ("health-insurance/1/Number/Uninsured", "26.67", "2025", {"unit": "million"}, "whole"),
        ("health-insurance/6/All persons/All Persons", "7.9", "2025", {"unit": "percent"}, "whole"),
        # The later of the two rows for 2017 has the new method.
        ("health-insurance/6/All persons/All Persons", "7.9", "2017", {}, "whole"),
        ("health-insurance/3/Uninsured/Region > South", "11.3", "2024", {}, "whole"),
        ("health-insurance/5/Percent/19 to 64 Years > Region > South", "15.1", "2025", {}, "whole"),
    ],
)  # fmt: skip
def test_figures_are_confirmed_with_their_measure(series_id, value, period, more, note):
    result = check(series_id, value, period, **more)
    assert result.confirmed == [0], result
    assert any(note in n.note for n in result.notes)


def test_mixed_up_measures_are_caught():
    # The SPM rate given as the official one, and Alabama's rate as the nation's.
    wrong = check("poverty/1/Below poverty | Percent/Total", "13.1")
    assert wrong.problems[0].check == "value"
    place = check(
        "poverty/17/Official+ | Percent/Alabama",
        "15.2",
        "2023-2025",
        geography="Texas",
    )
    assert place.problems[0].check == "geography"
    vague = check("poverty/17/Percent/Alabama", "15.2", "2023-2025")
    assert "Official+ | Percent" in vague.problems[0].problem
    margin = check(
        "poverty/1/Below poverty | Percent/Total", "10.2", margin_of_error="0.9"
    )
    assert margin.problems[0].check == "margin_of_error"


def arguments(question):
    return [s.arguments for t in plan_query(question).topics for s in t.steps]


def test_poverty_plans():
    first, second = arguments("What is the poverty rate in the United States?")
    assert first == {"report": "poverty", "table": 1, "row_contains": "Total"}
    assert second["table"] == 4
    assert arguments("What was the poverty rate in 1990?")[0]["table"] == 3
    assert arguments("What is the supplemental poverty rate?")[0]["table"] == 4
    assert arguments("What is the poverty line?")[0]["table"] == 10
    survey, average = arguments("What is the poverty rate in Texas?")
    assert survey["variables"] == ["B17001_002"]
    assert survey["of_variables"] == ["B17001_001"]
    assert survey["geographies"] == ["Texas"] and average["row_contains"] == "Texas"
    ranked = arguments("Which state has the highest poverty rate?")
    assert ranked[0]["geographies"] == ["all states"]
    assert arguments("What is the uninsured rate?")[0]["report"] == "health_insurance"
    assert arguments("uninsured rate in Florida")[0]["geographies"] == ["Florida"]


@pytest.mark.parametrize(
    "question, places",
    [
        ("Compare poverty in Harris County and Dallas County, Texas",
         ["Harris County, Texas", "Dallas County, Texas"]),
        ("Compare household income in Harris and Travis counties, Texas",
         ["Harris County, Texas", "Travis County, Texas"]),
        ("Is household income higher in Cook County, Illinois or Harris County, Texas?",
         ["Cook County, Illinois", "Harris County, Texas"]),
    ],
)  # fmt: skip
def test_counties_are_compared_in_the_five_year_acs(question, places):
    # SAIPE, which comes after, has no way to test one county against another.
    calls = [call for call in arguments(question) if "dataset" in call]
    assert calls[0] == arguments(question)[0]
    assert [p for call in calls for p in call["geographies"]] == places
    assert {call["dataset"] for call in calls} == {"5-year"}


def test_counties_added_together():
    question = (
        "How many poor people live in Harris and Dallas counties, Texas combined?"
    )
    together = ["Harris County, Texas", "Dallas County, Texas"]
    assert together in [call.get("geographies") for call in arguments(question)]


def test_county_names():
    assert counties("population of Doña Ana County in New Mexico") == [
        "Doña Ana County, New Mexico"
    ]
    assert counties("Harris County, Dallas County and Travis County, Texas") == [
        f"{name} County, Texas" for name in ("Harris", "Dallas", "Travis")
    ]
    assert not counties("Which counties in Texas grew?") and not counties("Texas")
