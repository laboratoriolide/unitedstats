"""The tools on the health of adults, against a stand-in for data.cdc.gov."""

import asyncio

import pytest
import test_cdc
from cdc_health_api import TOO_FEW

from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.cdc import county_health, health_tools
from unitedstats.cdc.health import MEDIAN_NAME
from unitedstats.cdc.health_measures import (
    COUNTY_CODES,
    MEANING,
    QUESTIONS,
    CountyMeasure,
    StateMeasure,
)
from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.planner.tools import plan_query
from unitedstats.reproduce.tools import reproduce_code

calls = test_cdc.calls
server = test_cdc.server


def state(**arguments):
    return asyncio.run(health_tools.cdc_get_state_health(**arguments))


def county(**arguments):
    return asyncio.run(health_tools.cdc_get_county_health(**arguments))


def said(result, words):
    return any(words in warning for warning in result.warnings)


def test_every_measure_has_its_codes_and_meaning():
    assert set(QUESTIONS) == set(StateMeasure.__args__)
    assert set(COUNTY_CODES) == set(CountyMeasure.__args__)
    assert set(MEANING) == {*QUESTIONS, *COUNTY_CODES}


def test_states_come_from_high_to_low_with_their_interval():
    result = state()
    assert {r.year for r in result.rows} == {"2025"}
    assert [r.state for r in result.rows] == [
        "West Virginia",
        "Texas",
        MEDIAN_NAME,
        "Hawaii",
        "Colorado",
    ]
    texas = result.rows[1]
    assert (texas.percent, texas.low, texas.high) == (36.12, 34.24, 38.0)
    assert result.units == "Percent of adults with a body mass index of 30 or more"
    assert result.rate_type == "Crude" and said(result, "crude percentages")
    assert said(result, "what people say of themselves")
    assert said(result, "aged 18 and over")
    assert "data for 2025" in result.citation and "dttw-5yxu" in result.citation
    assert "National Center for Chronic Disease" in result.provenance.notice
    assert "does not imply endorsement" in result.provenance.notice


def test_a_state_without_a_figure_is_named():
    assert said(state(), "no 2025 figure for")
    result = state(states=["California", "Texas"])
    assert said(result, "CDC has no 2025 figure for California.")
    # Alone, its own newest year comes.
    assert state(states=["california"]).rows[0].year == "2024"


def test_the_noise_in_the_digits_goes():
    rows = state(states=["Colorado"], start="2024", end="2024").rows
    assert (rows[0].percent, rows[0].low) == (24.96, 23.96)


def test_the_median_is_not_a_national_rate():
    result = state(states=["United States"])
    (row,) = result.rows
    assert (row.state, row.percent, row.low) == (MEDIAN_NAME, 33.6, None)
    assert said(result, "not the U.S. rate")
    for arguments in ({"by": "sex"}, {"rate_type": "Age-adjusted"}):
        with pytest.raises(InvalidInput, match="median"):
            state(states=["United States"], **arguments)


def test_a_suppressed_figure_is_null_with_the_reason():
    result = state(states=["Texas"], by="race")
    assert len(result.rows) == 8
    last = result.rows[-1]
    assert last.group.startswith("Native Hawaiian")
    assert (last.percent, last.low, last.reason) == (None, None, TOO_FEW)
    assert said(result, "It is not zero")


def test_age_adjusted_figures_come_from_their_own_dataset():
    result = state(measure="depression", rate_type="Age-adjusted")
    assert [r.percent for r in result.rows] == [31.936, 22.7335, 21.0633]
    assert "d2rk-yvas" in result.citation and said(result, "adjusted for age")
    with pytest.raises(InvalidInput, match="all adults"):
        state(rate_type="Age-adjusted", by="age")


def test_years():
    result = state(measure="high_blood_pressure", states=["Texas"], start="2011")
    assert [r.year for r in result.rows] == ["2025", "2021", "2019"]
    # Its question has another code before 2021.
    assert said(result, "changed this question") and said(result, "in 2011")
    with pytest.raises(NotFound, match="It has: 2019, 2021, 2025"):
        state(measure="high_blood_pressure", start="2024", end="2024")
    with pytest.raises(NotFound, match="from 2011 on"):
        state(end="2010")
    with pytest.raises(InvalidInput, match="Unknown places: Ontario"):
        state(states=["Ontario"])


def test_the_nation_has_a_modelled_figure():
    result = county(measures=["obesity", "short_sleep"])
    assert [(r.place, r.measure, r.year, r.percent) for r in result.rows] == [
        ("United States", "obesity", "2023", 32.8),
        ("United States", "short_sleep", "2022", 36.0),
    ]
    assert (result.rows[0].low, result.rows[0].high) == (32.4, 33.1)
    assert said(result, "not all for the same year")
    assert said(result, "effect of local health programs")
    assert said(result, "40.3 percent")


def test_counties_by_name():
    result = county(
        geographies=["Harris County, Texas", "Doña Ana, New Mexico", "48301"],
        measures=["obesity"],
    )
    # CDC sends "DoÃ±a Ana".
    assert [(r.place, r.percent) for r in result.rows] == [
        ("Doña Ana County, New Mexico", 35.9),
        ("Harris County, Texas", 37.3),
        ("Loving County, Texas", None),
    ]
    assert said(result, "fewer than 50 adults")
    adjusted = county(
        geographies=["48201"], measures=["obesity"], rate_type="Age-adjusted"
    )
    assert adjusted.rows[0].percent == 37.1


def test_kentucky_has_no_figures_for_2023():
    result = county(
        geographies=["Fayette County, Kentucky"], measures=["obesity", "short_sleep"]
    )
    assert [(r.measure, r.year) for r in result.rows] == [("short_sleep", "2022")]
    assert said(result, "no figure on obesity for Fayette County, Kentucky")
    with pytest.raises(NotFound, match="Kentucky and Pennsylvania"):
        county(geographies=["Fayette County, Kentucky"], measures=["obesity"])
    with pytest.raises(NotFound, match="planning regions"):
        county(geographies=["Hartford County, Connecticut"])


def test_ranking_counties():
    result = county(geographies=["all counties"], rank_by="obesity", top=2)
    assert [r.place for r in result.rows] == [
        "Perry County, Alabama",
        "Harris County, Texas",
    ]
    # The nation and Loving County, which has no figure, are not in the comparison.
    assert result.total_places == 4
    lowest = county(
        geographies=["all counties in Texas"],
        measures=["short_sleep", "obesity"],
        rank_by="obesity",
        lowest=True,
    )
    assert [(r.fips, r.measure) for r in lowest.rows] == [
        ("48201", "obesity"),
        ("48201", "short_sleep"),
    ]
    assert said(result, "overlap") and said(result, "overall health")


@pytest.mark.parametrize(
    "arguments, message",
    [
        ({"geographies": ["Baltimore, Maryland"]}, "Baltimore city, Maryland"),
        ({"geographies": ["Franklin"]}, "Did you mean Franklin County"),
        ({"geographies": ["Texas"]}, "cdc_get_state_health has the states"),
        ({"geographies": ["Toronto"]}, "Write a county as"),
        ({"geographies": ["all counties", "48201"]}, "on its own"),
        ({"geographies": ["all counties in Ontario"]}, "Unknown state"),
        ({"geographies": []}, "at least one place"),
        ({"measures": []}, "at least one measure"),
        ({"measures": ["obesity"], "rank_by": "diabetes"}, "Add 'diabetes'"),
        ({"lowest": True}, "need rank_by"),
    ],
)
def test_requests_that_cannot_be_met(arguments, message, calls):
    with pytest.raises(InvalidInput, match=message):
        county(**arguments)
    assert not calls


def test_too_many_rows_are_refused(monkeypatch):
    monkeypatch.setattr(county_health, "MAX_ROWS", 3)
    with pytest.raises(InvalidInput, match="use rank_by"):
        county(geographies=["all counties"], measures=["obesity"])


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize(
    "tool, arguments",
    [
        ("cdc_get_state_health", {}),
        ("cdc_get_state_health", {"states": ["Texas"], "by": "race"}),
        (
            "cdc_get_state_health",
            {
                "measure": "high_blood_pressure",
                "states": ["Texas", "United States"],
                "start": "2019",
                "end": "2024",
            },
        ),
        (
            "cdc_get_state_health",
            {"measure": "depression", "rate_type": "Age-adjusted"},
        ),
        (
            "cdc_get_county_health",
            {
                "geographies": ["United States", "48201", "48301"],
                "measures": ["short_sleep", "obesity"],
            },
        ),
        (
            "cdc_get_county_health",
            {
                "geographies": ["all counties"],
                "measures": ["obesity", "diabetes"],
                "rank_by": "obesity",
                "top": 3,
            },
        ),
        (
            "cdc_get_county_health",
            {
                "geographies": ["all counties in Texas"],
                "rank_by": "obesity",
                "lowest": True,
            },
        ),
    ],
)
def test_scripts_match_the_tools(tool, arguments, language, server, tmp_path):
    expected = asyncio.run(getattr(health_tools, tool)(**arguments)).rows
    code = reproduce_code(tool, arguments, language)
    assert "National Center for Health Statistics" not in code.scripts[0].code
    rows = test_cdc.script_rows(code, server, tmp_path)
    assert len(rows) == len(expected) > 0
    for row, wanted in zip(rows, expected, strict=True):
        # The county script has CDC's names of the county and the state.
        for name in set(row) - {"county"} - ({"state"} if "fips" in row else set()):
            value = getattr(wanted, name)
            if value is None:
                assert row[name] == "NA"
            elif isinstance(value, str):
                assert row[name] == value
            else:
                assert float(row[name]) == pytest.approx(value, rel=1e-12)


def check(series_id, value, period):
    figure = CitedFigure(
        source="cdc", series_id=series_id, value=value, period=period, unit="percent"
    )
    return asyncio.run(check_answer(f"What was it in {period}?", [figure]))


@pytest.mark.parametrize(
    "series_id, value, period, interval",
    [
        ("health/obesity/Texas", "36.1", "2025", "34.24 to 38.0 in 2025"),
        ("health/depression/hawaii", "12.7", "2020", "11.7 to 13.7 in 2020"),
        ("health/obesity/United States", "33.6", "2025", "not the U.S. rate"),
        ("health-age-adjusted/obesity/Texas", "36.2", "2025", "Age-adjusted"),
        ("county-health/obesity/Harris County, Texas", "37.3", "2023", "32.7 to 41.8"),
        ("county-health/obesity/United States", "32.8", "2023", "from a model"),
        ("county-health-age-adjusted/obesity/48201", "37.1", "2023", "32.6 to 41.6"),
    ],
)
def test_figures_are_read_again(series_id, value, period, interval):
    result = check(series_id, value, period)
    assert result.confirmed == [0]
    assert any(interval in note.note for note in result.notes)


def test_a_wrong_figure_is_found():
    # The crude figure given for the one adjusted for age, and a withheld one.
    result = check("health-age-adjusted/depression/West Virginia", "26.4", "2025")
    assert result.problems[0].check == "value"
    result = check("county-health/obesity/Loving County, Texas", "0", "2023")
    assert result.problems[0].check == "not_published"
    result = check("health/happiness/Texas", "50", "2025")
    assert "obesity" in result.problems[0].problem


@pytest.mark.parametrize(
    "question, tool, arguments",
    [
        ("Which state has the highest obesity rate?", "state", {"measure": "obesity"}),
        (
            "How many adults smoke in Texas?",
            "state",
            {"measure": "smoking", "states": ["Texas"]},
        ),
        (
            "Do women smoke more than men in Ohio?",
            "state",
            {"measure": "smoking", "states": ["Ohio"], "by": "sex"},
        ),
        (
            "Age-adjusted depression by state",
            "state",
            {"measure": "depression", "rate_type": "Age-adjusted"},
        ),
        (
            "Has obesity risen in Ohio since 2011?",
            "state",
            {"measure": "obesity", "states": ["Ohio"], "start": "2011"},
        ),
        ("What is the obesity rate in the US?", "county", {"measures": ["obesity"]}),
        (
            "Which county in Texas has the least diabetes?",
            "county",
            {
                "measures": ["diabetes"],
                "geographies": ["all counties in Texas"],
                "rank_by": "diabetes",
                "lowest": True,
            },
        ),
        (
            "Diabetes in Harris County, Texas",
            "county",
            {"measures": ["diabetes"], "geographies": ["Harris County, Texas"]},
        ),
    ],
)
def test_plans(question, tool, arguments):
    plan = plan_query(question)
    first = plan.topics[0].steps[0]
    assert (first.tool, first.arguments) == (f"cdc_get_{tool}_health", arguments)
    assert not plan.not_covered


@pytest.mark.parametrize(
    "question",
    [
        "Is this the worst economy since the Great Depression?",
        "Is the economy in a depression?",
        "How many people die of diabetes in Texas?",
        "How much did cigarette prices rise?",
        "Which states have the healthiest economy?",
        "Was there wildfire smoke in Oregon?",
        "What is the childhood obesity rate?",
        "How many teenagers vape?",
    ],
)
def test_questions_that_are_not_about_the_health_of_adults(question):
    topics = [topic.label for topic in plan_query(question).topics]
    assert not any(label.startswith("Health of adults") for label in topics)


def test_the_health_of_children_is_missing():
    for question in ("What is the childhood obesity rate?", "How many teens vape?"):
        assert "children" in plan_query(question).not_covered[0].label
