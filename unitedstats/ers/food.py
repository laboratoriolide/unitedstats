"""The Food Price Outlook: price changes and forecasts by type of food."""

import csv
import io
import re
from collections import defaultdict
from datetime import datetime
from typing import NamedTuple

from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.ers import constants
from unitedstats.ers.constants import (
    ANNUAL_FILES,
    FOOD_PAGE,
    FORECAST_FILES,
    OUTLOOK_FILES,
    Stage,
)
from unitedstats.ers.files import File, check_years, links_on, load, provenance
from unitedstats.ers.schemas import (
    AnnualChange,
    FoodPrice,
    FoodPricesResult,
    Forecast,
    LatestChanges,
    PastForecast,
    PastForecastsResult,
)

INDEX = {"consumer": "Consumer Price Index", "producer": "Producer Price Index"}
BOUND = re.compile(r"(Lower|Midpoint|Upper)( bound)? of forecast interval ?(\d{4})?")
MEANING = (
    "A yearly change compares the average price of the year with the average of the "
    "year before. The change over 12 months compares two single months. They differ."
)


FORECASTS = (
    "Forecasts are ERS's, not published prices. Give the interval with the midpoint, and "
    "say so when the interval includes zero."
)


class Row(NamedTuple):
    item: str
    part_of: str | None
    attribute: str
    value: float | None


def _rows(content: bytes) -> list[list[str]]:
    return list(csv.reader(io.StringIO(content.decode("utf-8-sig"))))


def _number(text: str) -> float | None:
    return float(text) if text.strip() else None


def parse_outlook(content: bytes) -> dict[str, list[Row]]:
    """Item -> its rows. The columns before Attribute hold the item and its groups."""
    items: dict[str, list[Row]] = {}
    try:
        header, *rows = _rows(content)
        end = header.index("Attribute")
        value = header.index("Value")
        for row in rows:
            path = [name.strip() for name in row[:end] if name.strip()]
            items.setdefault(path[-1], []).append(
                Row(
                    path[-1],
                    path[-2] if len(path) > 1 else None,
                    row[end].strip(),
                    _number(row[value]),
                )
            )
    except (ValueError, IndexError) as exc:
        raise _changed(exc) from exc
    return items


def parse_annual(content: bytes) -> dict[str, dict[int, float]]:
    found: dict[str, dict[int, float]] = defaultdict(dict)
    try:
        for item, year, text in _rows(content)[1:]:
            value = _number(text)
            if value is not None:
                found[_key(item)][int(year)] = value
    except ValueError as exc:
        raise _changed(exc) from exc
    return found


class Made(NamedTuple):
    lower: float
    midpoint: float
    upper: float
    mislabelled: bool


def parse_forecasts(content: bytes, year: int) -> dict[str, dict[str, Made | None]]:
    """Item -> month the forecast was made -> the forecast, None if a value is missing.

    The file calls the midpoints of September 2023 and 2024 lower bounds, and the
    upper bounds midpoints. So the three values of a month are told apart by size.
    """
    found: dict[str, dict[str, list[tuple[float, str]]]] = {}
    try:
        for item, month, made, target, attribute, text in _rows(content)[1:]:
            months = found.setdefault(item.strip(), {})
            value = _number(text)
            bound = BOUND.match(attribute)
            if bound is None:
                raise ValueError(f"unknown attribute {attribute!r}")
            if int(target) == year and value is not None:
                key = f"{made}-{int(month):02}"
                months.setdefault(key, []).append((value, bound[1]))
        result: dict[str, dict[str, Made | None]] = {}
        for item, months in found.items():
            result[item] = {}
            for key, values in months.items():
                if len(values) > 3:
                    raise ValueError(f"{len(values)} values for {item} in {key}")
                if len(values) < 3:
                    result[item][key] = None
                    continue
                low, middle, high = sorted(value for value, _ in values)
                labels = {label for _, label in values}
                result[item][key] = Made(low, middle, high, len(labels) != 3)
    except ValueError as exc:
        raise _changed(exc) from exc
    return result


def _changed(exc: Exception) -> UpstreamError:
    return UpstreamError(f"The Food Price Outlook file has an unexpected layout: {exc}")


def _key(item: str) -> str:
    # One file says "Farm-level fruits" and the other "Farm-level fruit".
    return item.strip().lower().removesuffix("s")


def match_items(wanted: list[str], known: list[str]) -> list[str]:
    found: list[str] = []
    for text in wanted:
        exact = [item for item in known if _key(item) == _key(text)]
        words = [_key(w) for w in re.findall(r"[a-z]+", text.lower())]
        matches = exact or [
            item for item in known if words and all(w in item.lower() for w in words)
        ]
        if not matches:
            raise InvalidInput(
                f"ERS has no item {text!r}. It has: {', '.join(known)}. For other "
                "foods, BLS has price indexes: https://www.bls.gov/cpi/."
            )
        found += matches
    return list(dict.fromkeys(found))


def _price(rows: list[Row], annual: dict[int, float]) -> FoodPrice:
    single: dict[str, float | None] = {}
    bounds: dict[int, dict[str, float]] = defaultdict(dict)
    years = dict(annual)
    month = None
    for row in rows:
        if found := BOUND.fullmatch(row.attribute):
            if row.value is not None:
                bounds[int(found[3])][found[1]] = row.value
        elif found := re.fullmatch(r"Annual (\d{4})", row.attribute):
            if row.value is not None:
                years.setdefault(int(found[1]), row.value)
        else:
            single[row.attribute.partition(" ")[0]] = row.value
            if found := re.fullmatch(
                r"Year-over-year .+ to (\w+ \d{4})", row.attribute
            ):
                month = datetime.strptime(found[1], "%B %Y").strftime("%Y-%m")
    if month is None:
        raise UpstreamError(
            f"The Food Price Outlook file has no newest month for {rows[0].item}."
        )
    return FoodPrice(
        item=rows[0].item,
        part_of=rows[0].part_of,
        percent_of_food_spending=single.get("Relative"),
        latest=LatestChanges(
            month=month,
            from_previous_month=single.get("Month-to-month"),
            from_year_earlier=single.get("Year-over-year"),
            year_to_date=single.get("Year-to-date"),
        ),
        forecasts=[
            Forecast(
                year=year,
                midpoint=b["Midpoint"],
                lower_bound=b["Lower"],
                upper_bound=b["Upper"],
            )
            for year, b in sorted(bounds.items())
            if len(b) == 3
        ],
        annual=[
            AnnualChange(year=year, percent_change=value)
            for year, value in sorted(years.items(), reverse=True)
        ],
        average_20_years=single.get("20-year"),
    )


async def _file(names: dict[Stage, str], stage: Stage) -> File:
    return await load((await links_on(FOOD_PAGE, names[stage]))[0])


def _citation(file: File, table: str) -> str:
    dated = f"updated {file.link.updated}, " if file.link.updated else ""
    return (
        f"{constants.AGENCY}, Food Price Outlook, {table}, {dated}{FOOD_PAGE}, "
        f"retrieved {file.retrieved_at:%Y-%m-%d}."
    )


async def get_prices(
    items: list[str] | None = None,
    stage: Stage = "consumer",
    start_year: int | None = None,
    end_year: int | None = None,
) -> FoodPricesResult:
    check_years(start_year, end_year)
    outlook = await _file(OUTLOOK_FILES, stage)
    files = [outlook]
    parsed = parse_outlook(outlook.content)
    chosen = match_items(items, list(parsed)) if items else list(parsed)
    history: dict[str, dict[int, float]] = {}
    if start_year or end_year:
        past = await _file(ANNUAL_FILES, stage)
        files.append(past)
        history = parse_annual(past.content)

    warnings = [MEANING]
    prices = []
    for item in chosen:
        price = _price(parsed[item], history.get(_key(item), {}))
        price.annual = [
            a
            for a in price.annual
            if (start_year or a.year) <= a.year <= (end_year or a.year)
        ]
        prices.append(price)
    if any(price.forecasts for price in prices):
        warnings.append(FORECASTS)
    without = [price.item for price in prices if not price.forecasts]
    if without:
        warnings.append(f"ERS publishes no forecast for {', '.join(without)}.")
    if start_year and start_year < constants.FIRST_FOOD_YEAR:
        warnings.append(f"The series start in {constants.FIRST_FOOD_YEAR}.")
    return FoodPricesResult(
        items=prices,
        released=outlook.link.updated,
        next_release=outlook.link.next_update,
        citation=_citation(
            outlook,
            f"changes in {INDEX[stage]}es, based on Bureau of Labor Statistics data",
        ),
        warnings=warnings,
        provenance=provenance(files),
    )


async def get_past_forecasts(
    item: str, year: int, stage: Stage = "consumer"
) -> PastForecastsResult:
    file = await _file(FORECAST_FILES, stage)
    parsed = parse_forecasts(file.content, year)
    matches = match_items([item], list(parsed))
    if len(matches) > 1:
        raise InvalidInput(f"{item!r} fits {', '.join(matches)}. Choose one.")
    name = matches[0]
    forecasts = [
        PastForecast(
            made=made,
            midpoint=b.midpoint,
            lower_bound=b.lower,
            upper_bound=b.upper,
        )
        for made, b in sorted(parsed[name].items(), reverse=True)
        if b
    ]
    if not forecasts:
        raise NotFound(
            f"ERS has no forecast of {name} for {year}. They start with 2003 and "
            "reach the next calendar year from each July."
        )
    past = await _file(ANNUAL_FILES, stage)
    outlook = await _file(OUTLOOK_FILES, stage)
    # The outlook has last year's change some months before the yearly file.
    published = _price(
        parse_outlook(outlook.content)[name],
        parse_annual(past.content).get(_key(name), {}),
    ).annual
    warnings = []
    if int(forecasts[-1].made[:4]) < constants.FORECASTS_AS_PUBLISHED_SINCE:
        warnings.append(
            "ERS changed its method in 2023. Forecasts dated before "
            f"{constants.FORECASTS_AS_PUBLISHED_SINCE} are what the new method would "
            "have given with the data of that month, not what ERS published then. "
            f"The published ones are in the archived files at {FOOD_PAGE}."
        )
    if incomplete := [m for m, b in sorted(parsed[name].items()) if b is None]:
        warnings.append(
            f"Left out {', '.join(incomplete)}: ERS's file lacks one of its values, and "
            "the labels do not show reliably which."
        )
    mislabelled = [m for m, b in sorted(parsed[name].items()) if b and b.mislabelled]
    if mislabelled:
        warnings.append(
            f"ERS's file labels the values of {', '.join(mislabelled)} wrongly. "
            "UnitedStats took the lowest as the lower bound, the middle one as the "
            "midpoint and the highest as the upper bound."
        )
    return PastForecastsResult(
        item=name,
        year=year,
        actual=next((a.percent_change for a in published if a.year == year), None),
        forecasts=forecasts,
        citation=_citation(file, f"historical {INDEX[stage]} forecast series"),
        warnings=warnings,
        provenance=provenance([file, past, outlook]),
    )
