"""Offline tests of crime, from the Bureau of Justice Statistics' survey of victims."""

import asyncio
import csv
import os
import shutil
import subprocess
import sys
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from bjs_files import TABLES, report

from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.bjs import files, victims
from unitedstats.bjs.constants import EDITIONS, SITE
from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.core.http import Download
from unitedstats.planner.tools import plan_query
from unitedstats.reproduce.tools import reproduce_code

YEARS = {2025: "pvencvs25", 2024: "cv24", 2021: "cv21"}


@pytest.fixture(autouse=True)
def served(monkeypatch):
    cache.clear()
    content = {EDITIONS[year].file: report(name) for year, name in YEARS.items()}

    async def get(url):
        return Download(content[url], datetime(2026, 12, 25, tzinfo=UTC))

    monkeypatch.setattr(files, "get_file", get)
    yield content
    cache.clear()


def run(coroutine):
    return asyncio.run(coroutine)


def crimes(names=None, measure="rate", report_year=None):
    return run(victims.get_victimization(names, measure, report_year))


def says(result, text):
    return any(text in warning for warning in result.warnings)


def test_newest_report_by_kind_of_crime():
    result = crimes()
    assert result.preliminary and result.comparison_year == 2025
    assert {row.year for row in result.rows} == {2024, 2025}
    assert len(result.rows) == 28
    before = next(
        r for r in result.rows if r.crime == "Aggravated assault" and r.year < 2025
    )
    assert before.model_dump() == {
        "year": 2024,
        "value": 4.5,
        "unit": "per 1,000 persons age 12 or older",
        "standard_error": 0.53,
        "margin_of_error": 1.04,
        "change_since": "significant at 95 percent",
        "use_with_caution": False,
        "crime": "Aggravated assault",
    }
    # BJS does not test a year against itself.
    assert result.rows[0].change_since is None
    theft = next(r for r in result.rows if r.crime == "Motor vehicle theft")
    assert (theft.value, theft.unit) == (6.3, "per 1,000 households")
    for text in (
        "homicide",
        "FBI",
        "not comparable",
        "preliminary",
        "1,000 households",
    ):
        assert says(result, text)
    assert "NCJ 312234), table 1, appendix table 1, table 2" in result.citation
    assert "Public domain" in result.provenance.licence


def test_five_years_of_the_earlier_survey():
    result = crimes(["Total violent crime"], "number", 2024)
    assert [(r.year, r.value) for r in result.rows] == [
        (2024, 6_671_640),
        (2023, 6_419_060),
        (2022, 6_624_950),
        (2021, 4_598_310),
        (2020, 4_558_150),
    ]
    assert result.rows[0].margin_of_error == 856_128
    changes = [r.change_since for r in result.rows]
    assert changes[1] == "not significant" and changes[4] == "significant at 95 percent"
    assert says(result, "half of the sample") and not says(result, "preliminary")
    assert not says(result, "households. Do not add")


def test_total_property_crime_of_an_older_report():
    # Its label there is only "Total".
    result = crimes(["Total property crime"], "rate", 2021)
    assert [(r.year, r.value) for r in result.rows][::4] == [
        (2021, 90.3),
        (2017, 108.4),
    ]
    assert result.rows[0].standard_error == 1.77


def test_marks_at_90_percent_are_kept_apart():
    rows = crimes(["Robbery"], "rate", 2024).rows
    assert rows[-1].change_since == "significant at 90 percent"
    assert rows[-2].change_since == "not significant"


def test_what_the_newest_report_lacks_comes_from_the_one_before():
    result = crimes(["Motor vehicle theft"], "percent_reported")
    assert [(r.year, r.value, r.unit) for r in result.rows] == [
        (2024, 75, "percent reported to police"),
        (2023, 72.4, "percent reported to police"),
    ]
    assert "newest report, for 2025, does not have" in result.warnings[0]
    result = crimes(["Domestic violence"])
    assert result.comparison_year == 2024 and result.rows[0].value == 3.9


def test_marks_next_to_a_percent_sign():
    rows = crimes(["Rape/sexual assault", "Robbery"], "percent_reported").rows
    assert [r.change_since for r in rows] == [None, "significant at 95 percent"] * 2
    assert [r.value for r in rows] == [23.6, 46, 73.4, 42.4]


def test_groups_of_victims():
    result = run(victims.get_by_group("age", None))
    young = [r for r in result.rows if r.group == "18-24"]
    assert [(r.crime, r.year, r.value) for r in young[:2]] == [
        ("Total violent crime", 2024, 34.8),
        ("Total violent crime", 2023, 43.9),
    ]
    middle = next(r for r in result.rows if r.group == "35-49" and r.year == 2023)
    assert middle.change_since == "significant at 90 percent"
    assert not any(r.group == "Male" for r in result.rows)
    race = run(victims.get_by_group("race_or_hispanic_origin", 2024))
    assert says(race, "leave out Hispanic")


def test_residence_has_property_crime_too():
    result = run(victims.get_by_group("residence", None))
    rural = [r for r in result.rows if r.group == "Rural" and "property" in r.crime]
    assert [(r.value, r.unit) for r in rural] == [
        (48.3, "per 1,000 households"),
        (56.5, "per 1,000 households"),
    ]
    assert says(result, "where the victim lives")


def test_trend_has_no_figure_for_2006():
    result = run(victims.get_trend(1993, None))
    assert [r.value for r in result.rows if r.year == 1993] == [79.8, 33.8]
    gap = next(r for r in result.rows if r.year == 2006)
    assert gap.value is None and gap.margin_of_error is None
    assert gap.change_since is None and says(result, "no figure for 2006")
    recent = run(victims.get_trend(2020, 2025))
    assert not says(recent, "2006") and says(recent, "covers only 1993 to 2024")


def test_figures_marked_with_caution(served):
    tables = dict(TABLES)
    tables["cv24t08"] = tables["cv24t08"].replace(",34,,12.3", ",34,!,12.3")
    assert tables["cv24t08"] != TABLES["cv24t08"]
    served[EDITIONS[2024].file] = report("cv24", tables)
    result = run(victims.get_by_group("residence", None))
    marked = [(r.group, r.year) for r in result.rows if r.use_with_caution]
    assert marked == [("Urban", 2024)] and says(result, "10 or fewer sample cases")


@pytest.mark.parametrize(
    "error, message, arguments",
    [
        (InvalidInput, "at least one", ([],)),
        (InvalidInput, "Use 2021 to 2025", (None, "rate", 2019)),
        (NotFound, "have Vandalism", (["Vandalism"], "rate", 2024)),
        (NotFound, "have percent_reported", (None, "percent_reported", 2025)),
        (NotFound, "separate calls", (["Vandalism", "Domestic violence"],)),
    ],
)
def test_bad_requests(error, message, arguments):
    with pytest.raises(error, match=message):
        crimes(*arguments)


def test_bad_years():
    with pytest.raises(InvalidInput, match="after end_year"):
        run(victims.get_trend(2020, 2010))
    with pytest.raises(NotFound, match="1993 to 2024"):
        run(victims.get_trend(2025, None))
    with pytest.raises(InvalidInput, match="Use 2021 to 2024"):
        run(victims.get_by_group("sex", 2025))


@pytest.mark.parametrize(
    "old, new",
    [
        ("Table 1. Number", "Table 1. Average number"),
        ("2024*", "2024"),
        ("Total violent crime/b", "All violent crime/b"),
    ],
)
def test_a_changed_layout_is_an_error(served, old, new):
    text = TABLES["cv24t01"].replace(old, new)
    assert text != TABLES["cv24t01"]
    served[EDITIONS[2024].file] = report("cv24", TABLES | {"cv24t01": text})
    with pytest.raises(UpstreamError):
        crimes(["Total violent crime"], "rate", 2024)


def test_a_page_in_place_of_the_file(served):
    served[EDITIONS[2025].file] = b"<html>Not here</html>"
    with pytest.raises(UpstreamError, match="cannot be read"):
        crimes()


def checked(value, period, series_id, **more):
    figure = CitedFigure(
        value=value, period=period, series_id=series_id, source="bjs", **more
    )
    return run(check_answer(f"How much crime was there in {period}?", [figure]))


@pytest.mark.parametrize(
    "value, period, series_id, unit",
    [
        ("1.6", "2025", "redesigned/rate/Robbery", "per 1,000 persons"),
        ("2.2", "2024", "victimization/rate/robbery", None),
        ("6.67", "2024", "victimization/number/Total violent crime", "million"),
        ("40.7", "2024", "victimization/percent_reported/Burglary/trespassing", "%"),
        ("21.0", "2019", "victimization/rate/Total violent crime", None),
        ("33.8", "1993", "violent-crime/reported", None),
        ("34.8", "2024", "victimization-by/age/Total violent crime/18–24", None),
    ],
)
def test_check_answer_reads_each_kind(value, period, series_id, unit):
    result = checked(value, period, series_id, unit=unit)
    assert result.confirmed == [0], result
    notes = " ".join(note.note for note in result.notes)
    assert "at the 95 percent level" in notes and "change_since" in notes
    assert ("last year" in notes) == (not series_id.startswith("redesigned"))


def test_check_answer_finds_mistakes():
    # 23.3 is the rate of the earlier survey.
    wrong = checked("23.3", "2024", "redesigned/rate/Total violent crime")
    assert [p.check for p in wrong.problems] == ["value"]
    late = checked("25.7", "2025", "victimization/rate/Total violent crime")
    assert not late.confirmed and "redesigned/rate" in late.model_dump_json()
    margin = checked("23.3", "2024", "violent-crime/all", margin_of_error="1.78")
    assert [p.check for p in margin.problems] == ["margin_of_error"]


@pytest.mark.parametrize(
    "question, tool, arguments",
    [
        ("Is crime going up?", "bjs_get_victimization", {}),
        (
            "How many burglaries were there in 2023?",
            "bjs_get_victimization",
            {
                "crimes": ["Burglary/trespassing"],
                "measure": "number",
                "report_year": 2023,
            },
        ),
        (
            "What share of car thefts are reported to police?",
            "bjs_get_victimization",
            {"crimes": ["Motor vehicle theft"], "measure": "percent_reported"},
        ),
        (
            "How has violent crime changed since 1993?",
            "bjs_get_violent_crime_trend",
            {"start_year": 1993},
        ),
        (
            "Were burglaries up in 2025 compared with 2024?",
            "bjs_get_victimization",
            {"crimes": ["Burglary/trespassing"], "report_year": 2025},
        ),
        (
            "Violent crime against women",
            "bjs_get_victimization_by_group",
            {"by": "sex"},
        ),
    ],
)
def test_plans(question, tool, arguments):
    topic = plan_query(question).topics[0]
    assert topic.label.startswith("Crime")
    assert (topic.steps[0].tool, topic.steps[0].arguments) == (tool, arguments)


@pytest.mark.parametrize(
    "question", ["How much crime is there in Chicago?", "Which state has most crime?"]
)
def test_local_crime_is_named_as_missing(question):
    plan = plan_query(question)
    assert plan.not_covered[0].label.startswith("Crime by state")
    assert plan.topics


def test_other_crimes_are_not_in_the_survey():
    plan = plan_query("How many hate crimes were there?")
    assert not plan.topics and plan.not_covered[0].label.startswith("Crime by state")
    murders = plan_query("What is the murder rate?")
    assert murders.topics[0].label.startswith("Deaths")


def test_a_plan_across_the_two_surveys_warns():
    plan = plan_query("How did robberies change from 2019 to 2025?")
    step = plan.topics[0].steps[0]
    assert step.arguments["report_year"] == 2024
    text = " ".join(plan.guidance)
    assert "another survey" in text and "starts in 2020" in text


def test_a_plan_says_what_the_newest_report_lacks():
    text = " ".join(plan_query("Violent crime against women in 2025").guidance)
    assert "does not have this for 2025" in text
    plan = plan_query("Domestic violence in 2025")
    assert plan.topics[0].steps[0].arguments["report_year"] == 2024
    assert "does not have this for 2025" in " ".join(plan.guidance)
    plan = plan_query("How much vandalism was there in 2020?")
    assert "report_year" not in plan.topics[0].steps[0].arguments
    text = " ".join(plan_query("Robberies of black people").guidance)
    assert "not this kind of crime" in text


SCRIPTS = [
    ("bjs_get_victimization", {}),
    ("bjs_get_victimization", {"report_year": 2024}),
    (
        "bjs_get_victimization",
        {"crimes": ["Total property crime", "Robbery"], "report_year": 2021},
    ),
    ("bjs_get_victimization", {"crimes": ["Robbery"], "measure": "percent_reported"}),
    ("bjs_get_violent_crime_trend", {"start_year": 2005}),
    ("bjs_get_victimization_by_group", {"by": "age"}),
    ("bjs_get_victimization_by_group", {"by": "residence"}),
]


def expected(tool, arguments):
    if tool == "bjs_get_violent_crime_trend":
        rows = run(victims.get_trend(arguments["start_year"], None)).rows
        keyed = {(str(r.year), r.counted): r for r in rows}
    elif tool == "bjs_get_victimization_by_group":
        rows = run(victims.get_by_group(arguments["by"], None)).rows
        keyed = {(str(r.year), r.group, r.crime): r for r in rows}
    else:
        rows = run(
            victims.get_victimization(
                arguments.get("crimes"),
                arguments.get("measure", "rate"),
                arguments.get("report_year"),
            )
        ).rows
        keyed = {(str(r.year), r.crime): r for r in rows}
    return {key: (r.value, r.standard_error) for key, r in keyed.items()}


def written(path, tool):
    def number(text):
        return None if text in ("", "NA") else float(text)

    with open(path, encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    names = {
        "bjs_get_violent_crime_trend": ("year", "counted"),
        "bjs_get_victimization_by_group": ("year", "label", "column"),
    }.get(tool, ("year", "label"))
    return {
        tuple(row[n] for n in names): (
            number(row["value"]),
            number(row["standard_error"]),
        )
        for row in rows
    }


@pytest.fixture
def site(served):
    """The files, served at a local address for the scripts to fetch."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(served[SITE + self.path])

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def execute(tool, arguments, language, site, folder):
    script = reproduce_code(tool, arguments, language).scripts[0].code
    ending = {
        "python": '\ndata.write_csv("out.csv")\n',
        "r": '\nwrite.csv(data, "out.csv", row.names = FALSE, fileEncoding = "UTF-8")\n',
    }[language]
    code = script.replace(SITE + "/document", site + "/document") + ending
    path = folder / "script"
    path.write_text(code, encoding="utf-8")
    runner = {"python": sys.executable, "r": "Rscript"}[language]
    subprocess.run(
        [runner, str(path)],
        cwd=folder,
        check=True,
        env=os.environ | {"PYTHONIOENCODING": "utf-8"},
    )
    return written(folder / "out.csv", tool)


@pytest.mark.parametrize("tool, arguments", SCRIPTS)
def test_python_scripts_give_the_same_rows(tool, arguments, site, tmp_path):
    assert execute(tool, arguments, "python", site, tmp_path) == expected(
        tool, arguments
    )


R_PACKAGES = "library(dplyr); library(httr2); library(readxl)"


@pytest.fixture(scope="module")
def r_ready():
    if not shutil.which("Rscript"):
        pytest.skip("R is not installed")
    found = subprocess.run(
        ["Rscript", "-e", R_PACKAGES], check=False, capture_output=True
    )
    if found.returncode:
        pytest.skip("R lacks a package")


@pytest.mark.parametrize("tool, arguments", SCRIPTS)
def test_r_scripts_give_the_same_rows(tool, arguments, site, tmp_path, r_ready):
    assert execute(tool, arguments, "r", site, tmp_path) == expected(tool, arguments)


def test_scripts_refuse_what_the_tools_refuse():
    with pytest.raises(InvalidInput):
        reproduce_code("bjs_get_victimization", {"report_year": 2010}, "python")
    with pytest.raises(InvalidInput):
        reproduce_code("bjs_get_victimization", {"crimes": ["x'); import os"]}, "r")
