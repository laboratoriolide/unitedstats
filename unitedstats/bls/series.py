"""Curated headline series.

Titles and adjustment were checked on data.bls.gov (CES0500000003 on FRED) on
2026-12-21 and 22, and the units of the PRS series on FRED on 2026-12-25. Not checked
there: the two rent indexes, and CUUR0000SA0L1E, WPUFD4 and CIU1010000000000I, the
unadjusted twins of series that were. The archive keeps dated copies of these series. `catalogue.py` describes many
more, whose IDs are built from codes.
"""

from typing import NamedTuple


class Series(NamedTuple):
    series_id: str
    title: str
    units: str
    frequency: str
    # None for yearly estimates, where it does not apply.
    seasonally_adjusted: bool | None
    keywords: str


SERIES = [
    Series(
        "CUSR0000SA0",
        "CPI-U, all items, U.S. city average",
        "Index 1982-84=100",
        "monthly",
        True,
        "cpi inflation consumer prices cost of living",
    ),
    Series(
        "CUUR0000SA0",
        "CPI-U, all items, U.S. city average",
        "Index 1982-84=100",
        "monthly",
        False,
        "cpi inflation consumer prices cost of living 12-month",
    ),
    Series(
        "CUSR0000SA0L1E",
        "CPI-U, all items less food and energy",
        "Index 1982-84=100",
        "monthly",
        True,
        "core cpi inflation consumer prices",
    ),
    Series(
        "CUUR0000SA0L1E",
        "CPI-U, all items less food and energy",
        "Index 1982-84=100",
        "monthly",
        False,
        "core cpi inflation consumer prices 12-month",
    ),
    Series(
        "CUSR0000SEHA",
        "CPI-U, rent of primary residence, U.S. city average",
        "Index 1982-84=100",
        "monthly",
        True,
        "rent rents housing shelter cpi inflation",
    ),
    Series(
        "CUUR0000SEHA",
        "CPI-U, rent of primary residence, U.S. city average",
        "Index 1982-84=100",
        "monthly",
        False,
        "rent rents housing shelter cpi inflation 12-month",
    ),
    Series(
        "LNS14000000",
        "Unemployment rate, 16 years and over",
        "Percent",
        "monthly",
        True,
        "unemployment jobless rate household survey",
    ),
    Series(
        "LNU04000000",
        "Unemployment rate, 16 years and over",
        "Percent",
        "monthly",
        False,
        "unemployment jobless rate household survey",
    ),
    Series(
        "LNS11300000",
        "Labor force participation rate, 16 years and over",
        "Percent",
        "monthly",
        True,
        "labour participation household survey",
    ),
    Series(
        "LNS12300000",
        "Employment-population ratio, 16 years and over",
        "Percent",
        "monthly",
        True,
        "employment rate household survey",
    ),
    Series(
        "CES0000000001",
        "All employees, total nonfarm",
        "Thousands of persons",
        "monthly",
        True,
        "payrolls jobs employment establishment survey nonfarm",
    ),
    Series(
        "CES0500000003",
        "Average hourly earnings, total private",
        "Dollars per hour",
        "monthly",
        True,
        "wages pay earnings salary",
    ),
    Series(
        "CES0500000002",
        "Average weekly hours, total private",
        "Hours",
        "monthly",
        True,
        "hours worked workweek",
    ),
    Series(
        "JTS000000000000000JOL",
        "Job openings, total nonfarm",
        "Thousands",
        "monthly",
        True,
        "jolts vacancies openings",
    ),
    Series(
        "JTS000000000000000QUL",
        "Quits, total nonfarm",
        "Thousands",
        "monthly",
        True,
        "jolts quits resignations turnover",
    ),
    Series(
        "JTS000000000000000HIL",
        "Hires, total nonfarm",
        "Thousands",
        "monthly",
        True,
        "jolts hires hiring turnover",
    ),
    Series(
        "JTS000000000000000LDL",
        "Layoffs and discharges, total nonfarm",
        "Thousands",
        "monthly",
        True,
        "jolts layoffs fired separations turnover",
    ),
    Series(
        "WPSFD4",
        "PPI, final demand",
        "Index Nov. 2009=100",
        "monthly",
        True,
        "ppi producer prices wholesale inflation",
    ),
    Series(
        "WPUFD4",
        "PPI, final demand",
        "Index Nov. 2009=100",
        "monthly",
        False,
        "ppi producer prices wholesale inflation 12-month",
    ),
    Series(
        "CIS1010000000000I",
        "Employment Cost Index, total compensation, civilian workers",
        "Index Dec. 2005=100",
        "quarterly",
        True,
        "eci labour costs compensation wages",
    ),
    Series(
        "CIU1010000000000I",
        "Employment Cost Index, total compensation, civilian workers",
        "Index Dec. 2005=100",
        "quarterly",
        False,
        "eci labour costs compensation wages 12-month",
    ),
    Series(
        "PRS85006092",
        "Labor productivity, nonfarm business",
        "Percent change from previous quarter at annual rate",
        "quarterly",
        True,
        "productivity output per hour",
    ),
    Series(
        "PRS85006091",
        "Labor productivity, nonfarm business",
        "Percent change from same quarter a year earlier",
        "quarterly",
        True,
        "productivity output per hour",
    ),
]

BY_ID = {s.series_id: s for s in SERIES}
