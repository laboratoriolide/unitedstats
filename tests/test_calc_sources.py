"""Calculations that read their inputs, with made-up replies unless a comment says so."""

import asyncio
from datetime import UTC, datetime

import pytest

from unitedstats.answer_check.schemas import Reading, ReadObservation, ReadSeries
from unitedstats.answer_check.tools import READERS
from unitedstats.calc import adjust, survey
from unitedstats.calc.schemas import SurveyEstimate
from unitedstats.census.schemas import AcsLine, AcsObservation, AcsResult
from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.core.models import Provenance
from unitedstats.planner.tools import plan_query

NOW = datetime(2026, 12, 24, tzinfo=UTC)
MONTHS = [f"{y}-{m:02d}" for y in (2018, 2019, 2020, 2025, 2026) for m in range(1, 13)]


def monthly(value, **other):
    """The value in every month to November 2026, but for the ones given."""
    values = {m: value for m in MONTHS if m < "2026-12"} | {
        f"{k[1:5]}-{k[5:]}": v for k, v in other.items()
    }
    return {m: ReadObservation(v) for m, v in values.items()}


def series(observations, **more):
    return ReadSeries(
        {
            p: o if isinstance(o, ReadObservation) else ReadObservation(o)
            for p, o in observations.items()
        },
        **{"place": "United States"} | more,
    )


# The CPI-U and earnings of November 2025 and 2026 are BLS's, from its Real Earnings
# release of 2026-12-10.
DATA = {
    "bls": {
        "CUSR0000SA0": series(monthly(200.0, _202511=325.063, _202611=337.196, _202510=None)),
        "CUUR0000SA0": series(monthly(100.0, _202510=None, _202609=150.0)),
        "SUUR0000SA0": series(monthly(50.0)),
        "CES0500000003": series(
            {"2025-11": 37.00, "2026-11": ReadObservation(38.10, True), "2026-12": 38.2},
            units="Dollars per hour",
            seasonally_adjusted=True,
        ),
        "LNS14000000": series({"2026-11": 4.0}, units="Percent"),
        "CES0000000001": series({"2026-11": 159543}, units="Thousands of persons"),
        "ZZZ": series({"2026-11": 1}),
        "OEUN1": series({"2025": 100.0}, units="Dollars per year"),
    },
    "treasury": {
        "debt/total": series(
            {"FY2020": 27e12, "FY2026": 40e12, "2026-09": 40e12, "2026-11": 41e12},
            units="U.S. dollars",
            place=None,
        ),
        "budget/deficit": series(
            {
                "FY2026": 2e12,
                "FY2027": ReadObservation(6e11, partial="2 of its 12 months"),
            },
            units="U.S. dollars",
            place=None,
        ),
    },
    "census": {
        "population/population/United States": series({"2020": 330e6, "2026": 340e6}),
        "population/population/Texas": series({"2025": 32e6}, place="Texas"),
        "population/population/Harris County, Texas": series({"2025": 5e6}),
        "trade/balance/Ecuador": series(
            {"2020": -5.0, "2025": -10.0},
            units="Millions of U.S. dollars, nominal, not seasonally adjusted",
        ),
        "report/1/Median income/All households": series({"2025": 1}, units="Dollars"),
        "acs1/B19013_001/Texas": series(
            {"2019": ReadObservation(50.0, margin_of_error=2.0), "2020": 60.0},
            units="Dollars",
        ),
    },
    "cdc": {"births/Texas": series({"2025": 384_000}, units="Births", place="Texas")},
    "fdic": {
        "deposits/Harris, Texas": series(
            {"2025": 4000}, units="Thousands of U.S. dollars", place="Harris, Texas"
        ),
    },
    "irs": {"migration/net_agi/Texas": series({"2023-2024": 1}, units="U.S. dollars")},
}  # fmt: skip


@pytest.fixture(autouse=True)
def agencies(monkeypatch):
    calls = []

    def reader(source):
        async def read(wanted):
            calls.append((source, wanted))
            provenance = Provenance(
                source=source, url=f"https://{source}.gov", queried_at=NOW, cached=False
            )
            known = DATA[source]
            return Reading(
                {s: known[s] for s in wanted if s in known},
                [provenance],
                {s: f"No series {s}." for s in wanted if s not in known},
                {},
            )

        return read

    monkeypatch.setattr(adjust, "READERS", {source: reader(source) for source in DATA})
    return calls


def real(source, series_id, periods, **more):
    return asyncio.run(adjust.calc_real_values(source, series_id, periods, **more))


def per_person(source, series_id, periods=None, **more):
    return asyncio.run(adjust.calc_per_person(source, series_id, periods, **more))


def test_real_wages_agree_with_the_release_of_bls(agencies):
    result = real("bls", "ces0500000003", ["2026-11", "2025-11"])
    assert [f.period for f in result.figures] == ["2025-11", "2026-11"]
    # BLS printed a rise of 3.0 percent, one of 3.7 in prices and a real fall of 0.7.
    change = result.change
    assert round(change.published_percent, 1) == 3.0
    assert round(change.prices_percent, 1) == 3.7
    assert round(change.real_percent, 1) == -0.7
    assert result.price_index.series_id == "CUSR0000SA0"
    assert result.price_index.dollars_of == "2026-11"
    # BLS: 11.38 and 11.30 dollars of 1982-84, where the index is 100.
    in_1982 = [round(f.published / f.price_index * 100, 2) for f in result.figures]
    assert in_1982 == [11.38, 11.30]
    assert len(agencies) == 1  # wages and prices in one query of the allowance
    assert len(result.citations) == 2 and "CUSR0000SA0" in result.citations[1]
    assert any("preliminary" in w for w in result.warnings)


def test_latest_waits_for_the_price_index():
    result = real("bls", "CES0500000003", ["2025-11", "latest"])
    assert result.figures[-1].period == "2026-11"


def test_a_month_without_prices_is_refused_and_a_year_is_averaged():
    result = real("census", "trade/balance/Ecuador", ["2020", "2025"])
    assert result.price_index.series_id == "CUUR0000SA0"
    assert any("2025-10" in w for w in result.warnings)
    # A change between two deficits has no percent.
    assert result.change.real_percent is None and result.change.prices_percent == 0
    with pytest.raises(NotFound, match="no price index for 2025-10"):
        real("treasury", "debt/total", ["2026-09"], dollars_of="2025-10")
    with pytest.raises(NotFound, match="not published the price index for all of"):
        real("treasury", "debt/total", ["2026-09"], dollars_of="2026")


def test_debt_uses_the_last_month_and_spending_the_whole_year():
    debt = real("treasury", "debt/total", ["FY2026"])
    assert debt.figures[0].price_index == 150 and debt.change is None
    deficit = real("treasury", "budget/deficit", ["FY2026"])
    assert deficit.figures[0].price_months == "2025-10 to 2026-09"
    assert deficit.figures[0].price_index == pytest.approx((10 * 100 + 150) / 11)
    wages = real("bls", "OEUN1", ["2025"])
    assert wages.figures[0].price_months == "2025-05"


def test_survey_medians_keep_their_margin(monkeypatch):
    async def title(series_id):
        return "Median Household Income"

    monkeypatch.setattr(adjust, "_survey_title", title)
    result = real(
        "census", "acs1/B19013_001/Texas", ["2019", "2020"], dollars_of="2026-09"
    )
    assert result.figures[0].real == 75 and result.figures[0].real_margin_of_error == 3
    assert any("calc_difference_test" in w for w in result.warnings)

    async def brackets(series_id):
        return "Household Income in the Past 12 Months"

    monkeypatch.setattr(adjust, "_survey_title", brackets)
    with pytest.raises(InvalidInput, match="counts people or homes"):
        real("census", "acs1/B19013_001/Texas", ["2019"])


def test_chained_index():
    result = real("bls", "CES0500000003", ["2026-11"], price_index="C-CPI-U")
    assert result.price_index.series_id == "SUUR0000SA0"
    assert "Chained" in result.citations[1]


@pytest.mark.parametrize(
    "source, series_id, period, words",
    [
        ("bls", "LNS14000000", "2026-11", "not dollars"),
        ("bls", "CUUR0000SA0", "2026-11", "itself a price index"),
        ("bls", "NOPE", "2026-11", "No series"),
        ("fbi", "x", "2026", "No source"),
        ("bls", "CES0500000003", "November", "not a period"),
        ("census", "report/1/Median income/All households", "2025", "no adjustment"),
        ("irs", "migration/net_agi/Texas", "2023-2024", "joins two years"),
    ],
)
def test_real_values_refuse(source, series_id, period, words):
    with pytest.raises(InvalidInput, match=words):
        real(source, series_id, [period])


def test_debt_per_person():
    result = per_person("treasury", "debt/total")
    figure = result.figures[0]
    assert (figure.period, figure.population_year) == ("2026-11", 2026)
    assert figure.per_person == pytest.approx(41e12 / 340e6)
    assert result.per_person_units == "U.S. dollars, per person"
    assert len(result.citations) == 2 and "population" in result.citations[1]
    assert "not what each one owes" in result.notes[-1]


def test_real_debt_per_person():
    result = per_person(
        "treasury", "debt/total", ["FY2020", "FY2026"], dollars_of="latest"
    )
    first, last = result.figures
    assert first.per_person == pytest.approx(27e12 * 1.5 / 330e6)
    assert last.per_person == pytest.approx(40e12 / 340e6)
    assert "in FY2026 dollars" in result.per_person_units
    assert len(result.citations) == 3
    assert result.change.per_person_percent < result.change.published_percent


def test_scales_and_rates_per_thousand():
    births = per_person("cdc", "births/Texas", ["2025"], people=1000)
    assert births.figures[0].per_person == 12 and births.place == "Texas"
    jobs = per_person("bls", "CES0000000001", ["2026-11"])
    assert jobs.figures[0].per_person == pytest.approx(159543e3 / 340e6)
    assert jobs.per_person_units == "persons, per person"
    trade = per_person("census", "trade/balance/Ecuador", ["2020"])
    assert trade.figures[0].per_person == pytest.approx(-5e6 / 330e6)


def test_deposits_of_a_county_are_not_divided_by_its_state():
    result = per_person("fdic", "deposits/Harris, Texas", ["2025"])
    assert result.place == "Harris County, Texas"
    assert result.figures[0].per_person == 0.8


def test_an_average_can_be_compared_across_lengths():
    trade = real("census", "trade/balance/Ecuador", ["2020", "2025"])
    debt = real("treasury", "debt/total", ["FY2020", "2026-11"])
    deficit = real("treasury", "budget/deficit", ["FY2026"], dollars_of="2026-11")
    for result in (trade, debt, deficit):
        assert not any("different lengths" in w for w in result.warnings)


def test_unfinished_years_are_not_the_newest():
    assert per_person("treasury", "budget/deficit").figures[0].period == "FY2026"
    result = per_person("treasury", "budget/deficit", ["FY2027"])
    assert any("not complete" in w for w in result.warnings)
    assert any("population for 2027" in w for w in result.warnings)
    assert result.figures[0].population_year == 2026


@pytest.mark.parametrize(
    "source, series_id, period, more, words",
    [
        ("bls", "CES0500000003", "2026-11", {}, "not a total"),
        ("bls", "LNS14000000", "2026-11", {}, "not a total"),
        ("bls", "ZZZ", "2026-11", {}, "does not know the units"),
        ("census", "acs1/B19013_001/Texas", "2020", {}, "use calc_acs_total"),
        ("cdc", "births/Texas", "2025", {"geography": "Ohio"}, "is for Texas"),
        ("census", "acs1/B19013_001/Texas", "2019", {}, "calc_acs_total"),
    ],
)
def test_per_person_refuses(source, series_id, period, more, words):
    with pytest.raises(InvalidInput, match=words):
        per_person(source, series_id, [period], **more)


def test_no_population_before_2020(monkeypatch):
    old = series({"FY2019": 1.0}, units="U.S. dollars", place=None)
    monkeypatch.setitem(DATA["treasury"], "budget/outlays", old)
    with pytest.raises(InvalidInput, match="start in 2020"):
        per_person("treasury", "budget/outlays", ["FY2019"])


# Sums and shares of survey estimates


def estimates(*pairs):
    return [SurveyEstimate(estimate=e, margin_of_error=m) for e, m in pairs]


def test_the_worked_examples_of_the_census_handbook():
    """Chapter 8: never-married women in three places, and their share."""
    women = survey.add_up(estimates((135173, 3860), (43104, 2642), (24842, 1957)))
    assert (women.estimate, round(women.margin_of_error)) == (203119, 5070)
    everyone = estimates((630498, 831))[0]
    share, used = survey.divide(women, everyone, True)
    assert used and round(share.estimate, 3) == 0.322
    assert round(share.margin_of_error, 3) == 0.008


def test_ratio_formula():
    top, bottom = estimates((100, 10), (200, 40))
    ratio, share = survey.divide(top, bottom, False)
    assert not share
    assert ratio.margin_of_error == pytest.approx(
        (10**2 + (0.5 * 40) ** 2) ** 0.5 / 200
    )
    # The formula for shares would need the root of 100 - 400.
    assert survey.divide(top, bottom, True) == (ratio, False)
    with pytest.raises(InvalidInput, match="larger"):
        survey.divide(bottom, top, True)
    with pytest.raises(InvalidInput, match="zero"):
        survey.divide(top, estimates((0, 5))[0], False)


def test_only_one_estimate_of_zero_counts():
    """The example in Census's webinar: 37 and the largest of the zeros, 29, give 47."""
    total = survey.add_up(estimates((50, 37), (0, 29), (0, 25), (0, 20)))
    assert round(total.margin_of_error) == 47
    assert survey.add_up(estimates((1, 1), (2, None))).margin_of_error is None


LINES = {
    "B17001_001": ("Total", "Poverty Status by Sex"),
    "B17001_002": ("Total > Below poverty", "Poverty Status by Sex"),
    "B17001_003": ("Total > Below poverty > Male", "Poverty Status by Sex"),
    "B19013_001": ("Median household income", "Median Household Income"),
}
PLACES = {
    "A County, Texas": ("0500000US48001", 100, 1000),
    "B County, Texas": ("0500000US48003", 200, 3000),
    "Texas": ("0400000US48", 9000, 90000),
    "Empty County, Texas": ("0500000US48005", None, None),
}


@pytest.fixture
def acs_files(monkeypatch):
    async def get_acs(variables, geographies, years, dataset):
        observations = []
        for variable in variables:
            for place in geographies:
                geo_id, poor, everyone = PLACES[place]
                whole = variable.endswith("_001")
                observations.append(
                    AcsObservation(
                        variable=variable,
                        geography=place,
                        geo_id=geo_id,
                        period="2020-2024",
                        estimate=everyone if whole else poor,
                        margin_of_error=None if whole else 30,
                        note=survey.acs.CONTROLLED_NOTE if whole else None,
                    )
                )
        return AcsResult(
            dataset=dataset,
            variables=[
                AcsLine(variable=v, label=LINES[v][0], title=LINES[v][1], universe="")
                for v in variables
            ],
            observations=observations,
            citations=["Census"],
            warnings=[],
            provenance=[],
        )

    async def latest(dataset):
        return 2024

    monkeypatch.setattr(survey.acs, "get_acs", get_acs)
    monkeypatch.setattr(survey.acs, "latest_year", latest)


def combine(variables, geographies, **more):
    return asyncio.run(
        survey.calc_acs_total(variables, geographies, dataset="5-year", **more)
    )


COUNTIES = ["A County, Texas", "B County, Texas"]


def test_poor_people_in_two_counties(acs_files):
    result = combine(["B17001_002"], COUNTIES, of_variables=["B17001_001"])
    assert result.total.estimate == 300
    assert result.total.margin_of_error == pytest.approx(1800**0.5)
    # Controlled to the population estimates, so with no sampling error.
    assert result.divided_by.margin_of_error == 0
    assert result.ratio.estimate == 0.075
    assert result.ratio.margin_of_error == pytest.approx(1800**0.5 / 4000)
    assert "sum" in result.formula and "share" in result.formula
    assert len(result.inputs) == len(result.of_inputs) == 2
    assert result.citations == ["Census"]


def test_share_of_a_larger_place(acs_files):
    result = combine(
        ["B17001_002"],
        COUNTIES,
        of_variables=["B17001_002"],
        of_geographies=["Texas"],
    )
    assert result.ratio.estimate == pytest.approx(300 / 9000)


@pytest.mark.parametrize(
    "variables, places, more, words",
    [
        (["B17001_002"], ["A County, Texas", "Texas"], {}, "different levels"),
        (["B17001_002", "B17001_003"], COUNTIES, {}, "already includes"),
        (["B19013_001"], COUNTIES, {}, "cannot be added"),
        (["B17001"], COUNTIES, {}, "not the whole table"),
        (["B17001_002"], COUNTIES[:1], {}, "nothing to add"),
        (["B17001_002"], COUNTIES, {"of_geographies": ["Texas"]}, "of_variables"),
        (["B17001_002"], [COUNTIES[0], "Empty County, Texas"], {}, "too low"),
    ],
)
def test_sums_that_would_be_wrong_are_refused(
    acs_files, variables, places, more, words
):
    with pytest.raises(ValueError, match=words):
        combine(variables, places, **more)


# The planner


@pytest.mark.parametrize(
    "question, tool, arguments",
    [
        (
            "Are real wages higher than in 2019?",
            "calc_real_values",
            {"series_id": "CES0500000003", "periods": ["2019", "latest"]},
        ),
        (
            "How much federal debt is there per person?",
            "calc_per_person",
            {"source": "treasury", "series_id": "debt/total"},
        ),
        (
            "What was federal spending per capita in 2025?",
            "calc_per_person",
            {"series_id": "budget/outlays", "periods": ["FY2025"]},
        ),
        (
            "What is per capita income in Texas?",
            "census_get_acs",
            {"variables": ["B19301_001"], "geographies": ["Texas"]},
        ),
        (
            "How many poor people do Harris County and Bexar County, Texas add up to?",
            "calc_acs_total",
            {"geographies": ["Harris County, Texas", "Bexar County, Texas"]},
        ),
    ],
)
def test_calculations_are_planned(question, tool, arguments):
    step = plan_query(question).topics[0].steps[0]
    assert step.tool == tool
    assert arguments.items() <= step.arguments.items()


@pytest.mark.parametrize(
    "question, tool",
    [
        ("¿Los sueldos reales son más altos que en 2019?", "calc_real_values"),
        ("¿Los salarios le ganaron a la inflación desde 2019?", "calc_real_values"),
        ("¿Cuánta deuda pública hay por habitante?", "calc_per_person"),
        (
            "¿Cuánta gente pobre suman Harris County y Travis County, Texas?",
            "calc_acs_total",
        ),
    ],
)
def test_calculations_are_planned_in_spanish(question, tool):
    assert plan_query(question).topics[0].steps[0].tool == tool


def test_every_source_has_a_name_to_cite():
    assert set(READERS) == set(adjust.AGENCIES)


def test_other_debts_are_not_the_national_debt():
    plan = plan_query("How much credit card debt is there per person?")
    steps = [s for t in plan.topics for s in t.steps]
    assert not [s for s in steps if s.tool == "calc_per_person"]
