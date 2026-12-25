"""Python and R scripts for the calculations.

Each joins the scripts of the tools that read the inputs, and ends with the same
calculation. What a caller types reaches the code only through those scripts, or
through json.dumps, whose strings are valid in Python and R.
"""

import json
import re
from datetime import UTC, datetime
from typing import Literal, NamedTuple, cast

from pydantic import ConfigDict, validate_call

from unitedstats.answer_check.periods import is_real, parts, period_end
from unitedstats.answer_check.reading import pick, split_id
from unitedstats.archive.pins import Pins
from unitedstats.bls import checks as bls
from unitedstats.bls.catalogue import describe
from unitedstats.bls.constants import V2
from unitedstats.bls.scripts import series_scripts
from unitedstats.calc import prices, survey
from unitedstats.calc.adjust import MAX_PERIODS, NATION, price_months, scale
from unitedstats.census import acs, constants, population, small_area, trade
from unitedstats.census.population_scripts import population_scripts
from unitedstats.census.questions import states
from unitedstats.census.schemas import Dataset
from unitedstats.census.scripts import acs_code, trade_scripts
from unitedstats.census.small_area_scripts import small_area_scripts
from unitedstats.core.errors import InvalidInput
from unitedstats.fhfa.client import uses_adjusted
from unitedstats.fhfa.constants import INDEXES, IndexName
from unitedstats.fhfa.scripts import prices_scripts
from unitedstats.reproduce.schemas import ReproductionCode, Script
from unitedstats.treasury import scripts as treasury
from unitedstats.usaspending import checks as awards
from unitedstats.usaspending import places
from unitedstats.usaspending.scripts import awards_scripts

# Pins is a class of our own, so a caller cannot send one.
STRICT = ConfigDict(extra="forbid", arbitrary_types_allowed=True)
SOURCES = "bls, census (acs1, acs5, trade, population, saipe), treasury (debt, budget, interest), fhfa and usaspending"
NO_COPIES = (
    "No dated copies are kept of {!r}. With as_of, a calculation takes BLS headline "
    "series, Census trade and FHFA prices."
)
ROW = "# " + "=" * 70


class Part(NamedTuple):
    """An input: a script that ends with `data`, and where the figures are in it."""

    title: str
    code: ReproductionCode
    python: str
    r: str


class Source(NamedTuple):
    parts: list[Part]
    units: str | None
    adjusted: bool | None
    place: str | None


def _quote(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)


def _python(value: float | str | bool | None) -> str:
    return repr(value) if not isinstance(value, str) else _quote(value)


def _r_vector(values: list[str]) -> str:
    return f"c({', '.join(map(_quote, values))})"


def _pick(
    title: str,
    code: ReproductionCode,
    names: dict[str, str],
    key: str,
    column: str,
    into: str = "published",
) -> Part:
    """Copies figures from `data`. `names`: each period, as the script calls it."""
    python = (
        f"for period, name in {_quote(names)}.items():\n"
        f'    row = data.filter(pl.col("{key}").cast(pl.String) == name)\n'
        f'    {into}[period] = row["{column}"].item()'
    )
    pairs = ", ".join(f"{_quote(p)} = {_quote(n)}" for p, n in names.items())
    r = (
        f"names_in_data <- c({pairs})\n"
        "for (period in names(names_in_data)) {\n"
        f"  row <- data[as.character(data${key}) == names_in_data[[period]], ]\n"
        "  stopifnot(nrow(row) == 1)\n"
        f"  {into}[period] <- row${column}\n"
        "}"
    )
    return Part(title, code, python, r)


def _by_kind(periods: list[str], kinds: str, what: str) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for period in periods:
        kind = parts(period).kind
        if kind not in kinds:
            raise InvalidInput(f"{what} has no figures by periods like {period}.")
        found.setdefault(kind, []).append(period)
    return found


# Adds to the figures of BLS already read, because a request covers up to 20 years.
BLS_PYTHON = """\
bls |= {
    f"{s} {y}-{p}": v
    for s, y, p, v in data.select("series_id", "year", "period", "value").iter_rows()
    if v is not None
}
"""
BLS_R = """\
with_value <- filter(data, !is.na(value))
bls[paste0(with_value$series_id, " ", with_value$year, "-", with_value$period)] <-
  with_value$value"""
# BLS's codes for a year's own figure.
YEAR_CODES = ("A01", "M13", "Q05", "S03")
YEAR_PYTHON = """

def year_of(series, year):
    # The agency's own figure for the year, or else the {how} of its parts.
    for code in {codes}:
        if f"{{series}} {{year}}-{{code}}" in bls:
            return bls[f"{{series}} {{year}}-{{code}}"]
    for kind, size in [("M", 12), ("Q", 4), ("S", 2)]:
        names = [f"{{series}} {{year}}-{{kind}}{{n:02d}}" for n in range(1, size + 1)]
        if all(name in bls for name in names):
            return sum(bls[name] for name in names){divide}
    raise SystemExit(f"{{series}} has no figure for all of {{year}}")


"""
YEAR_R = """
year_of <- function(series, year) {{
  # The agency's own figure for the year, or else the {how} of its parts.
  own <- intersect(paste0(series, " ", year, "-", c({codes})), names(bls))
  if (length(own) > 0) return(bls[[own[1]]])
  sizes <- c(M = 12, Q = 4, S = 2)
  for (kind in names(sizes)) {{
    parts <- sprintf("%s %d-%s%02d", series, year, kind, seq_len(sizes[[kind]]))
    if (all(parts %in% names(bls))) return({whole}(bls[parts]))
  }}
  stop(series, " has no figure for all of ", year)
}}

"""


def _bls_code(period: str) -> str:
    year, kind, number = parts(period)
    if kind not in "MQH":
        raise InvalidInput(f"BLS has no figures by periods like {period}.")
    return f"{year}-{'S' if kind == 'H' else kind}{number:02d}"


def windows(years: set[int], max_years: int) -> list[tuple[int, int]]:
    """The fewest (first year, last year) requests that cover the years."""
    found: list[tuple[int, int]] = []
    for year in sorted(years):
        if found and year - found[-1][0] < max_years:
            found[-1] = (found[-1][0], year)
        else:
            found.append((year, year))
    return found


def _bls_parts(
    series_ids: list[str],
    periods: list[str],
    pins: Pins | None,
    python: str = "",
    r: str = "",
) -> list[Part]:
    """The requests for the years of the periods. `python` and `r` go at the end."""
    years = {parts(p).year for p in periods}
    found = [
        Part(
            f"{' and '.join(series_ids)} from BLS",
            series_scripts(series_ids, first, last, pins),
            BLS_PYTHON,
            BLS_R,
        )
        for first, last in windows(years, V2.max_years)
    ]
    last = found[-1]
    found[-1] = last._replace(python=last.python + python, r=last.r + r)
    return found


def _bls_figures(series_id: str, periods: list[str]) -> tuple[str, str]:
    """Code that takes the figures of the periods out of `bls`."""
    python, r = "\n", "\n"
    if any(parts(p).kind == "A" for p in periods):
        how = bls.yearly(series_id)
        if how == "unknown":
            raise InvalidInput(
                f"There is no script for a year of {series_id}: this server cannot tell "
                "how BLS makes it from the months. Use a month or a quarter."
            )
        python = YEAR_PYTHON.format(
            how=how,
            codes=_quote(YEAR_CODES),
            divide=" / size" if how == "average" else "",
        )
        r = YEAR_R.format(
            how=how,
            codes=", ".join(map(_quote, YEAR_CODES)),
            whole="mean" if how == "average" else "sum",
        )
    for period in periods:
        if parts(period).kind == "A":
            python += f'published["{period}"] = year_of("{series_id}", {period})\n'
            r += f'published["{period}"] <- year_of("{series_id}", {period}L)\n'
        else:
            name = f"{series_id} {_bls_code(period)}"
            python += f'published["{period}"] = bls["{name}"]\n'
            r += f'published["{period}"] <- bls[["{name}"]]\n'
    return python.rstrip(), r.rstrip()


def _treasury(series_id: str, periods: list[str]) -> Source:
    form = "'debt/total', 'budget/deficit' or 'interest/total'"
    kind, name = split_id(series_id.lower(), 2, form)
    fields = {
        "debt": ("total", "held_by_public", "intragovernmental"),
        "budget": ("receipts", "outlays", "deficit"),
        "interest": ("total", "public_issues", "government_accounts"),
    }
    if kind not in fields:
        raise InvalidInput(f"There is no script for {series_id!r}, only for {form}.")
    field = pick(name, fields[kind], "Treasury figure")
    if kind == "debt" and field != "total" and any(p.startswith("FY") for p in periods):
        raise InvalidInput("Treasury gives only the total debt for a fiscal year.")
    found = []
    groups = _by_kind(periods, "DMF" if kind == "debt" else "MF", "Treasury")
    for letter, group in groups.items():
        names = {p: p.removeprefix("FY") for p in group}
        start, end = min(names.values()), max(names.values())
        if kind == "debt":
            frequency = {"D": "day", "M": "month_end", "F": "fiscal_year"}[letter]
            code = treasury.debt_scripts(
                cast(Literal["day", "month_end", "fiscal_year"], frequency), start, end
            )
        else:
            build = {
                "budget": treasury.budget_scripts,
                "interest": treasury.interest_scripts,
            }[kind]
            code = build("month" if letter == "M" else "fiscal_year", start, end)
        found.append(_pick(f"{series_id} from Treasury", code, names, "period", field))
    return Source(found, "U.S. dollars", None, NATION)


def _census(
    series_id: str, periods: list[str], vintage: int | None, pins: Pins | None
) -> Source:
    kind, rest = split_id(series_id, 2, "'acs1/B19013_001/Texas'")
    kind = kind.lower()
    if pins and kind != "trade":
        raise InvalidInput(NO_COPIES.format(series_id))
    title = f"{series_id} from Census"
    years = [parts(p).year for p in periods]
    if kind in ("acs1", "acs5"):
        variable, place = split_id(rest, 2, f"'{kind}/B19013_001/Texas'")
        if acs.read_variables([variable])[0][1] is None:
            raise InvalidInput(f"Give the line of {variable} too: {variable}_001.")
        groups = _by_kind(periods, "A" if kind == "acs1" else "R", "This survey")
        assert groups
        dataset: Dataset = "1-year" if kind == "acs1" else "5-year"
        code = acs_code([variable], [place], years, dataset, controlled_as_zero=True)
        names = {p: str(parts(p).year) for p in periods}
        part = _pick(title, code, names, "year", "estimate")
        margins = _pick(title, code, names, "year", "margin_of_error", "margins")
        both = part._replace(
            python=f"{part.python}\n{margins.python}", r=f"{part.r}\n{margins.r}"
        )
        return Source([both], "Dollars", None, place)
    if kind == "trade":
        flow, partner = split_id(rest, 2, "'trade/balance/Ecuador'")
        flow = pick(flow, ("exports", "imports", "balance"), "trade figure")
        found = []
        for letter, group in _by_kind(periods, "AM", "Trade").items():
            in_group = [parts(p).year for p in group]
            code = trade_scripts(
                [partner],
                min(in_group),
                max(in_group),
                "annual" if letter == "A" else "monthly",
                pins,
            )
            found.append(_pick(title, code, {p: p for p in group}, "period", flow))
        adjusted = trade.ALIASES.get(partner.lower(), partner) == trade.WORLD_ADJUSTED
        return Source(found, trade.UNITS, adjusted, None if states(partner) else NATION)
    if kind == "population":
        field, place = split_id(rest, 2, "'population/births/Texas'")
        field = pick(field, population.COLUMNS, "population figure")
        _by_kind(periods, "A", "The population series")
        code = population_scripts(
            [place], sorted(set(years)), vintage=_vintage(vintage)
        )
        names = {p: p for p in periods}
        return Source([_pick(title, code, names, "year", field)], "People", None, place)
    if kind == "saipe":
        field, place = split_id(rest, 2, "'saipe/median_household_income/Texas'")
        measure = small_area.BY_NAME[pick(field, small_area.BY_NAME, "SAIPE measure")]
        _by_kind(periods, "A", "SAIPE")
        code = small_area_scripts([place], sorted(set(years)), [measure])
        names = {p: p for p in periods}
        units = small_area.MEASURES[measure].units
        part = _pick(title, code, names, "year", "estimate")
        return Source([part], units, None, place)
    raise InvalidInput(f"There is no script for {series_id!r}. There is for {SOURCES}.")


def _vintage(vintage: int | None) -> int:
    if vintage is None:
        raise InvalidInput(
            "Give `vintage` too, the population_vintage of the result, so the script "
            "always reads the same file."
        )
    return vintage


def _fhfa(series_id: str, periods: list[str], pins: Pins | None) -> Source:
    name, place = split_id(series_id, 2, "'purchase-only/TX'")
    index = cast(IndexName, pick(name.lower().removesuffix("-nsa"), INDEXES, "index"))
    adjusted = uses_adjusted(index, not name.lower().endswith("-nsa"))
    found = []
    for letter, group in _by_kind(periods, "MQ", "FHFA").items():
        code = prices_scripts(
            [place],
            index,
            "quarterly" if letter == "Q" else "monthly",
            adjusted,
            min(group),
            max(group),
            pins,
        )
        names = {p: p for p in group}
        found.append(_pick(f"{series_id} from FHFA", code, names, "period", "value"))
    return Source(found, "Index", adjusted, place)


def _usaspending(series_id: str, periods: list[str]) -> Source:
    field, chosen = awards.read_id(series_id)
    found = []
    for letter, group in _by_kind(periods, "MQF", "USAspending").items():
        names = {p: p for p in group}
        if letter == "Q":
            names = {p: _fiscal_quarter(p) for p in group}
        fiscal = [period_end(p)[0] + (period_end(p)[1] > 9) for p in group]
        code = awards_scripts(
            chosen.agency,
            chosen.state,
            chosen.country,
            chosen.location,
            {"M": "month", "Q": "quarter", "F": "fiscal_year"}[letter],  # type: ignore[arg-type]
            min(fiscal),
            max(fiscal),
        )
        title = f"{series_id} from USAspending"
        found.append(_pick(title, code, names, "period", field))
    place: str | None = NATION
    if chosen.country:
        place = None if states(places.country(chosen.country).name) else NATION
    elif chosen.state:
        place = places.state(chosen.state).name
    return Source(found, "U.S. dollars", None, place)


def _fiscal_quarter(period: str) -> str:
    year, _, number = parts(period)
    return f"FY{year + 1} Q1" if number == 4 else f"FY{year} Q{number + 1}"


def _source(
    source: str,
    series_id: str,
    periods: list[str],
    index: tuple[prices.Index, list[str]] | None,
    vintage: int | None,
    pins: Pins | None,
) -> tuple[Source, str]:
    """The input, with the price index when one is needed, and the index's ID."""
    source, series_id = source.strip().lower(), series_id.strip()
    if pins and source in ("treasury", "usaspending"):
        raise InvalidInput(NO_COPIES.format(series_id))
    if source == "bls":
        series_id = series_id.upper()
        known = describe(series_id)
        found = Source(
            [],
            known.units if known else None,
            bls.adjusted(series_id),
            bls.place(series_id),
        )
    elif source == "treasury":
        found = _treasury(series_id, periods)
    elif source == "census":
        found = _census(series_id, periods, vintage, pins)
    elif source == "fhfa":
        found = _fhfa(series_id, periods, pins)
    elif source == "usaspending":
        found = _usaspending(series_id, periods)
    else:
        raise InvalidInput(
            f"There is no script for a calculation with {source!r} yet, only with "
            f"{SOURCES}. reproduce_code may have one for the data tool itself."
        )
    index_id = ""
    months: list[str] = []
    if index:
        name, months = index
        adjusted = found.adjusted is True and any(
            parts(p).kind in "DMQH" for p in periods
        )
        index_id = prices.SERIES[name][-1 if adjusted else 0]
    if source == "bls":
        ids = [series_id, index_id] if index_id else [series_id]
        code = _bls_figures(series_id, periods)
        return found._replace(
            parts=_bls_parts(ids, [*periods, *months], pins, *code)
        ), index_id
    if index_id:
        found = found._replace(parts=found.parts + _bls_parts([index_id], months, pins))
    return found, index_id


def _strip(code: str) -> str:
    """The code without what is only true of it alone: its output, and printing it."""
    code = code.rstrip().removesuffix("print(data)").rstrip()
    return re.sub(r"^# Output: .*\n", "", code, count=1, flags=re.MULTILINE)


def _join(
    tool: str,
    title: str,
    inputs: list[Part],
    before: tuple[str, str],
    after: tuple[str, str],
    notes: list[str],
) -> ReproductionCode:
    head = (
        f"# {title}\n"
        f"# Written by UnitedStats ({tool}) on {datetime.now(UTC):%Y-%m-%d}\n"
        "# The calculation is UnitedStats' own, not the agency's.\n"
        "# Output: `data` at the end, and the raw files in data/raw/\n"
    )
    scripts = []
    for language, start, end in (
        ("python", before[0], after[0]),
        ("r", before[1], after[1]),
    ):
        blocks = [f"{head}\n{start}"]
        packages: set[str] = set()
        for number, part in enumerate(inputs, start=1):
            script = next(s for s in part.code.scripts if s.language == language)
            packages |= set(script.packages)
            code = _strip(script.code)
            if number > 1:
                # Two requests to one agency would leave a single raw file.
                for name in ("treasury.json", "usaspending.json", "bls_"):
                    code = code.replace(f"/{name}", f"/input_{number}_{name}")
                    code = code.replace(f'"{name}', f'"input_{number}_{name}')
            copy = part.python if language == "python" else part.r
            blocks.append(
                f"{ROW}\n# Input {number}: {part.title}\n{ROW}\n{code}\n\n"
                f"# Keep the figures of the calculation ----\n\n{copy}\n"
            )
        blocks.append(f"{ROW}\n# Calculation\n{ROW}\n\n{end.strip()}\nprint(data)\n")
        scripts.append(
            Script(
                language=cast(Literal["python", "r"], language),
                code="\n\n".join(blocks),
                packages=sorted(packages),
            )
        )
    every = [note for part in inputs for note in part.code.notes]
    return ReproductionCode(
        tool=tool,
        source_url=" ".join(dict.fromkeys(p.code.source_url for p in inputs)),
        scripts=scripts,
        notes=[*notes, *dict.fromkeys(every)],
    )


ADJUST_PYTHON = """\
PERIODS = {periods}
{settings}

def price(months):
    \"\"\"The average index. BLS never published October 2025, and leaves it out too.\"\"\"
    names = [f"{index} {{month}}" for month in months]
    values = [bls[name] for name in names if name in bls]
    if names[-1] not in bls or len(values) < len(months) - 1:
        raise SystemExit(f"The price index is not published for {{months}}")
    return sum(values) / len(values)


rows = []
for period in PERIODS:
    row = {{"period": period, "published": published[period]}}
{steps}    rows.append(row)
data = pl.DataFrame(rows, infer_schema_length=None)

# Percent change from the first period. From or to a negative number it has no meaning.
for name in {names}:
    first = data[name][0]
    data = data.with_columns(
        pl.when((first > 0) & (pl.col(name) >= 0))
        .then(100 * (pl.col(name) / first - 1))
        .alias(f"{{name}}_change")
    )
"""
ADJUST_R = """\
periods <- c({periods})
{settings}
# The average index. BLS never published October 2025, and leaves it out too.
price <- function(months) {{
  wanted <- paste("{index}", months)
  values <- bls[intersect(wanted, names(bls))]
  if (!tail(wanted, 1) %in% names(bls) || length(values) < length(months) - 1) {{
    stop("The price index is not published for ", toString(months))
  }}
  mean(values)
}}

data <- tibble(period = periods, published = unname(published[periods]))
{steps}
# Percent change from the first period. From or to a negative number it has no meaning.
change <- function(x) if_else(x[1] > 0 & x >= 0, 100 * (x / x[1] - 1), NA_real_)
data <- mutate(data, across(c({names}), change, .names = "{{.col}}_change"))
"""


def _codes(months: list[str]) -> list[str]:
    return [_bls_code(month) for month in months]


def _adjusted_scripts(
    tool: str,
    source: str,
    series_id: str,
    periods: list[str],
    dollars_of: str | None,
    price_index: prices.Index | None,
    people: int | None = None,
    geography: str | None = None,
    vintage: int | None = None,
    pins: Pins | None = None,
) -> ReproductionCode:
    periods = list(dict.fromkeys(p.strip() for p in periods))
    if not 1 <= len(periods) <= MAX_PERIODS or not all(map(is_real, periods)):
        raise InvalidInput(
            f"Give 1 to {MAX_PERIODS} `periods`, as in the result and not 'latest', so "
            "the script always reads the same ones."
        )
    periods.sort(key=period_end)
    base = dollars_of.strip() if dollars_of else None
    base = None if base and base.lower() == "latest" else base
    if base and not is_real(base):
        raise InvalidInput(f"{base!r} is not a period.")

    of_period: dict[str, list[str]] = {}
    index = None
    if price_index:
        agency, given = source.strip().lower(), series_id.strip()
        given = given.upper() if agency == "bls" else given
        of_period = {p: price_months(agency, given, p) for p in periods}
        of_base = prices.months_of(base) if base else of_period[periods[-1]]
        months = sorted({m for group in [of_base, *of_period.values()] for m in group})
        index = (price_index, months)
    found, index_id = _source(source, series_id, periods, index, vintage, pins)
    inputs = list(found.parts)
    survey_margin = any("margins[" in part.python for part in inputs)
    title = f"{series_id.strip()}"
    python, r, py_set, r_set = "", "", "", ""
    names = ["published"]
    if price_index:
        title += f", in {base or periods[-1]} dollars ({price_index}, {index_id})"
        by_period = "".join(
            f"    {_quote(p)}: {_quote(_codes(m))},\n" for p, m in of_period.items()
        )
        py_set += (
            "# Months of prices for each period, and for the dollars to use.\n"
            f"MONTHS = {{\n{by_period}}}\n"
            f"BASE = {json.dumps(_codes(of_base))}\n"
        )
        listed = ",\n".join(
            f"  {_quote(p)} = {_r_vector(_codes(m))}" for p, m in of_period.items()
        )
        r_set += (
            "# Months of prices for each period, and for the dollars to use.\n"
            f"months <- list(\n{listed}\n)\nbase <- {_r_vector(_codes(of_base))}\n"
        )
        python += (
            '    row["price_index"] = price(MONTHS[period])\n'
            '    factor = price(BASE) / row["price_index"]\n'
            '    row["real"] = row["published"] * factor\n'
        )
        r += (
            "data <- data |>\n"
            "  mutate(\n"
            "    price_index = vapply(months[period], price, numeric(1), USE.NAMES = FALSE),\n"
            "    real = published * price(base) / price_index\n"
            "  )\n"
        )
        names.append("real")
    if survey_margin:
        python += '    row["margin_of_error"] = margins[period]\n'
        r += "data <- mutate(data, margin_of_error = unname(margins[period]))\n"
        if price_index:
            python += (
                "    if margins[period] is not None:\n"
                '        row["real_margin_of_error"] = margins[period] * factor\n'
            )
            r += (
                "data <- mutate(\n"
                "  data,\n"
                "  real_margin_of_error = margin_of_error * price(base) / price_index\n"
                ")\n"
            )
    if people:
        year_of = {p: min(parts(p).year, _vintage(vintage)) for p in periods}
        place = geography or found.place
        if place is None:
            raise InvalidInput("Give `geography`, the place of the result.")
        if place.strip().lower() in {"us", "usa", "nation"}:
            place = NATION
        code = population_scripts(
            [place], sorted(set(year_of.values())), vintage=vintage
        )
        inputs.append(
            _pick(
                f"Population of {place} on July 1, from Census",
                code,
                {p: str(year) for p, year in year_of.items()},
                "year",
                "population",
                "population_of",
            )
        )
        per = "per person" if people == 1 else f"per {people:,} people"
        title += f", {per}"
        times = f"{scale(found.units)[0] * people:.0f}"
        by = "" if times == "1" else f" * {times}"
        amount = "real" if price_index else "published"
        python += (
            '    row["population"] = population_of[period]\n'
            f'    row["per_person"] = row["{amount}"]{by} / population_of[period]\n'
        )
        r += (
            "data <- data |>\n"
            "  mutate(\n"
            "    population = unname(population_of[period]),\n"
            f"    per_person = {amount}{by} / population\n"
            "  )\n"
        )
        names.append("per_person")
    frames = (
        ["published"] + ["margins"] * survey_margin + ["population_of"] * bool(people)
    )
    if any("bls" in part.python for part in inputs):
        frames.append("bls")
    before = (
        "# Figures of each period, filled in below.\n"
        + "\n".join(f"{name} = {{}}" for name in frames)
        + "\n",
        "# Figures of each period, filled in below.\n"
        + "\n".join(f"{name} <- c()" for name in frames)
        + "\n",
    )
    py_end = ADJUST_PYTHON.format(
        periods=_quote(periods),
        settings=py_set,
        index=index_id,
        steps=python,
        names=_quote(names),
    )
    r_end = ADJUST_R.format(
        periods=", ".join(map(_quote, periods)),
        settings=r_set,
        index=index_id,
        steps=r,
        names=", ".join(names),
    )
    if not price_index:
        # Nothing here needs prices.
        py_end = re.sub(r"\ndef price.*?\n\n\n", "\n", py_end, flags=re.DOTALL)
        r_end = re.sub(r"# The average index.*?\n}\n\n", "", r_end, flags=re.DOTALL)
    return _join(
        tool,
        title,
        inputs,
        before,
        (py_end, r_end),
        [
            (
                "The columns ending in _change are the percent change from the first "
                "period, in that column's own terms."
            )
        ],
    )


@validate_call(config=STRICT)
def real_scripts(
    source: str,
    series_id: str,
    periods: list[str],
    dollars_of: str | None = None,
    price_index: prices.Index = "CPI-U",
    pins: Pins | None = None,
) -> ReproductionCode:
    return _adjusted_scripts(
        "calc_real_values",
        source,
        series_id,
        periods,
        dollars_of,
        price_index,
        pins=pins,
    )


@validate_call(config=STRICT)
def per_person_scripts(
    source: str,
    series_id: str,
    periods: list[str] | None = None,
    geography: str | None = None,
    people: Literal[1, 1_000, 100_000] = 1,
    dollars_of: str | None = None,
    vintage: int | None = None,
) -> ReproductionCode:
    return _adjusted_scripts(
        "calc_per_person",
        source,
        series_id,
        periods or [],
        dollars_of,
        "CPI-U" if dollars_of else None,
        people,
        geography,
        _vintage(vintage),
    )


SUM_PYTHON = """\
def add_up(rows):
    \"\"\"The sum and its margin. Of the estimates of zero, only the largest counts.\"\"\"
    if rows["estimate"].null_count():
        raise SystemExit("An estimate is missing, so the sum would be too low")
    total = rows["estimate"].sum()
    if rows["margin_of_error"].null_count():
        return total, None
    zeros = rows.filter(pl.col("estimate") == 0)["margin_of_error"].max() or 0
    others = rows.filter(pl.col("estimate") != 0)["margin_of_error"]
    return total, ((others**2).sum() + zeros**2) ** 0.5


total, margin = add_up(top)
data = [{"result": "total", "estimate": total, "margin_of_error": margin}]
"""
SUM_R = """\
# The sum and its margin. Of the estimates of zero, only the largest counts.
add_up <- function(rows) {
  if (anyNA(rows$estimate)) stop("An estimate is missing, so the sum would be too low")
  zero <- rows$estimate == 0
  c(
    sum(rows$estimate),
    sqrt(sum(rows$margin_of_error[!zero]^2) + max(0, rows$margin_of_error[zero])^2)
  )
}

total <- add_up(top)
data <- tibble(result = "total", estimate = total[1], margin_of_error = total[2])
"""
RATIO_PYTHON = """
# The ratio, with Census's formula for {what}.
of, of_margin = add_up(bottom)
ratio = total / of
ratio_margin = None
if margin is not None and of_margin is not None:
    above, below = margin**2, (ratio * of_margin) ** 2
{formula}
    ratio_margin = root / of
data += [
    {{"result": "divided_by", "estimate": of, "margin_of_error": of_margin}},
    {{"result": "ratio", "estimate": ratio, "margin_of_error": ratio_margin}},
]
"""
RATIO_R = """
# The ratio, with Census's formula for {what}.
of <- add_up(bottom)
ratio <- total[1] / of[1]
above <- total[2]^2
below <- (ratio * of[2])^2
{formula}
data <- bind_rows(
  data,
  tibble(result = "divided_by", estimate = of[1], margin_of_error = of[2]),
  tibble(result = "ratio", estimate = ratio, margin_of_error = root / of[1])
)
"""
NEGATIVE = (
    "# If the root would be of a negative number, Census uses the ratio's formula."
)


@validate_call(config=STRICT)
def acs_total_scripts(
    variables: list[str],
    geographies: list[str],
    year: int | None = None,
    dataset: Dataset = "1-year",
    of_variables: list[str] | None = None,
    of_geographies: list[str] | None = None,
    is_share: bool = True,
) -> ReproductionCode:
    if year is None:
        raise InvalidInput(
            "Give `year`, the last one of the result's period, so the script always "
            "reads the same files."
        )
    if of_geographies and not of_variables:
        raise InvalidInput("of_geographies needs of_variables.")

    def read(lines: list[str], places: list[str], into: dict[str, list[str]]) -> Part:
        python, r = [], []
        for name, chosen in into.items():
            ids = [f"{table}_{line}" for table, line in acs.read_variables(chosen)]
            if any(line.endswith("_None") for line in ids):
                raise InvalidInput("Name the lines to add, not a whole table.")
            python.append(
                f'{name} = data.filter(pl.col("variable").is_in({_quote(ids)}))'
            )
            r.append(f"{name} <- filter(data, variable %in% {_r_vector(ids)})")
        return Part(
            "ACS estimates from Census",
            acs_code(lines, places, [year], dataset, controlled_as_zero=True),
            "\n".join(python),
            "\n".join(r),
        )

    if of_variables and of_geographies:
        inputs = [
            read(variables, geographies, {"top": variables}),
            read(of_variables, of_geographies, {"bottom": of_variables}),
        ]
    else:
        lines = list(dict.fromkeys([*variables, *(of_variables or [])]))
        both = {"top": variables} | ({"bottom": of_variables} if of_variables else {})
        inputs = [read(lines, geographies, both)]
    python, r = SUM_PYTHON, SUM_R
    if of_variables:
        what = "shares" if is_share else "ratios"
        python += RATIO_PYTHON.format(
            what=what,
            formula=f"    {NEGATIVE}\n"
            "    root = (above - below if above >= below else above + below) ** 0.5"
            if is_share
            else "    root = (above + below) ** 0.5",
        )
        r += RATIO_R.format(
            what=what,
            formula=f"{NEGATIVE}\n"
            "root <- sqrt(if (isTRUE(above >= below)) above - below else above + below)"
            if is_share
            else "root <- sqrt(above + below)",
        )
    python += "data = pl.DataFrame(data, infer_schema_length=None)\n"
    result = _join(
        "calc_acs_total",
        f"ACS estimates added up, {year}, {dataset}",
        inputs,
        ("", ""),
        (python, r),
        [f"The margins are at the 90 percent level. The formulas: {survey.HANDBOOK}"],
    )
    return result.model_copy(update={"source_url": constants.ACS_FILES})
