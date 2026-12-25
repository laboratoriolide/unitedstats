"""Curated map from everyday words to the calls that answer them.

A term matches whole words, singular or plural. tests/test_planner.py checks that
every tool named here exists and that this server can describe every series ID.
"""

import re
from calendar import month_name
from collections.abc import Callable
from typing import Any, NamedTuple

from unitedstats.bls import search
from unitedstats.bls.series import BY_ID
from unitedstats.calc.adjust import MAX_PERIODS
from unitedstats.census import questions
from unitedstats.census.constants import ACS_FIRST_YEAR, REPORT_YEAR
from unitedstats.census.population import FIRST_YEAR as POPULATION_FIRST_YEAR
from unitedstats.dhs.constants import DEMONYMS
from unitedstats.irs.constants import (
    INCOME_FIRST_YEAR,
    MIGRATION_FIRST_YEAR,
    STATES,
)
from unitedstats.usaspending import places
from unitedstats.usaspending.constants import FIRST_YEAR as AWARDS_FIRST_YEAR


class PlanStep(NamedTuple):
    tool: str
    purpose: str
    arguments: dict[str, Any]


class Topic(NamedTuple):
    label: str
    terms: tuple[str, ...]
    steps: tuple[PlanStep, ...]
    caveats: tuple[str, ...] = ()
    # For steps whose arguments depend on the question. Added after `steps`.
    build: Callable[[str], tuple[PlanStep, ...]] | None = None


class Gap(NamedTuple):
    label: str
    terms: tuple[str, ...]
    agency: str
    url: str


def _series(purpose: str, *series_ids: str) -> PlanStep:
    return PlanStep("bls_get_series", purpose, {"series_ids": list(series_ids)})


def _calendar(question: str) -> tuple[PlanStep, ...]:
    return (
        PlanStep(
            "us_get_release_calendar",
            "The dates of the next releases. Shorten the query to the topic, or leave "
            "it out to list them all",
            {"query": " ".join(question.split())[:300]},
        ),
    )


def _documentation(question: str) -> tuple[PlanStep, ...]:
    return (
        PlanStep(
            "us_search_docs",
            "The agency's own definition or method. Shorten the query to the concept",
            {"query": " ".join(question.split())[:300]},
        ),
    )


def _trade(question: str) -> tuple[PlanStep, ...]:
    arguments: dict[str, Any] = {"partners": questions.partners(question)}
    years = questions.years(question)
    if years:
        arguments |= {"start_year": years[0], "end_year": years[-1]}
    return (PlanStep("census_get_trade", "Goods trade by partner", arguments),)


def _countries(question: str) -> list[str] | None:
    text = question.lower()
    for people, country in DEMONYMS.items():
        text = re.sub(rf"\b{people}s?\b", country.lower(), text)
    found = questions.partners(text)
    return None if found == ["World"] else found


def _immigration(question: str) -> tuple[PlanStep, ...]:
    chosen = _countries(question)
    where: dict[str, Any] = {"countries": chosen} if chosen else {}
    return (
        PlanStep(
            "dhs_get_immigration",
            "New green cards by country of birth",
            {"measure": "permanent_residents"} | where,
        ),
        PlanStep(
            "dhs_get_immigration",
            "New citizens by country of birth",
            {"measure": "naturalizations"} | where,
        ),
        PlanStep(
            "dhs_get_green_card_classes",
            "Only if the question asks how they got the green card",
            where,
        ),
    )


def _encounters(question: str) -> tuple[PlanStep, ...]:
    text = question.lower()
    # On this topic Mexico is usually the border, not the citizenship.
    text = re.sub(r"\b(us|u\.s\.)?[- ]?mexic(o|an) border", "southwest border", text)
    text = re.sub(r"\bcanad(a|ian) border", "northern border", text)
    chosen = _countries(text)
    arguments: dict[str, Any] = {"citizenships": chosen} if chosen else {}
    if re.search(r"south(west|ern)? (land )?border", text):
        arguments["border"] = "southwest"
    elif re.search(r"north(ern)? (land )?border", text):
        arguments["border"] = "northern"
    return (PlanStep("dhs_get_border_encounters", "By fiscal year", arguments),)


def _survey_places(question: str) -> list[str]:
    """Places for the ACS: counties, states or a whole group; empty for the nation."""
    counties = questions.counties(question)
    if counties:
        return counties
    states = questions.states(question)
    text = question.lower().replace("united states", "")
    # A question in Spanish arrives as "that Texas County has most poverty?".
    if any(f"{state.lower()} county" in text for state in states) or (
        states and re.search(r"\bcounties\b|\b(which|what|each|every) county\b", text)
    ):
        return [f"all counties in {state}" for state in states]
    if not states and re.search(
        r"\b(which|each|every|by|per) state\b|\b(which|what|all|the|across) states\b",
        text,
    ):
        return ["all states"]
    return states


def _acs(purpose: str, variables: list[str], question: str) -> PlanStep:
    places = _survey_places(question)
    arguments: dict[str, Any] = {
        "variables": variables,
        "geographies": places or ["United States"],
    }
    # The 1-year files leave out counties under 65,000 people.
    if any(
        re.search(r"\b(county|parish|counties)\b", place.lower()) for place in places
    ):
        arguments["dataset"] = "5-year"
    years = [y for y in questions.years(question) if y >= ACS_FIRST_YEAR]
    if years:
        arguments["years"] = years
    return PlanStep("census_get_acs", purpose, arguments)


def _acs_share(
    purpose: str, lines: list[str], everyone: str, question: str
) -> tuple[PlanStep, ...]:
    """The share of `lines` in `everyone`: one calculation for each place named."""
    survey = _acs(purpose, [everyone, *lines], question)
    places = survey.arguments["geographies"]
    if len(places) > 3 or any(place.startswith("all ") for place in places):
        return (survey,)
    arguments: dict[str, Any] = {"variables": lines, "of_variables": [everyone]}
    if "dataset" in survey.arguments:
        arguments["dataset"] = survey.arguments["dataset"]
    if "years" in survey.arguments:
        arguments["year"] = survey.arguments["years"][-1]
    return tuple(
        PlanStep("calc_acs_total", purpose, {**arguments, "geographies": [place]})
        for place in places
    )


def _household_income(question: str) -> tuple[PlanStep, ...]:
    if re.search(r"\b(gini|inequality)\b", question.lower()):
        purpose = "The Gini index, income shares and percentiles since 1967"
        return (PlanStep("census_get_report_table", purpose, {"table": 6}),)
    survey = _acs(
        "The median from the American Community Survey (ACS), with its margin of error",
        ["B19013_001"],
        question,
    )
    if _survey_places(question):
        return (survey,)
    # Table 1 holds the last two years, table 2 every year since 1967.
    report = PlanStep(
        "census_get_report_table",
        "The headline median, from the yearly income report",
        {"table": 2, "row_contains": "ALL RACES"}
        if _before_report(question)
        else {"table": 1, "row_contains": "All households"},
    )
    return (report, survey)


def _before_report(question: str) -> bool:
    """Whether a year asked for is older than the two in the main report tables."""
    return any(year < REPORT_YEAR - 1 for year in questions.years(question))


def _report_step(report: str, purpose: str, table: int, rows: str | None) -> PlanStep:
    arguments: dict[str, Any] = {"report": report, "table": table}
    if rows:
        arguments["row_contains"] = rows
    return PlanStep("census_get_report_table", purpose, arguments)


def _poverty(question: str) -> tuple[PlanStep, ...]:
    text = question.lower()
    supplemental = bool(re.search(r"\b(supplemental|spm)\b", text))
    if re.search(r"\b(threshold|poverty (line|level))s?\b", text):
        purpose = "Supplemental thresholds" if supplemental else "The poverty line"
        table = 11 if supplemental else 10
        return (_report_step("poverty", f"{purpose}, in dollars", table, None),)
    places = _survey_places(question)
    if places:
        survey = _acs_share(
            "ACS: people in poverty (B17001_002) among those whose poverty status is "
            "known (B17001_001)",
            ["B17001_002"],
            "B17001_001",
            question,
        )
        if questions.counties(question) or any("counties" in p for p in places):
            return survey
        both = _report_step(
            "poverty",
            "Official+ and supplemental rates of the states, as a 3-year average",
            17,
            places[0] if len(places) == 1 and places != ["all states"] else None,
        )
        return (both, *survey) if supplemental else (*survey, both)
    history = _before_report(question)
    children = re.search(r"\bchild(ren)?\b", text)
    official = _report_step(
        "poverty",
        "The official poverty rate, since 1959"
        if history
        else "The official poverty rate and the number of people in poverty",
        3 if history else 1,
        "ALL RACES" if history else "Under 18" if children else "Total",
    )
    other = _report_step(
        "poverty",
        "The Supplemental Poverty Measure (SPM), "
        + ("since 2009" if history else "which is not the official rate"),
        8 if history else 4,
        "ALL RACES" if history else "Under 18" if children else "All people",
    )
    return (other, official) if supplemental else (official, other)


def _health_insurance(question: str) -> tuple[PlanStep, ...]:
    if _survey_places(question):
        return _acs_share(
            "ACS: people without insurance under 19, 19 to 34, 35 to 64, and 65 and "
            "over, among everyone (B27010_001)",
            ["B27010_017", "B27010_033", "B27010_050", "B27010_066"],
            "B27010_001",
            question,
        )
    return (
        _report_step(
            "health_insurance",
            "The uninsured rate since 2013, by age",
            6,
            None,
        ),
        _report_step(
            "health_insurance",
            "People with each type of coverage and without any, in the last two years",
            1,
            None,
        ),
    )


def _population(question: str) -> tuple[PlanStep, ...]:
    origins = questions.origins(question)
    if origins:
        return (_acs("People of that Hispanic origin", origins, question),)
    named = questions.counties(question)
    places = named or questions.states(question)
    arguments: dict[str, Any] = {"geographies": places or ["United States"]}
    ranking = None if named else questions.ranking(question)
    if ranking:
        by_county = re.search(r"\bcount(y|ies)\b", question.lower())
        group = "all counties" if by_county else "all states"
        arguments = {
            "geographies": [f"{group} in {state}" for state in places]
            if by_county and places
            else [group],
            **ranking,
        }
    years = [y for y in questions.years(question) if y >= POPULATION_FIRST_YEAR]
    if years:
        arguments["years"] = years[-1:] if ranking else years
    return (
        PlanStep(
            "census_get_population",
            "Population each July 1, with births, deaths and migration",
            arguments,
        ),
        PlanStep(
            "census_search_acs",
            "Only if the question is about a group: find its line first",
            {"query": " ".join(question.split())[:200]},
        ),
    )


def _indicators(
    *steps: tuple[str, list[str]],
) -> Callable[[str], tuple[PlanStep, ...]]:
    """Steps for Census's monthly and quarterly indicators, in the years asked for."""

    def build(question: str) -> tuple[PlanStep, ...]:
        years = questions.years(question)
        # A change over 12 months needs the year before too.
        when = {"start_year": years[0] - 1, "end_year": years[-1]} if years else {}
        return tuple(
            PlanStep("census_get_indicators", purpose, {"indicators": names, **when})
            for purpose, names in steps
        )

    return build


def _homeownership(question: str) -> tuple[PlanStep, ...]:
    if questions.states(question):
        purpose = (
            "Households, and those that own their home. Their ratio is the rate in the "
            "American Community Survey (ACS)"
        )
        return (_acs(purpose, ["B25003_001", "B25003_002"], question),)
    return _indicators(
        (
            (
                "The homeownership rate, not adjusted (the headline) and adjusted for "
                "season, and the rental and homeowner vacancy rates. NE, MW, SO or WE in "
                "place of US gives a region of the ones that are not adjusted"
            ),
            [
                "HV/RATE/HOR/US/NSA",
                "HV/RATE/SAHOR/US/SA",
                "HV/RATE/RVR/US/NSA",
                "HV/RATE/HVR/US/NSA",
            ],
        )
    )(question)


# Words of a question -> the names FEMA gives those incidents.
INCIDENT_TYPES = {
    "hurricane": ["Hurricane", "Tropical Storm"],
    "tropical storm": ["Hurricane", "Tropical Storm"],
    "wildfire": ["Fire"],
    "tornado": ["Tornado"],
    "flood": ["Flood"],
    "earthquake": ["Earthquake"],
    "covid": ["Biological"],
    "pandemic": ["Biological"],
}


def _disasters(question: str) -> tuple[PlanStep, ...]:
    text = question.lower()
    arguments: dict[str, Any] = {}
    states = questions.states(question)
    if states:
        arguments["states"] = states
    years = questions.years(question)
    if years:
        arguments |= {"start_year": years[0], "end_year": years[-1]}
    kinds = [k for word, names in INCIDENT_TYPES.items() if word in text for k in names]
    if kinds:
        arguments["incident_types"] = list(dict.fromkeys(kinds))
    ranking = re.search(r"\b(which|what|top|most|rank\w*)\b.*\bstates?\b", text)
    return (
        PlanStep(
            "fema_get_disaster_totals",
            "Disasters declared and FEMA's aid for them",
            arguments | {"group_by": ["state"] if ranking and not states else ["year"]},
        ),
        PlanStep(
            "fema_search_disasters",
            "The disasters with the most aid. For a named storm, put its name in "
            "`query` and drop incident_types",
            arguments | {"order_by": "largest"},
        ),
    )


def _tax_returns(question: str) -> tuple[PlanStep, ...]:
    text = question.lower()
    named = [s for s in questions.states(question) if s in STATES.values()]
    years = [y for y in questions.years(question) if y >= INCOME_FIRST_YEAR]
    when = {"years": years} if years else {}
    purpose = "Returns, adjusted gross income and income tax, by tax year"
    if not named and re.search(r"\b(which|what|top|rank\w*)\b.*\bstates?\b", text):
        arguments: dict[str, Any] = {"states": ["all states"], "rank_by": "average"}
        if years:
            arguments["years"] = years[-1:]
        return tuple(
            PlanStep(
                "irs_get_state_income",
                f"The states by average {what}. `rank_by` amount or percent_of_agi "
                "orders them otherwise",
                {**arguments, "items": [item]},
            )
            for item, what in (("agi", "income"), ("income_tax", "income tax"))
        )
    steps = [
        PlanStep("irs_get_state_income", purpose, {"states": named or ["US"], **when})
    ]
    if re.search(r"\b(millionaires?|rich\w*|wealthy|high.(earner|income)s?)\b", text):
        steps.append(
            PlanStep(
                "irs_get_state_income",
                "The same by size of income, up to $1,000,000 or more",
                {"states": named or ["US"], "by_income_class": True, **when},
            )
        )
    return tuple(steps)


def _moves(question: str) -> tuple[PlanStep, ...]:
    named = [s for s in questions.states(question) if s in STATES.values()]
    years = [y for y in questions.years(question) if y >= MIGRATION_FIRST_YEAR]
    when = {"years": years} if years else {}
    if not named:
        one = {"years": years[-1:]} if years else {}
        return tuple(
            PlanStep(
                "irs_get_state_migration",
                f"The states that {what} the most taxpayers, net",
                {"rank_by": "net_people", **extra, **one},
            )
            for what, extra in (("gained", {}), ("lost", {"lowest": True}))
        )
    totals = PlanStep(
        "irs_get_state_migration",
        "Taxpayers and income that arrived, left and the net",
        {"states": named, **when},
    )
    if len(named) > 1:
        between = PlanStep(
            "irs_get_migration_flows",
            f"Moves between {named[0]} and the others",
            {"state": named[0], "other_states": named[1:], **when},
        )
        return (between, totals)
    one = {"years": years[-1:]} if years else {}
    return (
        totals,
        PlanStep(
            "irs_get_migration_flows",
            "Where those who arrived came from",
            {"state": named[0], "rank_by": "people_in", **one},
        ),
        PlanStep(
            "irs_get_migration_flows",
            "Where those who left went",
            {"state": named[0], "rank_by": "people_out", **one},
        ),
    )


def _in_state(question: str) -> dict[str, Any]:
    """The state, if the question names one and only one."""
    states = questions.states(question)
    return {"state": states[0]} if len(states) == 1 else {}


def _bank_failures(question: str) -> tuple[PlanStep, ...]:
    arguments = _in_state(question)
    years = questions.years(question)
    if years:
        arguments |= {"start_year": years[0], "end_year": years[-1]}
    return (
        PlanStep("fdic_get_failures", "Failures by year, and each bank", arguments),
    )


def _banks(question: str) -> tuple[PlanStep, ...]:
    state = _in_state(question)
    return (
        PlanStep(
            "fdic_get_industry",
            "How many banks there are, with their assets, deposits and profits. "
            "`frequency` year goes back to 1934, for commercial banks",
            state,
        ),
        PlanStep(
            "fdic_search_banks",
            "The largest banks. For one bank, add its `name`, then pass its number to "
            "fdic_get_bank_financials",
            state,
        ),
    )


def _bank_deposits(question: str) -> tuple[PlanStep, ...]:
    national = PlanStep(
        "fdic_get_industry",
        "Deposits and branches of all commercial banks, by year",
        {"frequency": "year"},
    )
    places = tuple(
        PlanStep(
            "fdic_get_local_deposits",
            "Deposits, branches and market shares. Add `county` for one county",
            {"state": state},
        )
        for state in questions.states(question)
    )
    return places or (national,)


def _awards(question: str) -> tuple[PlanStep, ...]:
    years = [y for y in questions.years(question) if y >= AWARDS_FIRST_YEAR]
    span = {"start_year": years[0], "end_year": years[-1]} if years else {}
    year = {"fiscal_year": years[-1]} if years else {}
    agencies = places.agencies_in(question)[:2]
    spots = [{"country": name} for name in places.countries_in(question)]
    spots = (spots + [{"state": name} for name in questions.states(question)])[:2]
    steps = []
    for spot in spots:
        for who in [{"agency": agency} for agency in agencies] or [{}]:
            steps.append(
                PlanStep(
                    "usaspending_get_awards",
                    "Awards used in that place, by type. Pass location='recipient' for "
                    "awards to recipients located there",
                    spot | who | span,
                )
            )
        if not agencies:
            steps.append(
                PlanStep(
                    "usaspending_rank_awards",
                    "The agencies behind them",
                    {"by": "agency"} | spot | year,
                )
            )
    if spots:
        return tuple(steps)
    ranked = re.search(r"\b(state|countr(?:y|ies))s?\b", question.lower())
    by = "agency"
    if ranked:
        by = "state" if ranked[1] == "state" else "country"
    for agency in agencies:
        steps.append(
            PlanStep(
                "usaspending_get_awards",
                "The agency's awards by type",
                {"agency": agency} | span,
            )
        )
        if ranked:
            steps.append(
                PlanStep(
                    "usaspending_rank_awards",
                    f"Its awards by {by}",
                    {"by": by, "agency": agency} | year,
                )
            )
    if not agencies:
        steps = [
            PlanStep(
                "usaspending_rank_awards",
                f"Awards of one fiscal year by {by}. `award_type` keeps contracts or "
                "grants only",
                {"by": by} | year,
            ),
            PlanStep("usaspending_get_awards", "All awards by type and year", span),
        ]
    return tuple(steps)


def _farm(question: str) -> tuple[PlanStep, ...]:
    ranking = questions.ranking(question)
    places = questions.states(question) or (["all states"] if ranking else [])
    arguments: dict[str, Any] = {
        "series_ids": ["FIANTFI--P", "CRAAC--VAP", "GPAGPTLVAP"]
    }
    if places:
        arguments["places"] = places
    return (
        PlanStep(
            "ers_get_farm_finances",
            "Net farm income, sales of farm products and government payments",
            arguments,
        ),
        PlanStep(
            "ers_search_farm_series",
            "Only for one crop, animal, cost or asset: find its series first",
            {"query": " ".join(question.split())[:200]},
        ),
    )


def _food_security(question: str) -> tuple[PlanStep, ...]:
    places = questions.states(question)
    if not places and questions.ranking(question):
        places = ["all states"]
    return (
        PlanStep(
            "ers_get_food_security",
            "The share of households that are food insecure",
            {"places": places} if places else {},
        ),
    )


def _climate(question: str) -> tuple[PlanStep, ...]:
    text = question.lower()
    wet = re.search(r"\b(rain\w*|precipitation|wet\w*|dr(y|ie)\w*)\b", text)
    arguments: dict[str, Any] = {"measure": "precipitation"} if wet else {}
    season = re.search(r"\b(winter|spring|summer|fall|autumn)\b", text)
    named = [m for m in range(1, 13) if re.search(rf"\b{month_name[m]}\b", question)]
    if named:
        arguments |= {"span": "month", "month": named[0]}
    elif season:
        arguments["span"] = season[0].replace("autumn", "fall")
    elif "so far" in text or "year to date" in text:
        arguments["span"] = "year_to_date"
    elif not re.search(r"\bmonth", text):
        arguments["span"] = "year"
    years = questions.years(question)
    counties = questions.counties(question)
    states = questions.states(question)
    asks_for = re.search(r"\b(states|which state|count(y|ies))\b", text)
    if asks_for and not counties:
        ranking = arguments | ({"year": years[-1]} if years else {})
        if re.search(r"\bcount(y|ies)\b", text):
            ranking["level"] = "county"
            if len(states) == 1 and states[0] != "District of Columbia":
                ranking["state"] = states[0]
        if re.search(r"\b(cold|cool|dr(y|ie))\w*\b", text):
            ranking["order"] = "lowest"
        return (PlanStep("noaa_rank_places", "The places in order", ranking),)
    if years:
        arguments |= {"start_year": years[0], "end_year": years[-1]}
    places = counties or states or ["US"]
    return (
        PlanStep(
            "noaa_get_climate",
            "The value, its difference from normal and its rank among all years",
            {"places": places, **arguments},
        ),
    )


# What one BLS call takes without a key.
IDS_PER_CALL = 25


def _found(
    purpose: str, find: Callable[[str], search.Found]
) -> Callable[[str], tuple[PlanStep, ...]]:
    """Steps for the series of the state, industry or occupation a question names."""

    def build(question: str) -> tuple[PlanStep, ...]:
        ids = [
            series.series_id
            for series in find(question).series
            if series.series_id not in BY_ID
        ]
        # A comparison of every state needs the newest figure, not three years of each.
        tool = "bls_get_latest" if len(ids) > IDS_PER_CALL else "bls_get_series"
        return tuple(
            PlanStep(tool, purpose, {"series_ids": ids[i : i + IDS_PER_CALL]})
            for i in range(0, len(ids), IDS_PER_CALL)
        )

    return build


# Words of a question -> the series whose total they name, as calc_ tools write it.
TOTALS = (
    (r"\bdebt\b", "treasury", "debt/total"),
    (r"\bdeficit\b", "treasury", "budget/deficit"),
    (r"\b(spend\w*|spent|outlays?)\b", "treasury", "budget/outlays"),
    (r"\b(receipts|revenue)\b", "treasury", "budget/receipts"),
)
CONSUMER_DEBT = re.compile(r"\b(consumer|household|credit card|student|loans?)\b")


def _per_person(question: str) -> tuple[PlanStep, ...]:
    text = question.lower()
    if re.search(r"\bincomes?\b", text):
        return (_acs("Income per person, a survey estimate", ["B19301_001"], question),)
    # Treasury's totals are national, and other debts are not the government's.
    if questions.states(question) or CONSUMER_DEBT.search(text):
        return ()
    years = [y for y in questions.years(question) if y >= POPULATION_FIRST_YEAR]
    # A total for the year, except the debt, which is an amount on a date.
    periods = [f"FY{year}" for year in years]
    for pattern, source, series_id in TOTALS:
        if re.search(pattern, text):
            arguments: dict[str, Any] = {"source": source, "series_id": series_id}
            if periods or series_id != "debt/total":
                arguments["periods"] = periods or ["latest"]
            return (
                PlanStep(
                    "calc_per_person", "The total divided by the population", arguments
                ),
            )
    return ()


def _sum_of_places(question: str) -> tuple[PlanStep, ...]:
    """Poor people in several counties or states, the usual sum of ACS estimates."""
    states = questions.states(question)
    places = questions.counties(question) or states
    if len(places) == 1:
        names = re.findall(r"((?:[A-Z][\w.'-]+ ){1,3}(?:County|Parish))\b", question)
        places = [f"{name}, {states[0]}" for name in dict.fromkeys(names)]
    if len(places) < 2 or not re.search(r"\b(poor|poverty)\b", question.lower()):
        return ()
    arguments: dict[str, Any] = {
        "variables": ["B17001_002"],
        "geographies": places,
        "of_variables": ["B17001_001"],
        # The 1-year estimates leave out counties under 65,000 people.
        "dataset": "1-year" if places == states else "5-year",
    }
    years = [y for y in questions.years(question) if y >= ACS_FIRST_YEAR]
    if years:
        arguments["year"] = years[-1]
    purpose = "People below the poverty line in all of them, and their share"
    return (PlanStep("calc_acs_total", purpose, arguments),)


def _real_wages(question: str) -> tuple[PlanStep, ...]:
    if questions.states(question) or not re.search(
        r"\b(wages?|pay|earnings|salar(y|ies))\b", question.lower()
    ):
        return ()
    years = [str(year) for year in questions.years(question)][: MAX_PERIODS - 1]
    years = years or [str(REPORT_YEAR)]
    if len(years) < 2:
        years.append("latest")
    return (
        PlanStep(
            "calc_real_values",
            "Average hourly earnings before and after inflation",
            {"source": "bls", "series_id": "CES0500000003", "periods": years},
        ),
    )


TOPICS = (
    Topic(
        "Amounts per person",
        ("per person", "per capita", "per head", "each american", "per resident"),
        (),
        (
            (
                "Divide with calc_per_person, not by hand: it uses the population of "
                "the same year and cites both figures. For another total, give it that "
                "series as check_answer writes it."
            ),
            (
                "Do not divide median incomes or wages by people. The ACS publishes "
                "income per person, in B19301_001."
            ),
        ),
        _per_person,
    ),
    Topic(
        "Sums and shares of survey estimates",
        (
            "combined",
            "add up",
            "adds up",
            "added up",
            "added together",
            "put together",
            "taken together",
        ),
        (),
        (
            (
                "Add or divide ACS estimates with calc_acs_total, not by hand: it gives "
                "the margin of error of the result. census_search_acs finds the lines."
            ),
        ),
        _sum_of_places,
    ),
    Topic(
        "Real values, adjusted for inflation",
        (
            "real wage",
            "real pay",
            "real earnings",
            "real terms",
            "real hourly",
            "real average",
            "real salary",
            "real salaries",
            "constant dollars",
            "purchasing power",
            "buying power",
            "adjusted for inflation",
            "adjusting for inflation",
            "inflation-adjusted",
            "after inflation",
            "keep up with inflation",
            "kept up with inflation",
            "outpaced inflation",
        ),
        (),
        (
            (
                "Adjust with calc_real_values, not by hand, and say which price index "
                "and which dollars it used. For another series, give it that series as "
                "check_answer writes it."
            ),
            (
                "Average hourly earnings also move when the mix of jobs changes, as in "
                "2020, when many low-wage jobs were lost."
            ),
        ),
        _real_wages,
    ),
    Topic(
        "Consumer prices and inflation",
        ("inflation", "cpi", "consumer price", "cost of living", "price index"),
        (
            _series(
                "The all-items index, adjusted (CUSR0000SA0) and not adjusted "
                "(CUUR0000SA0) for season",
                "CUSR0000SA0",
                "CUUR0000SA0",
            ),
            _series("The index without food and energy (core)", "CUSR0000SA0L1E"),
        ),
        (
            (
                "These are index levels, not rates. Compute a one-month change from "
                "CUSR0000SA0 and a 12-month change from CUUR0000SA0, as BLS does in its "
                "headlines, and say it is computed."
            ),
            # bls.gov/cpi/notices/2026/12m-changes-202610.htm, read 2026-12-22.
            (
                "BLS collected no prices in October 2025, so most October 2025 indexes "
                "and the October 2026 12-month changes that need them do not exist. Say "
                "so instead of estimating them."
            ),
        ),
    ),
    Topic(
        "Producer prices",
        ("producer price", "ppi", "wholesale price"),
        (_series("The final-demand index", "WPSFD4"),),
        ("This is an index level, not a rate.",),
    ),
    Topic(
        "Industrial production and capacity utilization",
        (
            "industrial production",
            "industrial output",
            "industrial capacity",
            "factory output",
            "factory production",
            "manufacturing output",
            "manufacturing production",
            "mining output",
            "capacity utilization",
            "vehicle assembly",
            "vehicle assemblies",
            "vehicle production",
            "car production",
            "auto production",
            "g.17",
        ),
        (
            PlanStep(
                "frb_get_series",
                "Industrial production, total and manufacturing, and capacity "
                "utilization, all adjusted for season",
                {"series_names": ["IP.B50001.S", "IP.B00004.S", "CAPUTL.B50001.S"]},
            ),
            PlanStep(
                "frb_search_series",
                "The series of one industry or product. Replace the query",
                {"query": "motor vehicle assemblies"},
            ),
        ),
        (
            (
                "Production is an index, not a rate or a dollar amount. Compute percent "
                "changes from the adjusted index and say they are computed. Capacity "
                "utilization is a percent: give its change in percentage points."
            ),
            (
                "The Board revises recent months in each release, and longer spans once a "
                "year. Do not repeat a figure from an earlier release as if it stood."
            ),
        ),
    ),
    Topic(
        "Consumer credit",
        (
            "consumer credit",
            "consumer debt",
            "household debt",
            "consumer borrowing",
            "credit card",
            "revolving credit",
            "nonrevolving credit",
            "student loan",
            "student debt",
            "auto loan",
            "car loan",
            "personal loan",
            "g.19",
        ),
        (
            PlanStep(
                "frb_get_series",
                "Consumer credit outstanding: total, revolving (mostly credit cards) "
                "and nonrevolving, adjusted for season",
                {"series_names": ["DTCTL.M", "DTCTLR.M", "DTCTLN.M"]},
            ),
            PlanStep(
                "frb_get_series",
                "Its growth, as an annual rate",
                {
                    "series_names": [
                        "DTCTL_@%A_BA.M",
                        "DTCTLR_@%A_BA.M",
                        "DTCTLN_@%A_BA.M",
                    ]
                },
            ),
            PlanStep(
                "frb_get_series",
                "Student loans, motor vehicle loans, and the interest rates on credit "
                "cards, 60-month new car loans and personal loans",
                {
                    "series_names": [
                        "DTCTLNS_N.M",
                        "DTCTLNV_N.M",
                        "RIFSPBCICCI_N.M",
                        "RIFLPBCIANM60_N.M",
                        "RIFLPBCIPLM24_N.M",
                    ]
                },
            ),
        ),
        (
            (
                "Consumer credit leaves out mortgages and other loans secured by real "
                "estate, so it is not total household debt."
            ),
            (
                "For growth, use the Board's own percent-change series. It removes breaks "
                "in the data, which a change computed from the levels would count."
            ),
            (
                "Student loans, motor vehicle loans and interest rates come out once a "
                "quarter. Give the month of the figure."
            ),
        ),
    ),
    Topic(
        "Unemployment and participation",
        (
            "unemployment",
            "unemployed",
            "jobless",
            "labor force",
            "labour force",
            "participation rate",
        ),
        (
            _series(
                "The unemployment rate, adjusted (LNS14000000) and not adjusted "
                "(LNU04000000) for season",
                "LNS14000000",
                "LNU04000000",
            ),
            _series(
                "The labor force participation rate and the employment-population ratio",
                "LNS11300000",
                "LNS12300000",
            ),
        ),
        (
            "Say whether a rate is seasonally adjusted: the two versions differ.",
            (
                "State rates come from a different programme (LAUS) than the national "
                "rate, and the newest month is preliminary."
            ),
        ),
        _found("The same measure for the states in the question", search.local_series),
    ),
    Topic(
        "Payroll jobs",
        (
            "payroll",
            "nonfarm",
            "employment",
            "jobs added",
            "add jobs",
            "job growth",
            "job",
            "hiring",
        ),
        (_series("Total nonfarm employment, in thousands", "CES0000000001"),),
        (
            (
                "The series is a level. Jobs added in a month is that month minus the one "
                "before."
            ),
            (
                "BLS revises recent months. Give the current figure, and do not repeat one "
                "from an earlier release as if it still stood."
            ),
        ),
    ),
    Topic(
        "Wages and hours",
        (
            "wage",
            "earnings",
            "earn",
            "hourly pay",
            "pay",
            "paid",
            "salary",
            "salaries",
            "hours worked",
            "occupation",
        ),
        (
            _series(
                "Average hourly earnings and weekly hours, private sector",
                "CES0500000003",
                "CES0500000002",
            ),
            _series(
                "The Employment Cost Index, which holds the mix of jobs fixed",
                "CIS1010000000000I",
            ),
        ),
        (
            "These are in current dollars, not adjusted for inflation.",
            (
                "Wages by occupation (series starting with OE) are for May of the year "
                "shown, before tax, and leave out the self-employed. Say whether you "
                "give the median or the mean. Some occupations, such as teachers, have "
                "yearly wages only: the footnote of a missing value says why."
            ),
            (
                "For an occupation that no step names, call bls_search_series with it. "
                "BLS serves only the latest year of these wages, so do not claim a trend."
            ),
        ),
        _found("Wages of the occupation in the question", search.wage_series),
    ),
    Topic(
        "Job openings and quits",
        (
            "job opening",
            "jolts",
            "vacancy",
            "vacancies",
            "quit",
            "resignation",
            "hires",
            "layoff",
            "laid off",
            "job separation",
            "labor turnover",
            "job turnover",
        ),
        (
            _series(
                "Job openings, hires, quits and layoffs, in thousands",
                "JTS000000000000000JOL",
                "JTS000000000000000HIL",
                "JTS000000000000000QUL",
                "JTS000000000000000LDL",
            ),
        ),
        (
            (
                "Openings are counted on the last business day of the month; hires, "
                "quits and layoffs over the whole month. Say whether a figure is a level "
                "or a rate."
            ),
            search.STATE_TURNOVER_NOTE,
        ),
        _found(
            "The rates, or the industry or state in the question",
            search.turnover_series,
        ),
    ),
    Topic(
        "Treasury yields and other market interest rates",
        (
            "treasury yield",
            "treasury rate",
            "treasury bill",
            "treasury note",
            "treasury bond",
            "bond yield",
            "bond rate",
            "government bond",
            "t-bill",
            "yield curve",
            "tips yield",
            "real yield",
            *(
                f"{years}{mark}year {what}"
                for years in (1, 2, 3, 5, 7, 10, 20, 30, "ten", "thirty")
                for mark in "- "
                for what in ("treasury", "yield", "note", "bond")
            ),
            "prime rate",
            "discount rate",
            "discount window",
            "commercial paper",
            "h.15",
        ),
        (
            PlanStep(
                "frb_get_series",
                "The newest yields of 3-month, 2-year, 10-year and 30-year Treasury "
                "securities, by day",
                {
                    "series_names": [
                        "RIFLGFCM03_N.B",
                        "RIFLGFCY02_N.B",
                        "RIFLGFCY10_N.B",
                        "RIFLGFCY30_N.B",
                    ],
                    "latest": 5,
                },
            ),
            PlanStep(
                "frb_get_series",
                "The 10-year yield by month, for its history. Replace the years, or "
                "write .A for .M to get years",
                {"series_names": ["RIFLGFCY10_N.M"]},
            ),
            PlanStep(
                "frb_get_series",
                "The bank prime rate and the Fed's discount rate now",
                {"series_names": ["RIFSPBLP_N.D", "RIFSRP_F02_N.D"], "latest": 1},
            ),
            PlanStep(
                "frb_search_series",
                "Other maturities, inflation-indexed yields, Treasury bills and "
                "commercial paper. Replace the query",
                {"query": "10-year inflation-indexed Treasury yield"},
            ),
            PlanStep(
                "treasury_get_interest_rates",
                "Only if the question is about the average rate the government pays on "
                "its bonds, notes or bills",
                {},
            ),
        ),
        (
            (
                "These are market yields: what buyers earn at that day's price. The "
                "average rate the government pays on its debt is another figure "
                "(treasury_get_interest_rates)."
            ),
            (
                "Say whether a rate is for one day or an average of a month or year, and "
                "give its date. The newest one is not today's."
            ),
            (
                "Give a change in percentage points, not in percent. The slope of the "
                "yield curve is one yield minus another on the same day; say it is "
                "computed."
            ),
            (
                "The series named RIFSGFS are Treasury bills quoted on a discount basis, "
                "which gives a lower number. Do not compare them with these yields."
            ),
        ),
    ),
    Topic(
        "Federal funds and overnight interest rates",
        (
            "interest rate",
            "federal funds",
            "fed funds",
            "fed rate",
            "policy rate",
            "target range",
            "rate cut",
            "rate hike",
            "cut rates",
            "raise rates",
            "raised rates",
            "monetary policy",
            "fomc",
            "effr",
            "obfr",
            "sofr",
            "bgcr",
            "tgcr",
            "repo rate",
            "overnight rate",
        ),
        (
            PlanStep(
                "nyfed_get_rates",
                "The effective federal funds rate with the Fed's target range, and SOFR",
                {"rates": ["EFFR", "SOFR"]},
            ),
            PlanStep(
                "nyfed_get_target_changes",
                "When the Fed raised or lowered its target, and the target now",
                {},
            ),
        ),
        (
            (
                "The target range is what the Fed sets. The effective rate (EFFR) is what "
                "banks paid each other that day. Say which one you give."
            ),
            (
                "The newest rate is for the business day before it was published. Give "
                "its date, and do not call it today's rate."
            ),
            (
                "Pass on the notice in provenance and the copyright line in the citation: "
                "the New York Fed requires both."
            ),
        ),
    ),
    Topic(
        "Productivity",
        ("productivity", "output per hour"),
        (_series("Nonfarm business labor productivity", "PRS85006092"),),
        (
            (
                "The values are percent changes from the previous quarter at an annual "
                "rate, not levels. PRS85006091 has the change from a year earlier."
            ),
        ),
    ),
    Topic(
        "Trade in goods",
        ("trade", "export", "import", "trading partner"),
        (),
        (
            (
                "Balance is exports minus imports, seen from the United States: negative "
                "is a U.S. deficit. Say whose deficit it is."
            ),
            (
                "The newest year is usually incomplete. Do not give it as an annual "
                "figure or compare it with a full year."
            ),
            "Goods only, in current dollars, not seasonally adjusted.",
        ),
        _trade,
    ),
    Topic(
        "Household income",
        ("household income", "median income", "income inequality", "gini"),
        (),
        (
            (
                "The two medians come from different surveys and differ. Give both, name "
                "the survey beside each, and never mix them in one comparison."
            ),
            (
                "Compare years within one table of the income report, whose dollars are "
                "adjusted to one year. Each ACS year is in its own dollars."
            ),
        ),
        _household_income,
    ),
    Topic(
        "Poverty",
        ("poverty", "poverty rate", "poor people", "supplemental poverty measure"),
        (),
        (
            (
                "There are three measures. The official rate and the Supplemental "
                "Poverty Measure (SPM) come from the yearly poverty report, and the ACS "
                "rate from a larger survey. Name the measure beside each figure, and "
                "never compare one with another."
            ),
            (
                "The report is for the nation. For a state use the ACS, or the 3-year "
                "average of the report. calc_acs_total turns the ACS counts into a rate "
                "with its margin of error."
            ),
            (
                "For counties, the ACS covers five years at a time and one state per "
                "call. Census recommends its SAIPE estimates for small counties, which "
                "this server does not have: "
                "https://www.census.gov/programs-surveys/saipe.html"
            ),
        ),
        _poverty,
    ),
    Topic(
        "Health insurance",
        (
            "health insurance",
            "health coverage",
            "medicaid coverage",
            "without insurance",
            "uninsured rate",
            "uninsured people",
            "people uninsured",
            "uninsured american",
            "uninsured children",
            "is uninsured",
            "are uninsured",
            "were uninsured",
        ),
        (),
        (
            (
                "In the yearly report, uninsured means without coverage for the whole "
                "calendar year. The ACS asks about the day of the interview. Name the "
                "survey, and never compare one with the other."
            ),
            "People can have several types of coverage, so the types do not add up.",
        ),
        _health_insurance,
    ),
    Topic(
        "Population and origin",
        (
            "population",
            "births",
            "deaths",
            "migration",
            "people live",
            "demographic",
            "ancestry",
            "descent",
            "origin",
            "hispanic",
            "latino",
            "latina",
            "immigrant",
            "foreign-born",
            "diaspora",
            # "Dominican" alone is most often the Dominican Republic.
            *(name for name in questions.ORIGINS if name != "dominican"),
        ),
        (),
        (
            (
                "census_get_population is the official count between censuses, from "
                "2020 on, and has no margin of error. Take a change from one vintage: "
                "never subtract figures of two vintages, or of it and the ACS."
            ),
            (
                "ACS figures are survey estimates. Before saying one grew or fell, run "
                "calc_difference_test with both estimates and margins of error, and "
                "report the change only if it is significant."
            ),
            (
                "Hispanic origin is how people identify themselves, wherever they were "
                "born. It is not the number of immigrants from that country."
            ),
        ),
        _population,
    ),
    Topic(
        "Moves between states, from tax returns",
        (
            "migration",
            "state-to-state",
            "moving to",
            "moving from",
            "moving out",
            "moved from",
            "moved out",
            "people moving",
            "people moved",
            "people move",
            "people leaving",
            "people leave",
            "people left",
            "taxpayers leaving",
            *(f"leaving {name.lower()}" for name in STATES.values()),
        ),
        (),
        (
            (
                "The IRS counts people on tax returns filed two years in a row, not all "
                "movers. Its figures differ from the Census estimates of domestic "
                "migration: name the source and never mix the two."
            ),
            (
                "Income is what movers reported after the move. Do not call it income "
                "that one state lost or another gained."
            ),
            (
                "The counts from 2011-2012 to 2017-2018 jump for reasons other than real "
                "moves. Do not describe a trend that uses them."
            ),
            (
                "2023-2024 compares the returns filed in 2023 and in 2024. Give both "
                "years, not one."
            ),
        ),
        _moves,
    ),
    Topic(
        "National debt",
        (
            "national debt",
            "federal debt",
            "public debt",
            "government debt",
            "us debt",
            "treasury debt",
            "debt limit",
            "debt ceiling",
            "debt held by the public",
            "government owe",
        ),
        (
            PlanStep("treasury_get_debt", "The newest daily figures", {}),
            PlanStep(
                "treasury_get_debt",
                "The total at the end of each fiscal year. `start` and `end` reach "
                "back to 1789",
                {"frequency": "fiscal_year"},
            ),
        ),
        (
            (
                "Say which debt it is. The total includes what the government owes its "
                "own trust funds; debt held by the public does not."
            ),
            (
                "The debt limit applies to a slightly different amount, which these "
                "tools do not have."
            ),
        ),
    ),
    Topic(
        "Federal budget: receipts, spending and the deficit",
        (
            "deficit",
            "budget surplus",
            "federal budget",
            "federal spending",
            "government spending",
            "government spend",
            "federal outlay",
            "federal revenue",
            "government revenue",
            "tax revenue",
            "tariff revenue",
            "customs duty",
            "customs duties",
            "income tax",
            "corporate tax",
        ),
        (
            PlanStep(
                "treasury_get_budget",
                "Receipts, outlays and the deficit by fiscal year",
                {},
            ),
            PlanStep(
                "treasury_get_budget_breakdown",
                "Receipts by source and outlays by function. Pass a September in "
                "`months` for a full fiscal year",
                {},
            ),
        ),
        (
            "This is the federal budget deficit, not the trade deficit.",
            (
                "Fiscal years run from October to September. Do not compare a year that "
                "is not over with a full one."
            ),
        ),
    ),
    Topic(
        "Income and tax on tax returns, by state",
        (
            "adjusted gross income",
            "agi",
            "tax return",
            "irs",
            "taxpayer",
            "tax filer",
            "federal income tax",
            "income tax",
            "millionaire",
            "average tax rate",
        ),
        (),
        (
            (
                "These are tax returns, not households, and many people do not file. "
                "For household income use the Census figures instead."
            ),
            (
                "Averages here are means, which very high incomes raise. The IRS file "
                "has no median."
            ),
            (
                "The amounts are for a tax year. The Treasury's receipts are for a "
                "fiscal year and count money when it is paid, so the two do not match."
            ),
        ),
        _tax_returns,
    ),
    Topic(
        "Federal contracts, grants and aid",
        (
            "federal contract",
            "government contract",
            "defense contract",
            "federal contractor",
            "contractor",
            "federal grant",
            "government grant",
            "grant",
            "federal award",
            "federal money",
            "federal fund to",
            # The budget topic above has these too, and comes first.
            "federal spending",
            "government spending",
            "government spend",
            "foreign aid",
            "foreign assistance",
            "aid to",
            "usaid",
            "usaspending",
        ),
        (),
        (
            (
                "These are obligations, not outlays. For what the government spent in "
                "total or by function, use treasury_get_budget."
            ),
            (
                "Say whether a place is where the money is used or where the recipient "
                "is: the two totals can differ widely."
            ),
            (
                "Awards in a foreign country are not the same as foreign aid. They "
                "include Social Security paid to people who live there, embassy costs "
                "and military contracts, so name the agencies. ForeignAssistance.gov has "
                "the official aid totals."
            ),
        ),
        _awards,
    ),
    Topic(
        "Interest on the national debt",
        (
            "interest on the debt",
            "interest on the national debt",
            "interest on the federal debt",
            "interest on its debt",
            "rate on the debt",
            "rate on the national debt",
            "rate on the federal debt",
            "interest payment",
            "interest expense",
            "net interest",
            "debt service",
        ),
        (
            PlanStep(
                "treasury_get_budget_breakdown",
                "Net interest, the figure the budget uses",
                {"categories": ["Net Interest"]},
            ),
            PlanStep(
                "treasury_get_interest_expense",
                "Gross interest by fiscal year, with what is paid to trust funds",
                {},
            ),
            PlanStep(
                "treasury_get_interest_rates",
                "The average rate paid on the debt",
                {"security": "Total Interest-bearing Debt"},
            ),
        ),
        (
            "Net and gross interest differ by hundreds of billions. Say which one it is.",
        ),
    ),
    Topic(
        "Retail sales",
        (
            "retail sale",
            "retail spending",
            "retail and food services",
            "store sale",
            "restaurant sale",
            "online sale",
            "e-commerce",
        ),
        (),
        (
            (
                "Sales are in millions of dollars and are not adjusted for prices, so "
                "part of a rise is inflation. The newest month is an advance estimate."
            ),
            (
                "Use the adjusted series (SA) to compare months. Never mix SA and NSA "
                "in one change."
            ),
        ),
        _indicators(
            (
                (
                    "Total retail and food services sales and their monthly percent "
                    "change, adjusted for season. census_search_indicators finds one kind "
                    "of store"
                ),
                ["MARTS/44X72/SM/US/SA", "MARTS/44X72/MPCSM/US/SA"],
            ),
        ),
    ),
    Topic(
        "Home building: permits, starts and completions",
        (
            "housing start",
            "building permit",
            "housing permit",
            "housing completion",
            "homebuilding",
            "home building",
            "home construction",
            "housing construction",
            "residential construction",
            "homes built",
            "houses built",
            "housing units built",
            "homes being built",
            "houses being built",
        ),
        (),
        (
            (
                "The adjusted figures are annual rates: the month's pace kept up for a "
                "year. The homes started in the month itself are in the NSA series, "
                "RESCONST/STARTS/TOTAL/US/NSA."
            ),
            (
                "Census revises building permits a few days after the release, so they can "
                "differ from the press release."
            ),
            (
                "These have regions but no states. Monthly changes are often within the "
                "sampling error, so give it with them."
            ),
        ),
        _indicators(
            (
                (
                    "Units started, authorized by permits and completed, in thousands, at "
                    "annual rates. SINGLE in place of TOTAL gives single-family homes"
                ),
                [
                    "RESCONST/ASTARTS/TOTAL/US/SA",
                    "RESCONST/APERMITS/TOTAL/US/SA",
                    "RESCONST/ACOMPLETIONS/TOTAL/US/SA",
                ],
            ),
        ),
    ),
    Topic(
        "Construction spending",
        (
            "construction spending",
            "spending on construction",
            "spent on construction",
            "construction put in place",
            "construction outlay",
            "factory construction",
            "highway construction",
        ),
        (),
        (
            (
                "The adjusted dollar figures are annual rates, not the month's spending, "
                "and are not adjusted for prices. The newest month is preliminary."
            ),
        ),
        _indicators(
            (
                (
                    "Total, residential and nonresidential, in millions of dollars at "
                    "annual rates. V in place of T gives private and P public spending"
                ),
                ["VIP/AXXXX/T/US/SA", "VIP/A00XX/T/US/SA", "VIP/ANRXX/T/US/SA"],
            ),
            (
                "The monthly percent change of the total",
                ["VIP/XXXX/MPCT/US/SA"],
            ),
        ),
    ),
    Topic(
        "Homeownership and vacant homes",
        (
            "homeownership",
            "home ownership",
            "homeowner",
            "own their home",
            "own a home",
            "own their own home",
            "vacancy rate",
            "rental vacancy",
            "vacant home",
            "vacant house",
            "vacant housing",
        ),
        (),
        (
            (
                "The homeownership rate is the share of occupied homes whose owner lives in "
                "them, not the share of people who own one."
            ),
        ),
        _homeownership,
    ),
    Topic(
        "House prices",
        (
            "house price",
            "home price",
            "housing price",
            "price of a house",
            "price of a home",
            "price of houses",
            "price of homes",
            "home value",
            "house value",
            "housing market",
            "real estate",
            "hpi",
            "fhfa",
        ),
        (
            PlanStep(
                "fhfa_get_house_prices",
                "The monthly national index, FHFA's headline",
                {"places": ["USA"], "frequency": "monthly"},
            ),
            PlanStep(
                "fhfa_get_house_prices",
                "The quarterly index. In `places`, put the states or metros of the "
                "question; fhfa_search_places gives metro codes",
                {"places": ["USA"]},
            ),
            PlanStep(
                "fhfa_rank_house_prices",
                "Where prices rose the most. `order` lowest gives the opposite, and "
                "`level` metro ranks metros",
                {"level": "state"},
            ),
        ),
        (
            (
                "The index measures how prices changed, not what a house costs. It has "
                "no average or median price: do not turn it into dollars."
            ),
            (
                "Name the index. Purchase-only is the headline; all-transactions "
                "includes appraisals and is not seasonally adjusted, so the two differ."
            ),
        ),
    ),
    Topic(
        "Births and fertility",
        (
            "birth",
            "birth rate",
            "born",
            "fertility",
            "teen birth",
            "teen pregnancy",
            "preterm",
            "premature",
            "cesarean",
            "c-section",
            "low birthweight",
        ),
        (
            PlanStep(
                "cdc_get_birth_rates",
                "The general fertility rate by month, for the nation. `topics` has "
                "rates by age of mother, preterm births and others",
                {},
            ),
            PlanStep(
                "cdc_get_birth_death_counts",
                "Number of births by month. `states` takes full state names",
                {"measure": "births"},
            ),
        ),
        (
            (
                "The counts stop well before the rates do. Say which month a count is "
                "for, and do not present it as current. For newer births by state, "
                "census_get_population has yearly ones, from July to June."
            ),
            "These are provisional figures. Say so.",
        ),
    ),
    Topic(
        "Deaths and causes of death",
        (
            "death",
            "death rate",
            "die",
            "died",
            "mortality",
            "cause of death",
            "causes of death",
            "heart disease",
            "cancer",
            "covid",
            "overdose",
            "drug overdose",
            "suicide",
            "homicide",
            "gun death",
        ),
        (
            PlanStep(
                "cdc_get_deaths",
                "Number of deaths by month, all causes. `states` takes full state "
                "names, and `frequency` can be 'year'",
                {},
            ),
            PlanStep(
                "cdc_get_death_rates",
                "National death rates by month. Name the causes in `causes`",
                {},
            ),
            PlanStep(
                "cdc_get_state_death_rates",
                "Death rates for every state. Name the causes in `causes`",
                {},
            ),
            PlanStep(
                "cdc_get_leading_causes",
                "Final deaths for the ten leading causes, 1999 to 2017",
                {},
            ),
        ),
        (
            "All but the 1999 to 2017 figures are provisional. Say so.",
            (
                "Compare places and years with the rates adjusted for age, not with the "
                "number of deaths."
            ),
            "Do not add causes: some deaths are counted under two of them.",
        ),
    ),
    Topic(
        "Infant and maternal mortality",
        (
            "infant mortality",
            "infant death",
            "baby death",
            "neonatal",
            "sids",
            "maternal mortality",
            "maternal death",
        ),
        (
            PlanStep(
                "cdc_get_infant_maternal_mortality",
                "Infant mortality by month, for the nation",
                {"kind": "infant"},
            ),
            PlanStep(
                "cdc_get_infant_maternal_mortality",
                "Maternal mortality by month, for the nation",
                {"kind": "maternal"},
            ),
        ),
        ("These are provisional figures. Say so.",),
    ),
    Topic(
        "Green cards and naturalizations",
        (
            "green card",
            "permanent resident",
            "permanent residence",
            "permanent residency",
            "naturalization",
            "naturalized",
            "naturalize",
            "new citizen",
            "became citizens",
            "become citizens",
            "us citizenship",
            "immigration",
        ),
        (),
        (
            (
                "These count people who got the status in a fiscal year, by country of "
                "birth. For how many immigrants live in the US, use the ACS."
            ),
            (
                "The newest figures are for fiscal 2024. Say so if the question asks "
                "about a later year, and do not estimate it."
            ),
        ),
        _immigration,
    ),
    Topic(
        "Border encounters",
        (
            "border encounter",
            "encounter",
            "apprehension",
            "border patrol",
            "border crossing",
            "crossed the border",
            "cross the border",
            "illegal crossing",
            "southwest border",
            "southern border",
            "northern border",
            "mexican border",
            "mexico border",
            "canadian border",
            "canada border",
            "migrant",
            "title 42",
            "cbp",
        ),
        (),
        (
            (
                "An encounter is an event, not a person, and not an entry into the "
                "country. Do not call the figure a number of migrants."
            ),
            (
                "The newest fiscal year is usually incomplete. Compare it with "
                "same_months_year_earlier, never with a full year."
            ),
        ),
        _encounters,
    ),
    Topic(
        "Disasters and federal disaster aid",
        (
            "disaster",
            "fema",
            "fema pay",
            "fema paid",
            "fema aid",
            "disaster aid",
            "disaster relief",
            "hurricane",
            "tropical storm",
            "wildfire",
            "tornado",
            "tornadoes",
            "flood",
            "flooding",
            "earthquake",
            "emergency declaration",
            "hazard mitigation",
        ),
        (),
        (
            (
                "The amounts are FEMA's aid to date for the disasters declared in each "
                "year. They are not the damage caused, nor all federal aid."
            ),
            (
                "Count declarations, not events: a storm has one in each state it hit. A "
                "year not over, or one with COVID-19 (2020), does not compare with others."
            ),
            "FEMA requires the notice in provenance: pass it on with the figures.",
        ),
        _disasters,
    ),
    Topic(
        "Bank failures",
        (
            "bank failure",
            "failed bank",
            "bank fail",
            "bank failed",
            "banks failed",
            "how many banks failed",
            "bank collapse",
            "bank collapsed",
            "banks collapsed",
            "bank closure",
            "banking crisis",
            "bank run",
            "savings and loan crisis",
            "silicon valley bank",
        ),
        (),
        (
            (
                "Say whether you count failures only, or also banks that got assistance "
                "and stayed open (include_assistance)."
            ),
            "The loss is an estimate of what the insurance fund lost, not depositors.",
        ),
        _bank_failures,
    ),
    Topic(
        "Banks: number, size and profits",
        (
            "number of banks",
            "how many banks",
            "largest bank",
            "biggest bank",
            "banking industry",
            "banking sector",
            "banking system",
            "commercial bank",
            "savings institution",
            "bank asset",
            "bank profit",
            "bank earnings",
            "bank loan",
            "uninsured deposit",
            "fdic",
        ),
        (),
        (
            (
                "FDIC's figures are for banks, not for the holding companies that own "
                "them. JPMorgan Chase & Co. is larger than JPMorgan Chase Bank."
            ),
            (
                "A state's total covers the banks with their head office there, with all "
                "their business elsewhere. It is not the banking done in the state."
            ),
        ),
        _banks,
    ),
    Topic(
        "Bank deposits and branches by place",
        ("bank deposit", "bank branch", "bank branches", "local bank"),
        (),
        (
            (
                "Banks choose the office where they book deposits, so a place with a "
                "large head office shows more than its people have saved."
            ),
        ),
        _bank_deposits,
    ),
    Topic(
        "Food prices",
        (
            "food price",
            "food inflation",
            "food cost",
            "cost of food",
            "price of food",
            "grocery",
            "groceries",
            "restaurant price",
            "eating out",
            "egg price",
            "price of eggs",
            "beef price",
            "price of beef",
            "meat price",
            "milk price",
            "price of milk",
        ),
        (
            PlanStep(
                "ers_get_food_prices",
                "Changes so far, and USDA's forecast for this year and next. `items` "
                "narrows it, such as eggs",
                {},
            ),
        ),
        (
            (
                "A forecast is not a published price. Give its interval, and do not "
                "mix the 12-month change with the change in the yearly average."
            ),
        ),
    ),
    Topic(
        "Farm income, sales, costs and subsidies",
        (
            "farm",
            "farmer",
            "farming",
            "agriculture",
            "agricultural",
            "crop",
            "livestock",
        ),
        (),
        (
            (
                "Net farm income and net cash income differ. Name the one you give, "
                "and say which years are forecasts."
            ),
            "These are dollars, not tons, acres or numbers of farms.",
        ),
        build=_farm,
    ),
    Topic(
        "Food insecurity and hunger",
        (
            "food insecurity",
            "food insecure",
            "food security",
            "hunger",
            "hungry",
            "not enough food",
        ),
        (),
        (
            (
                "USDA ended this report: 2024 is the last year. Do not present it as "
                "today's figure."
            ),
            "State figures average three years. The national figure is for one year.",
        ),
        build=_food_security,
    ),
    Topic(
        "Temperature and precipitation",
        (
            "temperature",
            "precipitation",
            "rain",
            "rainfall",
            "rainiest",
            "climate",
            "climate change",
            "weather",
            "warmest",
            "hottest",
            "coldest",
            "wettest",
            "driest",
            "heat wave",
            "global warming",
            "noaa",
        ),
        (),
        (
            (
                "NOAA's US figure covers the 48 contiguous states. Say so. Alaska and "
                "Hawaii have shorter records and other base years."
            ),
            (
                "A record holds for the years in years_ranked. Name the first one: 1895, "
                "but 1925 in Alaska and 1991 in Hawaii. If `tied` is true, say it ties."
            ),
            (
                "Figures are averages over a whole area. They are not for a city or a "
                "station, and they do not say what caused a change."
            ),
        ),
        _climate,
    ),
    Topic(
        "Revisions and past versions of a figure",
        (
            "revision",
            "revised",
            "vintage",
            "originally reported",
            "originally published",
            "first reported",
            "first published",
            "previously reported",
        ),
        (
            PlanStep(
                "us_list_archive",
                "The files kept with their past versions. Then call us_get_vintage",
                {},
            ),
        ),
        (
            (
                "The archive only goes back to its first copy. For an earlier date, "
                "say so instead of giving the current figure."
            ),
        ),
    ),
    Topic(
        "Dates of the next releases",
        (
            "when is the next",
            "when is the release",
            "when are the next",
            "when does the next",
            "when will the next",
            "when do the next",
            "next release",
            "next report",
            "next fed meeting",
            "next fomc meeting",
            "release date",
            "release calendar",
            "release schedule",
            "economic calendar",
            "upcoming release",
            "come out",
            "comes out",
        ),
        (),
        (
            (
                "Agencies can move a release. Give the date with its link, and never "
                "guess one that the calendar does not have."
            ),
        ),
        _calendar,
    ),
    Topic(
        "Definitions and methods",
        (
            "definition",
            "define",
            "defined",
            "mean by",
            "methodology",
            "methodologies",
            "count as",
            "counted as",
            "how is",
            "how are",
            "how does the",
            "calculated",
            "measured",
            "glossary",
            "handbook",
        ),
        (),
        (
            (
                "Quote or paraphrase only what the passage says, with its citation. Two "
                "agencies can define the same word differently: use the one that "
                "publishes the figure."
            ),
            (
                "BLS pages are links only. Give the link, and do not say what the page "
                "contains."
            ),
        ),
        _documentation,
    ),
)

NOT_COVERED = (
    Gap(
        "Weather forecasts, daily or city weather, and snowfall",
        ("forecast", "snow", "snowfall", "weather today"),
        "National Weather Service",
        "https://www.weather.gov/",
    ),
    Gap(
        "Drought levels",
        ("drought",),
        "U.S. Drought Monitor",
        "https://droughtmonitor.unl.edu/",
    ),
    Gap(
        "Home sales",
        ("home sale", "house sale", "homes sold", "houses sold"),
        "Census Bureau (new homes) and National Association of Realtors (existing)",
        "https://www.census.gov/construction/nrs/",
    ),
    Gap(
        "Life expectancy",
        ("life expectancy",),
        "National Center for Health Statistics (CDC)",
        "https://www.cdc.gov/nchs/",
    ),
    Gap(
        "Deportations, asylum, refugees and the unauthorized population",
        (
            "deportation",
            "deported",
            "deport",
            "asylum",
            "asylee",
            "refugee",
            "undocumented",
            "unauthorized immigrant",
        ),
        "Department of Homeland Security",
        "https://ohss.dhs.gov/topics/immigration",
    ),
    Gap(
        "Minimum wage (the wage series here are averages, not the legal minimum)",
        ("minimum wage",),
        "Department of Labor",
        "https://www.dol.gov/agencies/whd/minimum-wage",
    ),
    Gap(
        "GDP and national accounts",
        (
            "gdp",
            "gross domestic product",
            "economic growth",
            "pce",
            "consumer spending",
        ),
        "Bureau of Economic Analysis",
        "https://www.bea.gov/",
    ),
    Gap(
        "Personal income and price levels by state",
        ("personal income", "price level", "price parity", "price parities"),
        "Bureau of Economic Analysis",
        "https://www.bea.gov/",
    ),
    Gap(
        "Trade in services",
        ("trade in services", "services trade", "services export", "services import"),
        "Bureau of Economic Analysis",
        "https://www.bea.gov/",
    ),
    Gap(
        "People and spending in SNAP (food stamps)",
        ("snap", "food stamp"),
        "USDA Food and Nutrition Service",
        "https://www.fns.usda.gov/pd/supplemental-nutrition-assistance-program-snap",
    ),
    Gap(
        "Harvests, acres, yields, animals and numbers of farms",
        ("harvest", "acre", "acreage", "crop yield", "bushel", "number of farms"),
        "USDA National Agricultural Statistics Service",
        "https://www.nass.usda.gov/",
    ),
    Gap(
        "Tariff rates",
        ("tariff",),
        "U.S. International Trade Commission",
        "https://hts.usitc.gov/",
    ),
    Gap(
        "Corporate bond yields",
        ("corporate bond",),
        "Department of the Treasury",
        "https://home.treasury.gov/data/treasury-coupon-issues-and-corporate-bond-yield-curve/corporate-bond-yield-curve",
    ),
    Gap(
        "Mortgage rates",
        ("mortgage",),
        "Freddie Mac",
        "https://www.freddiemac.com/pmms",
    ),
    Gap(
        "Credit unions",
        ("credit union",),
        "National Credit Union Administration",
        "https://ncua.gov/analysis",
    ),
)
