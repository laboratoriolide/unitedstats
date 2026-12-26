"""Run check_answer against every agency but BLS, which live_check.py covers.

Figures read on the agencies' own pages must be confirmed, and usual mistakes must be
caught. Then the newest figure of one series of each kind is read, cited as it is and
cited 20 percent higher.
"""

import asyncio
import sys

from unitedstats.answer_check.periods import parts, period_end
from unitedstats.answer_check.schemas import CitedFigure, Wanted
from unitedstats.answer_check.tools import MAX_FIGURES, READERS, check_answer
from unitedstats.census import checks as census
from unitedstats.census import report

problems: list[str] = []

INCOME = "report/1/Median income/All households"
ECUADOR = {"source": "census", "series_id": "trade/balance/Ecuador", "period": "2025"}
POVERTY = {
    "source": "census",
    "series_id": "poverty/1/Below poverty | Percent/Total",
    "period": "2025",
}
ORIGIN = "acs1/B03001_021/United States"
# Figures and the check each should fail; None is a right figure.
KNOWN = [
    (ECUADOR | {"value": "-543.3", "unit": "million"}, None),
    (ECUADOR | {"value": "543.3", "unit": "million"}, "value"),
    (
        {
            "source": "census",
            "series_id": "acs1/B19013_001/United States",
            "value": "84,780",
            "margin_of_error": "215",
            "period": "2025",
        },
        None,
    ),
    (
        {
            "source": "census",
            "series_id": "acs1/B19013_001/United States",
            "value": "87,460",
            "period": "2025",
        },
        "value",
    ),
    (
        {"source": "census", "series_id": INCOME, "value": "87,460", "period": "2025"},
        None,
    ),
    (
        {
            "source": "census",
            "series_id": ORIGIN,
            "value": "24,896",
            "period": "2025",
            "measure": "change",
        },
        None,
    ),
    (
        {
            "source": "census",
            "series_id": "population/change/Texas",
            "value": "188,429",
            "period": "2026",
        },
        None,
    ),
    (
        {
            "source": "nyfed",
            "series_id": "SOFR",
            "value": "5.25",
            "period": "2019-09-17",
        },
        None,
    ),
    (
        {
            "source": "treasury",
            "series_id": "debt/total",
            "value": "40.17",
            "unit": "trillion dollars",
            "period": "FY2026",
        },
        None,
    ),
    (
        {
            "source": "treasury",
            "series_id": "debt/total",
            "value": "40.17",
            "unit": "billion dollars",
            "period": "FY2026",
        },
        "scale",
    ),
    # Printed by the agencies, and read on 2026-12-24: Deaths, Final Data for 2017;
    # CBP on encounters of Guatemalans; Quarterly Banking Profile, third quarter of
    # 2026; the IRS guide to its migration files.
    (
        {
            "source": "cdc",
            "series_id": "final-deaths/All causes/United States",
            "value": "2,813,503",
            "period": "2017",
        },
        None,
    ),
    (
        {
            "source": "dhs",
            "series_id": "encounters/all/Guatemala",
            "value": "206,971",
            "period": "FY2024",
        },
        None,
    ),
    (
        {
            "source": "fdic",
            "series_id": "industry/institutions/United States",
            "value": "4,205",
            "period": "2026-Q3",
        },
        None,
    ),
    (
        {
            "source": "fdic",
            "series_id": "industry/net_income/United States",
            "value": "84.8",
            "unit": "million dollars",
            "period": "2026-Q3",
        },
        "scale",
    ),
    (
        {
            "source": "irs",
            "series_id": "migration/left_people/Hawaii",
            "value": "55,721",
            "period": "2021-2022",
        },
        None,
    ),
    (
        {
            "source": "usaspending",
            "series_id": "total/all",
            "value": "5.3",
            "unit": "trillion dollars",
            "period": "FY2025",
        },
        None,
    ),
    # Reports P60-290 and P60-291, read on 2026-12-24.
    (POVERTY | {"value": "10.2", "unit": "percent"}, None),
    (POVERTY | {"value": "13.1", "unit": "percent"}, "value"),
    (
        POVERTY
        | {
            "series_id": "poverty/4/SPM | Percent/All people",
            "value": "13.1",
            "margin_of_error": "0.3",
        },
        None,
    ),
    (POVERTY | {"value": "-0.5", "measure": "change"}, None),
    (
        POVERTY
        | {
            "series_id": "poverty/1/Below poverty | Number/Total",
            "value": "34.5",
            "unit": "million people",
        },
        None,
    ),
    (
        POVERTY
        | {"series_id": "health-insurance/6/All persons/All Persons", "value": "7.9"},
        None,
    ),
]
NEWEST = [
    ("census", "acs5/B19013_001/Harris County, Texas"),
    ("census", "trade/exports/World"),
    ("census", "population/births/Harris County, Texas"),
    ("census", "saipe/poverty_rate/Harris County, Texas"),
    ("census", "indicator/MARTS/44X72/SM/US/SA"),
    ("census", "indicator/RESCONST/ASTARTS/TOTAL/US/SA"),
    ("census", "indicator/VIP/XXXX/T/US/NSA"),
    ("census", "indicator/HV/RATE/HOR/US/NSA"),
    ("nyfed", "EFFR"),
    ("nyfed", "EFFR/target_high"),
    ("nyfed", "SOFRINDEX"),
    ("treasury", "debt/total"),
    ("treasury", "debt/held_by_public"),
    ("treasury", "budget/receipts"),
    ("treasury", "breakdown/outlays/Net Interest"),
    ("treasury", "interest/total"),
    ("treasury", "rates/Treasury Bills"),
    ("fhfa", "purchase-only/USA"),
    ("fhfa", "purchase-only-nsa/TX"),
    ("fhfa", "all-transactions/CA"),
    ("frb", "IP.B50001.S"),
    ("frb", "IP.B50001.N"),
    ("frb", "DTCTL.M"),
    ("frb", "DTCTL_N.M"),
    ("frb", "RIFLGFCY10_N.B"),
    ("frb", "RIFSPBLP_N.D"),
    ("noaa", "average_temperature/month/US"),
    ("noaa", "precipitation/year/Texas"),
    ("noaa", "average_temperature/summer/Harris County, Texas"),
    ("usdm", "area_percent/D1/US"),
    ("usdm", "area_percent/D1-only/lower 48"),
    ("usdm", "people/D1/Harris County, Texas"),
    ("cdc", "deaths/New York"),
    ("cdc", "births/Texas"),
    ("cdc", "births-12-month/United States"),
    ("cdc", "birth-rate/General Fertility Rates"),
    ("cdc", "death-rate/Suicide/Hispanic"),
    ("cdc", "infant-mortality/Infant mortality"),
    ("cdc", "state-death-rate/Heart disease/Ohio"),
    ("cdc", "final-death-rate/Cancer/Texas"),
    ("cdc", "life-expectancy/United States/Female"),
    ("cdc", "life-expectancy/Texas"),
    ("cms", "medicare/beneficiaries/Texas"),
    ("cms", "medicare/medicare_advantage_percent/Harris County, Texas"),
    ("cms", "medicaid-updated/total/United States"),
    ("cms", "medicaid-preliminary/children/Ohio"),
    ("cdc", "health/obesity/Texas"),
    ("cdc", "health-age-adjusted/depression/Ohio"),
    ("cdc", "county-health/diabetes/Harris County, Texas"),
    ("cdc", "county-health-age-adjusted/obesity/United States"),
    ("dhs", "naturalizations/Ecuador"),
    ("dhs", "green-card-class/Diversity/Ecuador"),
    ("dhs", "encounters/southwest/Ecuador"),
    ("dhs", "refugee_arrivals/Syria"),
    ("dhs", "asylum_grants/Venezuela"),
    ("dhs", "removals/Mexico"),
    ("fema", "total_assistance/Texas"),
    ("fema", "declarations/United States"),
    ("fdic", "industry/net_income/United States"),
    ("fdic", "bank/628/assets"),
    ("fdic", "commercial/branches/Texas"),
    ("fdic", "failures/count/United States"),
    ("fdic", "deposits/Miami-Dade, Florida"),
    ("ncua", "credit_unions/United States"),
    ("ncua", "net_income_annual_rate/United States"),
    ("ncua", "assets/5536"),
    ("irs", "income/wages/amount/Texas"),
    ("irs", "income/income_tax/percent_of_agi/US"),
    ("irs", "migration/net_people/Texas"),
    ("irs", "migration/arrived_agi/Texas/California"),
    ("usaspending", "contracts/agency/NASA"),
    ("usaspending", "total/country/Ecuador"),
    ("epa", "aqi/days_over_100/Houston, TX"),
    ("epa", "aqi/median_aqi/Harris County, Texas"),
    ("epa", "aqi/percent_good/Los Angeles, CA"),
    ("fna", "snap/persons/Texas"),
    ("fna", "snap/benefits/United States"),
    ("fna", "snap/benefit_per_person/Guam"),
    ("fna", "snap-costs/total_costs"),
    ("bts", "traffic_deaths"),
    ("bts", "air_passengers-adjusted"),
    ("bts", "gasoline_price"),
    ("hmda", "originated/Texas"),
    ("hmda", "denial_rate/race/Asian/United States"),
    ("nces", "scores/reading/4/average_score/Texas"),
    ("nces", "scores/mathematics/8/at_or_above_proficient/United States"),
    ("nces", "change/reading/4/average_score/2019/Texas"),
    ("bjs", "redesigned/rate/Robbery"),
    ("bjs", "victimization/number/Total property crime"),
    ("bjs", "victimization/percent_reported/Burglary/trespassing"),
    ("bjs", "violent-crime/reported"),
    ("bjs", "victimization-by/age/Total violent crime/18-24"),
]


async def known() -> None:
    notes = []
    for start in range(0, len(KNOWN), MAX_FIGURES):
        group = KNOWN[start : start + MAX_FIGURES]
        result = await check_answer(
            "In 2017, 2019, 2021-2022, 2024, 2025 and 2026?",
            [CitedFigure(**figure) for figure, _ in group],
        )
        print(result.model_dump_json(indent=2, exclude={"provenance"}))
        notes += result.notes
        wrong = {p.figure: p.check for p in result.problems}
        for index, (figure, expected) in enumerate(group):
            confirmed = index in result.confirmed
            if wrong.get(index) != expected or confirmed != (expected is None):
                problems.append(f"{figure} gave {wrong.get(index, 'no verdict')}")
    if not any("not statistically significant" in n.note for n in notes):
        problems.append("the change in Ecuadorian origin was not flagged")


async def newest() -> None:
    for source, series_id in NEWEST:
        reading = await READERS[source]({series_id: Wanted(set(), False)})
        if series_id not in reading.series:
            problems.append(f"{series_id}: {reading.errors or reading.unavailable}")
            continue
        series = reading.series[series_id]
        for kind in sorted({parts(p).kind for p in series.observations}):
            period = max(
                (
                    p
                    for p, o in series.observations.items()
                    if parts(p).kind == kind and o.value is not None and not o.partial
                ),
                key=period_end,
                default=None,
            )
            if period is None:
                print(f"{series_id} {kind}: no full period")
                continue
            value = series.observations[period].value
            print(f"{series_id} {period}: {value} {series.units}, {series.place}")
            unit = (series.units or "").split(" ")[0]
            cited = [
                CitedFigure(
                    source=source,
                    series_id=series_id,
                    period=period,
                    value=f"{number:.6f}",
                    unit=unit if unit.endswith(("ions", "ands")) else None,
                    measure="level",
                )
                for number in (value, value * 1.2 or 1)
            ]
            result = await check_answer("What is it now?", cited)
            if result.confirmed != [0] or [p.check for p in result.problems] != [
                "value"
            ]:
                problems.append(f"{series_id} {period}: {result.model_dump()}")


async def report_tables() -> None:
    """Every table of the three reports must be readable by row and column."""
    kinds = {"income": "report", "poverty": "poverty"}
    kinds["health_insurance"] = "health-insurance"
    for kind, prefix in kinds.items():
        for number in range(1, len(report.published(kind).files) + 1):
            table = (await report.read_table(kind, number)).value
            row = table.rows[0]
            by_year = census._year_in(row.label) is not None
            name = (row.section or table.title) if by_year else census._label(row)
            columns = census._columns(table.columns)
            column = next(name for _, name, margin in columns if not margin)
            series_id = f"{prefix}/{number}/{column}/{name}"
            reading = await READERS["census"]({series_id: Wanted(set(), False)})
            found = reading.series.get(series_id)
            print(series_id, found and dict(list(found.observations.items())[:3]))
            print("    ", found and (found.units, found.note))
            if found is None:
                problems.append(f"{series_id}: {reading.errors or reading.unavailable}")


async def main() -> None:
    await known()
    await newest()
    await report_tables()
    if problems:
        sys.exit("FAILED:\n" + "\n".join(problems))
    print("OK")


asyncio.run(main())
