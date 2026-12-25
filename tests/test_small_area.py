"""SAIPE estimates, run on small copies of the files with a few real figures."""

import asyncio
import csv
import os
import shutil
import subprocess
import sys
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO

import pytest
import xlwt

from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.calc.adjust import calc_per_person
from unitedstats.census import constants, small_area
from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.planner.tools import plan_query
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
CI = ["90% CI Lower Bound", "90% CI Upper Bound"]


def heading(minors, school):
    groups = ["All Ages", minors, school]
    cells = ["State FIPS Code", "County FIPS Code", "Postal Code", "Name"]
    for group in groups:
        cells += [f"Poverty Estimate, {group}", *CI, f"Poverty Percent, {group}", *CI]
    cells += ["Median Household Income", *CI]
    return cells + [
        "Poverty Estimate, Age 0-4", *CI, "Poverty Percent, Age 0-4", *CI
    ]  # fmt: skip


NEW = heading("Age 0-17", "Age 5-17 in Families")
OLD = [h.replace(",", "") for h in heading("Under Age 18", "Ages 5-17")]


def made_up(rate, income):
    """A county with the same interval around every figure."""
    people = [1000, 900, 1100, rate, rate - 1, rate + 1]
    return people * 3 + [income, income - 500, income + 500] + ["."] * 6


# fmt: off
# Read in the published files on 2026-12-25.
NATION_2025 = [39264183, 38986818, 39541548, 11.8, 11.7, 11.9, 10484141, 10331459,
               10636823, 14.8, 14.6, 15.0, 7448175, 7334286, 7562064, 14.2, 14.0, 14.4,
               84780, 84565, 84995, 2768264, 2713283, 2823245, 15.5, 15.2, 15.8]
ALABAMA_2025 = [749672, 729601, 769743, 14.8, 14.4, 15.2, 222393, 210912, 233874, 20.2,
                19.2, 21.2, 157472, 147365, 167579, 19.5, 18.2, 20.8, 67867, 66747,
                68987, 61813, 56648, 66978, 21.4, 19.6, 23.2]
AUTAUGA_2025 = [6523, 4963, 8083, 10.6, 8.1, 13.1, 2067, 1291, 2843, 14.5, 9.1, 19.9,
                1480, 861, 2099, 14.0, 8.1, 19.9, 85721, 77478, 93964, *["."] * 6]
AUTAUGA_2005 = [5020, 4134, 5907, 10.4, 8.6, 12.3, 1828, 1433, 2223, 14.7, 11.5, 17.9,
                1228, 947, 1509, 13.4, 10.3, 16.4, 45019, 41396, 48643, *[""] * 6]
# The rest is made up.
FILES = {
    2025: (NEW, [
        ["00", "000", "US", "United States", *NATION_2025],
        ["01", "000", "AL", "Alabama", *ALABAMA_2025],
        ["01", "001", "AL", "Autauga County", *AUTAUGA_2025],
        ["01", "003", "AL", "Baldwin County", *made_up(9.0, 80000)],
        ["09", "000", "CT", "Connecticut", *made_up(10.0, 90000)[:21], *[1.0] * 6],
        ["09", "110", "CT", "Capitol Planning Region", *made_up(8.0, 95000)],
        ["35", "000", "NM", "New Mexico", *made_up(16.0, 65000)[:21], *[1.0] * 6],
        ["35", "013", "NM", "Dona Ana County", *made_up(20.0, 55000)],
        # The published file has numbers for the codes of these states.
        [15.0, "000", "HI", "Hawaii", *made_up(11.0, 99000)[:21], *[1.0] * 6],
        [15.0, "005", "HI", "Kalawao County", *["."] * 27],
        [46.0, "000", "SD", "South Dakota", *made_up(12.0, 70000)[:21], *[1.0] * 6],
        [46.0, "102", "SD", "Oglala Lakota County", *made_up(50.0, 35000)],
    ]),
    2024: (NEW, [
        ["00", "000", "US", "United States", *made_up(12.1, 81604)[:21], *[1.0] * 6],
        ["01", "000", "AL", "Alabama", *made_up(15.2, 66704)[:21], *[1.0] * 6],
        ["01", "001", "AL", "Autauga County", *made_up(12.9, 78840)],
    ]),
    2014: (NEW, [
        ["00", "000", "US", "United States", *made_up(15.5, 53657)[:21], *[1.0] * 6],
        ["09", "000", "CT", "Connecticut", *made_up(10.0, 70000)[:21], *[1.0] * 6],
        ["09", "001", "CT", "Fairfield County", *made_up(8.0, 85000)],
        ["46", "000", "SD", "South Dakota", *made_up(14.0, 50000)[:21], *[1.0] * 6],
        ["46", "113", "SD", "Shannon County", *made_up(52.0, 26000)],
    ]),
    2005: (OLD, [
        ["00", 0.0, "US", "United States", *made_up(13.3, 46242)[:21], *[1.0] * 6],
        ["01", 0.0, "AL", "Alabama", *made_up(16.9, 36936)[:21], *[1.0] * 6],
        ["01", 1.0, "AL", "Autauga County", *AUTAUGA_2005],
        [""] * 31,
        ["Source: U.S. Census Bureau, Small Area Estimates Branch", *[""] * 30],
        ["Internet Release date: January 2008", *[""] * 30],
    ]),
}
# fmt: on


def excel(headings, rows):
    book = xlwt.Workbook()
    sheet = book.add_sheet("est")
    title = ["Table with column headers in row 3"]
    for n, row in enumerate([title, ["A title"], headings, *rows]):
        for m, cell in enumerate(row):
            sheet.write(n, m, cell)
    file = BytesIO()
    book.save(file)
    return file.getvalue()


SERVED = {
    f"/{year}/{year}-state-and-county/est{year % 100:02}all.xls": excel(*content)
    for year, content in FILES.items()
}


@pytest.fixture(scope="module")
def server():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = SERVED.get(self.path)
            self.send_response(200 if body else 404)
            self.send_header("Content-Length", str(len(body or b"")))
            self.end_headers()
            self.wfile.write(body or b"")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture(autouse=True)
def census(server, monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    monkeypatch.setattr(constants, "SMALL_AREA_FILES", server)

    class Today(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2027, 6, 1, tzinfo=UTC)  # before the file of 2026

    monkeypatch.setattr(small_area, "datetime", Today)
    cache.clear()


def get(geographies, years=None, measures=None, **options):
    return asyncio.run(
        small_area.get_small_areas(geographies, years, measures, **options)
    )


def figures(result):
    return [
        (p.geography, e.year, e.measure, e.estimate, e.low, e.high)
        for p in result.places
        for e in p.estimates
    ]


def test_a_county_with_its_interval():
    result = get(["Autauga County, Alabama"])
    assert figures(result) == [
        ("Autauga County, Alabama", 2025, "poverty_rate", 10.6, 8.1, 13.1),
        ("Autauga County, Alabama", 2025, "people_in_poverty", 6523, 4963, 8083),
        (
            "Autauga County, Alabama",
            2025,
            "median_household_income",
            85721,
            77478,
            93964,
        ),
    ]
    text = " ".join(result.warnings)
    assert "not the official poverty rate" in text
    assert "Census recommends" not in text and "overlap" not in text
    assert "SAIPE" in result.citations[0] and "est25all.xls" in result.citations[0]


def test_every_measure_reads_its_own_column():
    every = list(small_area.MEASURES)
    found = {m: e for _, _, m, e, _, _ in figures(get(["Alabama"], measures=every))}
    assert found == {
        "poverty_rate": 14.8,
        "people_in_poverty": 749672,
        "child_poverty_rate": 20.2,
        "children_in_poverty": 222393,
        "school_age_poverty_rate": 19.5,
        "school_age_in_poverty": 157472,
        "under_5_poverty_rate": 21.4,
        "under_5_in_poverty": 61813,
        "median_household_income": 67867,
    }


def test_the_nation_and_states_point_to_their_own_sources():
    assert "official rate" in " ".join(get(["US"]).warnings)
    assert "census_get_acs" in " ".join(get(["all states"]).warnings)
    income = get(["US"], measures=["median_household_income"])
    assert "official poverty rate, the Supp" not in " ".join(income.warnings)


def test_years_apart():
    result = get(["Autauga County, Alabama"], [2005, 2025])
    found = figures(result)
    assert [f[3] for f in found if f[2] == "poverty_rate"] == [10.6, 10.4]
    text = " ".join(result.warnings)
    for words in ("calc_real_values", "2010 census", "group quarters", "independent"):
        assert words in text
    rates = get(["Autauga County, Alabama"], [2005, 2025], ["poverty_rate"])
    assert "2010 census" not in " ".join(rates.warnings)


def test_ranking_leaves_out_places_without_a_figure():
    result = get(["all counties"], rank_by="poverty_rate", top=2)
    assert [p.geography for p in result.places] == [
        "Oglala Lakota County, South Dakota",
        "Dona Ana County, New Mexico",
    ]
    assert result.total_places == 6
    assert "intervals overlap" in " ".join(result.warnings)
    lowest = get(["all counties"], rank_by="median_household_income", lowest=True)
    assert lowest.places[0].geography == "Oglala Lakota County, South Dakota"
    assert "Kalawao" not in " ".join(p.geography for p in lowest.places)


def test_names_with_an_accent_or_a_space():
    for name in ("Doña Ana County, New Mexico", "DonaAna County,New Mexico"):
        assert get([name]).places[0].geography == "Dona Ana County, New Mexico"


def test_missing_figures_are_empty_and_explained():
    result = get(["Kalawao County, Hawaii"], measures=["poverty_rate"])
    assert figures(result)[0][3:] == (None, None, None)
    assert "no estimates for Kalawao" in " ".join(result.warnings)
    young = get(["Autauga County, Alabama"], measures=["under_5_poverty_rate"])
    assert "for states only" in " ".join(young.warnings)


def test_counties_that_changed():
    with pytest.raises(NotFound, match="nine planning regions"):
        get(["Fairfield County, Connecticut"])
    both = get(["all counties in Connecticut"], [2014, 2025], ["poverty_rate"])
    assert {p.geography.split(",")[0] for p in both.places} == {
        "Fairfield County",
        "Capitol Planning Region",
    }
    text = " ".join(both.warnings)
    assert "Not in every year" in text and "planning regions" in text


@pytest.mark.parametrize(
    "places, options, error, words",
    [
        (["Baldwin, Alabama"], {}, NotFound, "Baldwin County, Alabama"),
        (["Puerto Rico"], {}, NotFound, "Puerto Rico are not here"),
        (["all metro areas"], {}, InvalidInput, "not cities or metro areas"),
        (["US"], {"years": [2004]}, InvalidInput, "another survey"),
        (["US"], {"years": [2026]}, NotFound, "latest year is 2025"),
        (["US"], {"top": 3}, InvalidInput, "need rank_by"),
        (
            ["all states"],
            {"rank_by": "poverty_rate", "years": [2014, 2025]},
            InvalidInput,
            "one year",
        ),
        (
            ["all states"],
            {"rank_by": "poverty_rate", "measures": ["people_in_poverty"]},
            InvalidInput,
            "Add 'poverty_rate'",
        ),
    ],
)
def test_refusals(places, options, error, words):
    with pytest.raises(error, match=words):
        get(places, **options)


def test_too_many_estimates(monkeypatch):
    monkeypatch.setattr(small_area, "MAX_ESTIMATES", 5)
    with pytest.raises(InvalidInput, match="more than 5 estimates"):
        get(["all counties"])
    assert get(["all counties"], rank_by="poverty_rate").places


def test_moved_columns_are_refused(monkeypatch):
    moved = NEW[:4] + NEW[7:10] + NEW[4:7] + NEW[10:]
    path = "/2025/2025-state-and-county/est25all.xls"
    monkeypatch.setitem(SERVED, path, excel(moved, FILES[2025][1]))
    with pytest.raises(UpstreamError, match="was expected"):
        get(["US"])
    monkeypatch.setitem(SERVED, path, b"not a workbook")
    with pytest.raises(UpstreamError, match="not an Excel file"):
        get(["US"])


def check(**figure):
    given = CitedFigure(source="census", **figure)
    return asyncio.run(check_answer("What is the poverty rate?", [given]))


def test_check_answer():
    series = "saipe/poverty_rate/Autauga County, Alabama"
    good = check(value="10.6", period="2025", unit="percent", series_id=series)
    assert not good.problems
    assert "not the official poverty rate" in str(good)
    wrong = check(value="14.8", period="2025", unit="percent", series_id=series)
    assert wrong.problems[0].check == "value"
    income = "saipe/median_household_income/Alabama"
    right = check(value="67,867", period="2025", unit="dollars", series_id=income)
    assert not right.problems


def test_poor_people_are_not_divided_by_the_population():
    with pytest.raises(InvalidInput, match="publishes the poverty rate itself"):
        asyncio.run(
            calc_per_person("census", "saipe/people_in_poverty/Alabama", ["2025"])
        )


def plan(question):
    return [(s.tool, s.arguments) for t in plan_query(question).topics for s in t.steps]


@pytest.mark.parametrize(
    "question, arguments",
    [
        ("What is the poverty rate in Harris County, Texas?",
         {"geographies": ["Harris County, Texas"], "measures": ["poverty_rate"]}),
        ("Which county has the most poverty?",
         {"geographies": ["all counties"], "rank_by": "poverty_rate"}),
        ("Which counties have the lowest child poverty rate in 2015?",
         {"geographies": ["all counties"], "rank_by": "child_poverty_rate",
          "lowest": True, "years": [2015]}),
        ("What is the poorest county in the US?",
         {"geographies": ["all counties"], "rank_by": "median_household_income",
          "lowest": True}),
        ("What are the richest counties in Virginia?",
         {"geographies": ["all counties in Virginia"],
          "rank_by": "median_household_income"}),
        ("¿Cuál es el condado más pobre?",
         {"geographies": ["all counties"], "rank_by": "median_household_income",
          "lowest": True}),
        ("¿Cuáles son los condados más pobres de Ohio?",
         {"geographies": ["all counties in Ohio"],
          "rank_by": "median_household_income", "lowest": True}),
        ("Poverty by county in Ohio in 2024",
         {"geographies": ["all counties in Ohio"], "measures": ["poverty_rate"],
          "years": [2024]}),
        ("What was the poverty rate in Texas in 2015?",
         {"geographies": ["Texas"], "measures": ["poverty_rate"], "years": [2015]}),
        ("Which state had the highest poverty rate in 2012?",
         {"geographies": ["all states"], "measures": ["poverty_rate"],
          "years": [2012]}),
    ],
)  # fmt: skip
def test_plans(question, arguments):
    assert plan(question)[0] == ("census_get_small_areas", arguments)


@pytest.mark.parametrize(
    "question",
    [
        "What is the poverty rate in the United States?",
        "What is the poverty rate in Texas?",
        "Which state has the highest poverty rate?",
        "What is the poverty rate in Chicago?",
        "Supplemental poverty in Harris County, Texas",
        "What was median household income in 2015?",
        "Median household income in Ohio in 2024",
    ],
)
def test_other_measures_keep_their_own_tools(question):
    assert "census_get_small_areas" not in [tool for tool, _ in plan(question)]


def test_a_year_before_the_acs_plans_no_acs():
    tools = [tool for tool, _ in plan("Which state had the highest poverty in 2012?")]
    assert tools == ["census_get_small_areas"]


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize(
    "arguments",
    [
        {"geographies": ["Autauga County, Alabama", "US"], "years": [2005, 2025]},
        {"geographies": ["all states"], "years": [2014], "measures": ["poverty_rate"]},
        {"geographies": ["Shannon County, South Dakota"], "years": [2014, 2025]},
        {"geographies": ["Doña Ana County, New Mexico"], "years": [2025]},
        {
            "geographies": ["all counties"],
            "years": [2025],
            "rank_by": "median_household_income",
            "measures": ["poverty_rate", "median_household_income"],
            "top": 3,
            "lowest": True,
        },
        {"geographies": ["0500000US15005", "all counties in Alabama"], "years": [2025]},
    ],
)
def test_scripts_match_the_tool(language, arguments, tmp_path):
    rscript = shutil.which("Rscript")
    if language == "r" and not rscript:
        assert not os.environ.get("REQUIRE_R"), "Rscript is not installed"
        pytest.skip("Rscript is not installed")
    path = tmp_path / "script"
    code = reproduce_code("census_get_small_areas", arguments, language).scripts[0].code
    path.write_text(code + SAVE[language], encoding="utf-8")
    command = [sys.executable if language == "python" else rscript, str(path)]
    done = subprocess.run(
        command, check=False, cwd=tmp_path, capture_output=True, text=True, timeout=60
    )
    assert done.returncode == 0, done.stderr
    with open(tmp_path / "out.csv", encoding="utf-8") as file:
        found = [
            (
                r["geography"],
                int(r["year"]),
                r["measure"],
                *(None if r[c] == "NA" else float(r[c]) for c in ("estimate", "low")),
            )
            for r in csv.DictReader(file)
        ]
    expected = [f[:5] for f in figures(get(**arguments))]
    if "rank_by" not in arguments:
        found, expected = sorted(found, key=str), sorted(expected, key=str)
    assert found == expected
