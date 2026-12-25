"""A small stand-in for data.cdc.gov, with rows shaped like the real ones.

It applies the columns and filters of a request, because the tools and the scripts
rely on CDC doing so.
"""

import re

from unitedstats.cdc import constants

ALL = "All races and origins"
STATE_COLUMNS = ("rate_overall", "rate_alaska", "rate_district_of_columbia")


def _rows(fields, text):
    """One row per line. '-' is a missing value, which CDC leaves out."""
    lines = [line.split("|") for line in text.strip().splitlines()]
    return [
        {k: v for k, v in zip(fields, line, strict=True) if v != "-"} for line in lines
    ]


_EARLY = [
    "group",
    "year_and_month",
    "natality_topic",
    "indicator",
    "race_and_hispanic_origin",
    "time_period",
    "rate",
    "unit",
    "flag",
]
LATE = "Reliable estimate could not be computed based on available data."
FERTILITY = "General Fertility Rates"
DATA = {
    constants.EARLY.code: _rows(
        _EARLY,
        f"""
Natality|2025-12-01T00:00:00.000|{FERTILITY}|15-44 years|{ALL}|12-month period|53.2|per 1,000 females|-
Natality|2025-12-01T00:00:00.000|Teen Birth Rates|15-19 years|{ALL}|12-month period|11.7|per 1,000 females|-
Natality|2025-12-01T00:00:00.000|Teen Birth Rates|18-19 years|{ALL}|12-month period|21.9|per 1,000 females|-
Mortality|2025-12-01T00:00:00.000|Overall|All causes|{ALL}|12-month period|689.7|Deaths per 100,000|-
Mortality|2025-12-01T00:00:00.000|Overall|All causes|{ALL}|1-month period|724.3|Deaths per 100,000|-
Mortality|2026-08-01T00:00:00.000|Overall|All causes|{ALL}|1-month period|646.4|Deaths per 100,000|-
Mortality|2025-12-01T00:00:00.000|Overall|Drug overdose|{ALL}|12-month period|20.1|Deaths per 100,000|-
Mortality|2026-05-01T00:00:00.000|Overall|Drug overdose|{ALL}|12-month period|18.7|Deaths per 100,000|-
Mortality|2026-08-01T00:00:00.000|Overall|Drug overdose|{ALL}|12-month period|-|Deaths per 100,000|{LATE}
Infant Mortality|2025-12-01T00:00:00.000|Overall|Infant mortality|{ALL}|12-month period|5.38|per 1,000 live births|-
Infant Mortality|2025-12-01T00:00:00.000|Overall|Congenital malformations|{ALL}|12-month period|108.2|per 100,000 live births|-
Maternal Mortality|2026-08-01T00:00:00.000|Overall|All ages|{ALL}|12-month period|16.4|per 100,000 live births|-
""",
    ),
    constants.COUNTS.code: _rows(
        ("state", "year", "month", "period", "indicator", "data_value"),
        """
TEXAS|2023|August|Monthly|Number of Live Births|35428
TEXAS|2024|May|Monthly|Number of Live Births|31507
TEXAS|2024|June|Monthly|Number of Live Births|30467
NEW YORK|2024|June|Monthly|Number of Live Births|9197
NEW YORK|2024|June|Monthly|Number of Deaths|12000
UNITED STATES|2024|June|Monthly|Number of Live Births|291000
UNITED STATES|2024|June|12 Month-ending|Number of Live Births|3603000
UNITED STATES|2023|December|12 Month-ending|Number of Live Births|3594000
UNITED STATES|2024|June|Monthly|Number of Infant Deaths|1600
""",
    ),
    # Some counts are made up. Alaska's row lacks one, as where CDC holds it back.
    constants.DEATHS.code: _rows(
        (
            "group",
            "year",
            "month",
            "state",
            "end_date",
            "data_as_of",
            "total_deaths",
            "covid_19_deaths",
            "pneumonia_deaths",
            "influenza_deaths",
        ),
        """
By Month|2026|9|United States|2026-09-30T00:00:00.000|2026-12-17T00:00:00.000|242785|1200|13000|150
By Month|2026|11|United States|2026-11-30T00:00:00.000|2026-12-17T00:00:00.000|238863|1039|12983|1586
By Month|2026|12|United States|2026-12-12T00:00:00.000|2026-12-17T00:00:00.000|62000|437|3591|733
By Year|2025|-|United States|2025-12-31T00:00:00.000|2026-12-17T00:00:00.000|3105433|20686|170000|19393
By Year|2025|-|New York|2025-12-31T00:00:00.000|2026-12-17T00:00:00.000|104028|912|7000|798
By Year|2025|-|New York City|2025-12-31T00:00:00.000|2026-12-17T00:00:00.000|55360|489|5000|412
By Year|2021|-|Alaska|2021-12-31T00:00:00.000|2026-12-17T00:00:00.000|6200|1000|500|-
""",
    ),
    constants.STATE_RATES.code: _rows(
        ("year_and_quarter", "time_period", "cause_of_death", "rate_type")
        + STATE_COLUMNS,
        """
2025 Q3|12 months ending with quarter|Heart disease|Age-adjusted|157|123.8|161.5
2025 Q2|12 months ending with quarter|Heart disease|Age-adjusted|158|124|162
2025 Q3|12 months ending with quarter|Suicide|Age-adjusted|-|-|-
2025 Q2|12 months ending with quarter|Suicide|Age-adjusted|13.7|30.6|-
""",
    ),
    constants.LIFE_NATION.code: _rows(
        ("year", "race", "sex", "average_life_expectancy"),
        """
1900|All Races|Both Sexes|47.3
1900|All Races|Male|46.3
1900|All Races|Female|48.3
1900|White|Male|46.6
2017|All Races|Both Sexes|78.6
2017|All Races|Male|76.1
2017|All Races|Female|81.1
2018|All Races|Both Sexes|78.7
""",
    ),
    # The figures of 2018 for Texas are made up.
    constants.LIFE_STATES[2018].code: _rows(
        ("state", "sex", "leb", "se"),
        """
United States|Total|78.7|-
Texas|Total|78.5|0.026
Texas|Male|76.0|0.038
Texas|Female|81.0|0.035
""",
    ),
    constants.LIFE_STATES[2019].code: _rows(
        ("state", "sex", "leb", "se"),
        """
Texas|Total|78.6|0.026
Texas|Male|76.1|0.038
Texas|Female|81|0.035
""",
    ),
    constants.LIFE_STATES[2020].code: _rows(
        ("state", "sex", "le", "se"),
        """
Texas|Total|76.5|0.026
Texas|Male|73.7|0.038
Texas|Female|79.3|0.035
""",
    ),
    constants.LIFE_STATES[2021].code: _rows(
        ("area", "sex", "leb", "se"),
        """
Texas|Total|75.4|0.027
Texas|Male|72.7|0.038
Texas|Female|78.3|0.036
""",
    ),
    constants.LEADING.code: _rows(
        ("year", "state", "cause_name", "deaths", "aadr"),
        """
2016|United States|Cancer|598038|155.8
2017|United States|Alzheimer's disease|121404|31.0
2017|United States|Cancer|599108|152.5
2017|United States|All causes|2813503|731.9
2017|Texas|Alzheimer's disease|9545|38.5
""",
    ),
}


def answer(code, params):
    rows = DATA[code]
    for condition in params["$where"].split(" AND "):
        if listed := re.fullmatch(r"`(\w+)` in\((.*)\)", condition):
            field = listed[1]
            values = [
                v.replace("''", "'") for v in re.findall(r"'((?:[^']|'')*)'", listed[2])
            ]
            rows = [r for r in rows if r.get(field) in values]
        else:
            field = condition.removesuffix(" IS NOT NULL")
            rows = [r for r in rows if field in r]
    columns = params["$select"].replace("`", "").split(",")
    return [{c: r[c] for c in columns if c in r} for r in rows]
