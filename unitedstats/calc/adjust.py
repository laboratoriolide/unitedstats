"""Figures of any agency in constant dollars, or per person.

The inputs are read with the readers of check_answer, so the numbers never pass
through the caller, and every one comes with its source.
"""

import re
from typing import Literal, NamedTuple

from fastmcp.tools import tool

from unitedstats.answer_check.compare import value_at
from unitedstats.answer_check.periods import is_real, parts, period_end
from unitedstats.answer_check.schemas import (
    Reading,
    ReadObservation,
    ReadSeries,
    Wanted,
)
from unitedstats.answer_check.tools import READERS
from unitedstats.answer_check.units import SCALES
from unitedstats.bls.catalogue import describe
from unitedstats.bls.constants import SERIES_PAGE
from unitedstats.calc import prices
from unitedstats.calc.schemas import (
    AdjustedFigure,
    AdjustedResult,
    Change,
    PriceIndex,
)
from unitedstats.census import acs
from unitedstats.census.population import FIRST_YEAR
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamUnavailable
from unitedstats.core.models import Provenance

AGENCIES = {
    "bls": "U.S. Bureau of Labor Statistics",
    "census": "U.S. Census Bureau",
    "nyfed": "Federal Reserve Bank of New York",
    "treasury": "U.S. Department of the Treasury",
    "fhfa": "Federal Housing Finance Agency",
    "frb": "Board of Governors of the Federal Reserve System",
    "noaa": "National Oceanic and Atmospheric Administration",
    "usdm": "U.S. Drought Monitor",
    "epa": "U.S. Environmental Protection Agency",
    "cdc": "Centers for Disease Control and Prevention",
    "cms": "Centers for Medicare & Medicaid Services",
    "dhs": "U.S. Department of Homeland Security",
    "fema": "Federal Emergency Management Agency",
    "fdic": "Federal Deposit Insurance Corporation",
    "ncua": "National Credit Union Administration",
    "irs": "Internal Revenue Service",
    "usaspending": "USAspending.gov",
    "ers": "USDA Economic Research Service",
    "fna": "USDA Food and Nutrition Administration",
    "bts": "Bureau of Transportation Statistics",
    "hmda": "FFIEC and Consumer Financial Protection Bureau",
    "nces": "National Center for Education Statistics",
    "bjs": "Bureau of Justice Statistics",
    "phillyfed": "Federal Reserve Bank of Philadelphia",
}
LATEST = "latest"
MAX_PERIODS = 8
# Periods tried for "latest", since the price index can come out after the figure.
CANDIDATES = 3
NATION = "United States"
SURVEY = re.compile(r"acs[15]/", re.IGNORECASE)
# ACS tables whose dollars are amounts, not brackets to count households in.
AMOUNTS = re.compile(r"\b(median|mean|average|aggregate|per capita)\b", re.IGNORECASE)
# Units that already are an average, a share or an index.
NOT_A_TOTAL = re.compile(
    r"percent|\bindex|\bper\b|\brate\b|ratio|hours|degrees|inches|average",
    re.IGNORECASE,
)


class Input(NamedTuple):
    source: str
    series_id: str
    title: str | None
    series: ReadSeries
    provenance: list[Provenance]
    cpi: ReadSeries | None  # the price index, if one is needed
    index_id: str
    citations: list[str]


def _cite(source: str, series_id: str, provenance: list[Provenance]) -> str:
    agency = AGENCIES.get(source, source.upper())
    if source == "bls":
        known = describe(series_id)
        title = f"{known.title}, " if known else ""
        if series_id == prices.CHAINED:
            title = f"{prices.NAMES['C-CPI-U']}, "
        what, urls = f"{title}series {series_id}", f"{SERIES_PAGE}{series_id}"
    else:
        what = series_id
        urls = ", ".join(dict.fromkeys(p.url for p in provenance))
    read = max((p.queried_at for p in provenance), default=None)
    retrieved = f", retrieved {read:%Y-%m-%d}" if read else ""
    return f"{agency}, {what}, {urls}{retrieved}."


def _series(reading: Reading, series_id: str) -> ReadSeries:
    if series_id in reading.unavailable:
        raise UpstreamUnavailable(reading.unavailable[series_id])
    if series_id in reading.errors:
        raise InvalidInput(reading.errors[series_id])
    return reading.series[series_id]


def _is_stock(source: str, series_id: str) -> bool:
    """Whether the series is an amount on the last day of its period."""
    if source == "treasury":
        return series_id.lower().startswith("debt/")
    return source in ("fdic", "ncua") and not re.search(
        r"net_income|failures", series_id, re.IGNORECASE
    )


def price_months(source: str, series_id: str, period: str) -> list[str]:
    year, kind, _ = parts(period)
    if kind == "A":
        if source == "bls" and series_id.startswith("OE"):
            return [f"{year}-05"]  # wages by occupation are for May
        if source == "fdic" and series_id.lower().startswith("deposits/"):
            return [f"{year}-06"]  # branch deposits are those of June 30
    return prices.months_of(period, _is_stock(source, series_id))


def _check_periods(periods: list[str]) -> list[str]:
    found = list(dict.fromkeys(p.strip() for p in periods))
    if not 1 <= len(found) <= MAX_PERIODS:
        raise InvalidInput(f"Give 1 to {MAX_PERIODS} periods.")
    for period in found:
        if period.lower() != LATEST and not is_real(period):
            raise InvalidInput(
                f"{period!r} is not a period. Write '2026-11', '2026-Q3', '2026', "
                "'FY2026', a day such as '2026-11-30', or 'latest'."
            )
    return [LATEST if p.lower() == LATEST else p for p in found]


def _check_base(dollars_of: str | None) -> str | None:
    """The period whose prices to use. None is the last period of the figures."""
    if dollars_of is None:
        return None
    base = _check_periods([dollars_of])[0]
    return None if base == LATEST else base


async def _read(
    source: str,
    series_id: str,
    periods: list[str],
    index: prices.Index | None,
    dollars_of: str | None,
) -> Input:
    source, series_id = source.strip().lower(), series_id.strip()
    if source not in READERS:
        raise InvalidInput(f"No source {source!r}. Use one of: {', '.join(READERS)}.")
    if source == "bls":
        series_id = series_id.upper()
    named = {p for p in periods if p != LATEST}
    wanted = {series_id: Wanted(named, False)}
    index_wanted: dict[str, Wanted] = {}
    if index:
        months = {m for p in named for m in price_months(source, series_id, p)}
        months |= set(prices.months_of(dollars_of)) if dollars_of else set()
        index_wanted = {s: Wanted(months, False) for s in prices.SERIES[index]}
        if series_id in index_wanted:
            raise InvalidInput(f"{series_id} is itself a price index.")
    # One call for both spares the daily allowance of BLS.
    reading = await READERS[source](
        wanted | index_wanted if source == "bls" else wanted
    )
    series = _series(reading, series_id)
    known = describe(series_id) if source == "bls" else None
    result = Input(
        source=source,
        series_id=series_id,
        title=known.title if known else None,
        series=series,
        provenance=reading.provenance,
        cpi=None,
        index_id="",
        citations=[_cite(source, series_id, reading.provenance)],
    )
    if not index:
        return result
    if source == "bls":
        index_reading = reading
    else:
        if LATEST in periods:
            # Some agencies are years behind the price index.
            for period in _whole_periods(series)[:CANDIDATES]:
                months |= set(price_months(source, series_id, period))
        index_reading = await READERS["bls"](index_wanted)
    # An adjusted figure of a month needs adjusted prices, as in BLS's Real Earnings.
    adjusted = series.seasonally_adjusted is True and any(
        p == LATEST or parts(p).kind in "DMQH" for p in periods
    )
    index_id = prices.SERIES[index][-1 if adjusted else 0]
    return result._replace(
        cpi=_series(index_reading, index_id),
        index_id=index_id,
        provenance=result.provenance
        + [p for p in index_reading.provenance if p not in result.provenance],
        citations=[
            *result.citations,
            _cite("bls", index_id, index_reading.provenance),
        ],
    )


def _whole_periods(series: ReadSeries) -> list[str]:
    """The periods that are over and have a figure, newest first."""
    whole = [
        period
        for period, seen in series.observations.items()
        if seen.value is not None and not seen.partial
    ]
    return sorted(whole, key=lambda p: (period_end(p), -len(p)), reverse=True)


def _newest(found: Input) -> str:
    """The newest full period, with prices for it if they are needed."""
    for period in _whole_periods(found.series):
        if found.cpi:
            try:
                _price(found, period)
            except NotFound:
                continue
        return period
    raise NotFound(f"{found.series_id} has no figure that can be used.")


def _price(found: Input, period: str) -> prices.Price:
    assert found.cpi is not None
    months = price_months(found.source, found.series_id, period)
    return prices.average(found.cpi, months)


def _resolve(found: Input, periods: list[str]) -> list[str]:
    named = [_newest(found) if p == LATEST else p for p in periods]
    return sorted(dict.fromkeys(named), key=period_end)


def _figure(found: Input, period: str, warnings: list[str]) -> AdjustedFigure:
    value, averaged = value_at(found.series, period)
    seen = found.series.observations.get(period, ReadObservation(None))
    if value is None:
        kept = [p for p, o in found.series.observations.items() if o.value is not None]
        near = ", ".join(sorted(kept, key=period_end, reverse=True)[:4]) or "none"
        why = f" {' '.join(seen.footnotes)}" if seen.footnotes else ""
        raise NotFound(
            f"{found.series_id} has no figure for {period}.{why} Newest: {near}."
        )
    if averaged:
        warnings.append(f"{period} is the average of its months, computed here.")
    if seen.partial:
        warnings.append(f"{period} is not complete: it covers {seen.partial}.")
    if seen.preliminary:
        warnings.append(f"{period} is preliminary and may be revised.")
    return AdjustedFigure(
        period=period,
        published=value,
        margin_of_error=seen.margin_of_error,
        preliminary=seen.preliminary,
    )


def _percent(first: float | None, last: float | None) -> float | None:
    # A percent change from or to a deficit has no meaning.
    if first is None or last is None or first <= 0 or last < 0:
        return None
    return 100 * (last / first - 1)


def _change(figures: list[AdjustedFigure]) -> Change | None:
    first, last = figures[0], figures[-1]
    if len(figures) < 2:
        return None
    return Change(
        first=first.period,
        last=last.period,
        published_percent=_percent(first.published, last.published),
        real_percent=_percent(first.real, last.real),
        prices_percent=_percent(first.price_index, last.price_index),
        per_person_percent=_percent(first.per_person, last.per_person),
    )


def _add_real(
    found: Input,
    figures: list[AdjustedFigure],
    index: prices.Index,
    dollars_of: str | None,
    warnings: list[str],
) -> PriceIndex:
    assert found.cpi is not None
    if dollars_of is None:
        base = _price(found, figures[-1].period)
        base_period = figures[-1].period
    else:
        base = prices.average(found.cpi, prices.months_of(dollars_of))
        base_period = dollars_of
    missing = set(base.missing)
    for figure in figures:
        price = _price(found, figure.period)
        missing |= set(price.missing)
        factor = base.value / price.value
        figure.price_index, figure.price_months = price.value, price.months
        figure.real = figure.published * factor
        if figure.margin_of_error is not None:
            figure.real_margin_of_error = figure.margin_of_error * factor
    if missing:
        warnings.append(
            f"BLS published no price index for {', '.join(sorted(missing))}. The "
            "average leaves it out, as BLS's own does for 2025."
        )
    if index == "C-CPI-U":
        warnings.append(
            "BLS revises the chained index for about a year after it first comes out."
        )
    return PriceIndex(
        name=prices.NAMES[index],
        series_id=found.index_id,
        seasonally_adjusted=found.index_id == prices.ADJUSTED,
        dollars_of=base_period,
        value=base.value,
    )


async def _survey_title(series_id: str) -> str:
    n, variable, place = series_id.split("/", 2)
    dataset: Literal["1-year", "5-year"] = "1-year" if n[-1] == "1" else "5-year"
    return (await acs.get_acs([variable], [place], None, dataset)).variables[0].title


async def _check_dollars(found: Input, warnings: list[str]) -> None:
    source, series_id, units = found.source, found.series_id, found.series.units
    if source == "census" and series_id.lower().startswith("report/"):
        raise InvalidInput(
            "The income report already gives every year in dollars of one year. Its "
            "figures need no adjustment."
        )
    if SURVEY.match(series_id):
        title = await _survey_title(series_id)
        if units is None or not AMOUNTS.search(title):
            raise InvalidInput(f"{series_id} counts people or homes, not dollars.")
    elif units is None:
        warnings.append(
            "This server does not know the units of the series. The result only makes "
            "sense if it is in dollars."
        )
    # House prices and employment costs are indexes of dollar amounts.
    elif not (
        re.search("dollar", units, re.IGNORECASE)
        or source == "fhfa"
        or (source == "bls" and series_id.startswith("CI"))
    ):
        raise InvalidInput(
            f"{series_id} is in {units.lower()}, not dollars, so inflation does not "
            "apply to it."
        )


def _comparison_warnings(
    found: Input, figures: list[AdjustedFigure], warnings: list[str]
) -> None:
    kinds = {parts(f.period)[1:] for f in figures if parts(f.period).kind in "MQH"}
    if found.series.seasonally_adjusted is False and len(kinds) > 1:
        warnings.append(
            "The series is not seasonally adjusted and the periods are different times "
            "of the year. Compare the same month or quarter."
        )
    is_total = not (
        _is_stock(found.source, found.series_id)
        or NOT_A_TOTAL.search(found.series.units or "")
    )
    if is_total and len({parts(f.period).kind for f in figures}) > 1:
        warnings.append(
            "The periods have different lengths. Do not compare a month's total with a "
            "year's."
        )
    if len(figures) > 1 and any(f.margin_of_error for f in figures):
        warnings.append(
            "These are survey estimates. Run calc_difference_test on the real values "
            "and their margins before saying one is higher."
        )


NOTES = [
    "This calculation is UnitedStats' own, not the agency's.",
    (
        "check_answer can confirm the published figures, with this source and "
        "series_id, and the calculated ones, with `calculation`."
    ),
]


@tool(annotations={"readOnlyHint": True})
async def calc_real_values(
    source: str,
    series_id: str,
    periods: list[str],
    dollars_of: str | None = None,
    price_index: prices.Index = "CPI-U",
) -> AdjustedResult:
    """Adjust dollar figures for inflation, to compare them across time in real terms.

    It reads the series and the price index from their agencies, puts every period in
    the prices of `dollars_of` (the last period if not given), and gives the change
    before and after inflation. `source` and `series_id` are written as in
    check_answer: 'bls' and 'CES0500000003' for average hourly earnings, 'treasury' and
    'debt/total', 'census' and 'acs1/B19013_001/Texas' for median income. Periods are
    like '2019-11', '2026-Q3', '2026', 'FY2026' or 'latest'. `price_index` is the
    'CPI-U' or the chained 'C-CPI-U'.
    Keywords: real wages, constant dollars, inflation-adjusted, purchasing power, keep
    up with inflation, beat inflation, deflate, in today's dollars.
    """
    asked = _check_periods(periods)
    dollars_of = _check_base(dollars_of)
    warnings: list[str] = []
    found = await _read(source, series_id, asked, price_index, dollars_of)
    await _check_dollars(found, warnings)
    figures = [_figure(found, p, warnings) for p in _resolve(found, asked)]
    used = _add_real(found, figures, price_index, dollars_of, warnings)
    _comparison_warnings(found, figures, warnings)
    return AdjustedResult(
        source=found.source,
        series_id=found.series_id,
        title=found.title,
        place=found.series.place,
        units=found.series.units,
        price_index=used,
        figures=figures,
        change=_change(figures),
        formula=(
            f"real = published × index of {used.dollars_of} ({used.value:,.6g}) / index "
            "of the figure's own period"
        ),
        notes=[
            *NOTES,
            (
                f"Say that the result is in {used.dollars_of} dollars, adjusted with the "
                f"{price_index}. Another index gives a somewhat different result."
            ),
        ],
        warnings=warnings,
        citations=found.citations,
        provenance=found.provenance,
    )


def _check_total(found: Input) -> None:
    """Refuse what is not a total: averages, shares and indexes have no per person."""
    source, series_id, units = found.source, found.series_id, found.series.units
    if SURVEY.match(series_id):
        raise InvalidInput(
            "For the ACS use calc_acs_total, with B01003_001 (total population) in "
            "of_variables. It divides by the same survey and keeps the margin of error."
        )
    if series_id.lower().startswith("saipe/"):
        raise InvalidInput(
            "SAIPE publishes the poverty rate itself, over the people whose poverty "
            "status is known. Take it from census_get_small_areas."
        )
    if (
        (units and NOT_A_TOTAL.search(units))
        or "/average/" in series_id.lower()
        or series_id.lower().startswith("report/")
    ):
        raise InvalidInput(
            f"{series_id} ({units or 'units not known'}) is not a total, so dividing it "
            "by the population has no meaning."
        )
    if units is None and source == "bls":
        raise InvalidInput(
            f"This server does not know the units of {series_id}, so it cannot tell "
            "whether it is a total."
        )


def _place(found: Input, geography: str | None) -> str:
    known = found.series.place
    if known is None and found.source == "treasury":
        known = NATION
    if found.source == "fdic" and known and "," in known:
        # FDIC writes "Miami-Dade, Florida", and Census "Miami-Dade County, Florida".
        county, state = (part.strip() for part in known.split(",", 1))
        if not re.search(r" (county|parish|city)$", county, re.IGNORECASE):
            county += " Parish" if state == "Louisiana" else " County"
        known = f"{county}, {state}"
    if geography is None:
        if known is None:
            raise InvalidInput(
                f"{found.series_id} names no U.S. place. Give the one whose population "
                "to use in `geography`, such as 'United States'."
            )
        return known
    given = " ".join(geography.split())
    if given.lower() in {"us", "usa", "nation"}:
        given = NATION
    if known and given.lower() != known.lower():
        raise InvalidInput(
            f"{found.series_id} is for {known}, so it cannot be divided by the "
            f"population of {given}."
        )
    return given


def _vintage(provenance: list[Provenance]) -> int | None:
    """The year of the Census estimates, from the name of their file's folder."""
    found = [re.search(r"/2020-(\d{4})/", p.url) for p in provenance]
    return max((int(match[1]) for match in found if match), default=None)


def scale(units: str | None) -> tuple[float, str]:
    """'Thousands of U.S. dollars' -> 1000 and 'U.S. dollars'."""
    text = units or "units"
    match = re.match(r"(thousand|million|billion)s?( of)?\b\s*", text, re.IGNORECASE)
    if not match:
        return 1, text
    return SCALES[match[1].lower()], text[match.end() :] or "units"


@tool(annotations={"readOnlyHint": True})
async def calc_per_person(
    source: str,
    series_id: str,
    periods: list[str] | None = None,
    geography: str | None = None,
    people: Literal[1, 1_000, 100_000] = 1,
    dollars_of: str | None = None,
) -> AdjustedResult:
    """Divide a total by the population: debt, spending, births or anything per person.

    It reads the total from its agency and the Census population of July 1 of the same
    year, from 2020 on, for the nation, a state or a county. `source` and `series_id`
    are written as in check_answer: 'treasury' and 'debt/total', 'usaspending' and
    'total/state/Texas', 'census' and 'population/births/Texas'. The newest period is used if none is
    given. `people` gives the result per 1,000 or per 100,000. For dollars, `dollars_of`
    also adjusts for inflation with the CPI-U: give a period such as '2026', or 'latest'.
    Keywords: per capita, per person, per head, each American, per resident, share of
    the debt, rate per 1,000 people.
    """
    asked = _check_periods(periods or [LATEST])
    base = _check_base(dollars_of)
    index: prices.Index | None = "CPI-U" if dollars_of else None
    warnings: list[str] = []
    found = await _read(source, series_id, asked, index, base)
    _check_total(found)
    place = _place(found, geography)
    figures = [_figure(found, p, warnings) for p in _resolve(found, asked)]
    if min(parts(f.period).year for f in figures) < FIRST_YEAR:
        raise InvalidInput(
            f"The population estimates on this server start in {FIRST_YEAR}. Do not "
            "divide earlier figures by a later population."
        )
    used = None
    if index:
        await _check_dollars(found, warnings)
        used = _add_real(found, figures, index, base, warnings)

    population_id = f"population/population/{place}"
    years = {str(parts(f.period).year) for f in figures}
    reading = await READERS["census"]({population_id: Wanted(years, False)})
    population = _series(reading, population_id)
    counts = {
        int(p): int(o.value) for p, o in population.observations.items() if o.value
    }
    times, unit = scale(found.series.units)
    if "dollar" in unit.lower():
        unit = "U.S. dollars"
    for figure in figures:
        year = parts(figure.period).year
        if year not in counts:
            newest = max(counts)
            if year != newest + 1:
                raise NotFound(
                    f"Census has no population of {place} for {year}. The newest is for "
                    f"{newest}."
                )
            warnings.append(
                f"Census has not published the population for {year}, so {figure.period} "
                f"is divided by that of July 1, {newest}."
            )
            year = newest
        figure.population, figure.population_year = counts[year], year
        amount = figure.published if figure.real is None else figure.real
        figure.per_person = amount * times * people / counts[year]
    _comparison_warnings(found, figures, warnings)

    per = "per person" if people == 1 else f"per {people:,} people"
    prices_text = f", in {used.dollars_of} dollars" if used else ""
    steps = [f"{per} = total / population on July 1 of the year"]
    if people > 1:
        steps[0] += f" × {people:,}"
    if used:
        steps.insert(
            0,
            f"total = published × index of {used.dollars_of} ({used.value:,.6g}) / "
            "index of the figure's own period",
        )
    return AdjustedResult(
        source=found.source,
        series_id=found.series_id,
        title=found.title,
        place=place,
        units=found.series.units,
        per_person_units=f"{unit}{prices_text}, {per}",
        population_vintage=_vintage(reading.provenance),
        price_index=used,
        figures=figures,
        change=_change(figures),
        formula="; ".join(steps),
        notes=[
            *NOTES,
            (
                "The population counts everyone, children included. It is not a count of "
                "taxpayers or households, and the result is not what each one owes, pays "
                "or gets."
            ),
        ],
        warnings=warnings,
        citations=[
            *found.citations,
            _cite("census", population_id, reading.provenance),
        ],
        provenance=found.provenance
        + [p for p in reading.provenance if p not in found.provenance],
    )
