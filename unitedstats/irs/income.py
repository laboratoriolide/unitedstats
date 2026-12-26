"""Income and tax on individual returns by state: the IRS calls it Historic Table 2."""

from unitedstats.core.arguments import rows_to_keep
from unitedstats.core.errors import InvalidInput
from unitedstats.irs import constants, files
from unitedstats.irs.constants import ALL_CLASSES, AREAS, CLASSES, ITEMS, ItemName
from unitedstats.irs.schemas import IncomeRank, IncomeResult, IncomeRow

KNOWN = AREAS | constants.STATES
NOTE = (
    "Counts tax returns, not households or everyone: many people with low income do "
    "not file. The state is the address on the return. Dollars are not adjusted for "
    "inflation. UnitedStats computes the averages and percents."
)
CLASS_WARNING = (
    "Where fewer than 10 returns of a state have an item in an income class, the IRS "
    "adds them to another class. A 0 can mean that, not that there were none."
)


def check(
    states: list[str], items: list[ItemName], rank_by: IncomeRank | None
) -> tuple[list[str], list[ItemName]]:
    codes, _ = files.read_states(states, KNOWN)
    if not items:
        raise InvalidInput(f"Give at least one item: {', '.join(ITEMS)}.")
    if rank_by and len(set(items)) > 1:
        raise InvalidInput("Give one item to rank by.")
    return codes, list(dict.fromkeys(items))


def check_ranking(
    rank_by: IncomeRank | None, years: list[int], by_income_class: bool
) -> None:
    if rank_by and (len(years) > 1 or by_income_class):
        raise InvalidInput("Rank one year at a time, without income classes.")


def _row(
    values: dict[str, int], state: str, year: int, stub: int, item: ItemName
) -> IncomeRow:
    columns = ITEMS[item]
    returns, amount = values[columns.returns], values[columns.amount]
    agi = values["A00100"]
    return IncomeRow(
        state=state,
        name=KNOWN[state],
        year=year,
        income_class=CLASSES[stub],
        all_returns=values["N1"],
        individuals=values["N2"],
        item=item,
        returns_with_item=returns,
        amount=amount,
        average=round(1000 * amount / returns, 2) if returns else None,
        percent_of_agi=round(100 * amount / agi, 2) if agi > 0 else None,
    )


async def get_income(
    states: list[str],
    years: list[int] | None,
    items: list[ItemName],
    by_income_class: bool,
    rank_by: IncomeRank | None,
    top: int | None,
    lowest: bool,
) -> IncomeResult:
    codes, items = check(states, items, rank_by)
    keep = rows_to_keep(rank_by, top, lowest, IncomeRank)
    last = await files.newest(
        constants.INCOME_KNOWN_YEAR,
        lambda year: [constants.income_url(year)],
        files.parse_income,
    )
    asked = files.check_years(
        years, constants.INCOME_FIRST_YEAR, last, "Income by state"
    )
    check_ranking(rank_by, asked, by_income_class)
    stubs = [s for s in CLASSES if s != ALL_CLASSES] if by_income_class else [0]
    size = len(codes) * len(asked) * len(items) * len(stubs)
    if size > constants.MAX_ROWS:
        raise InvalidInput(
            f"That is {size} rows, and the limit is {constants.MAX_ROWS}. Ask for "
            "fewer states, years or items."
        )
    loaded = await files.load_all(
        [constants.income_url(year) for year in asked], files.parse_income
    )

    rows = []
    warnings = []
    for year, file in zip(asked, loaded, strict=True):
        areas = [code for code in codes if (code, ALL_CLASSES) in file.value]
        if len(areas) < len(codes):
            warnings.append(
                f"{year} has no separate figure for Puerto Rico. Until 2017 it is "
                "part of other areas (OA)."
            )
        columns = file.value["US", ALL_CLASSES]
        for item in items:
            if ITEMS[item].amount not in columns:
                extra = (
                    " That year the IRS published IRA distributions and pensions as "
                    "one figure only."
                    if year == 2018 and item in ("ira_distributions", "pensions")
                    else ""
                )
                warnings.append(f"The {year} file does not have {item}.{extra}")
                continue
            rows += [
                _row(file.value[code, stub], code, year, stub, item)
                for code in areas
                for stub in stubs
            ]
    total = len({row.state for row in rows})
    if rank_by:
        rows = _rank(rows, rank_by, lowest)[:keep]
    if by_income_class:
        warnings.append(CLASS_WARNING)
    warnings += constants.item_warnings(items, asked)
    return IncomeResult(
        rows=rows,
        total_states=total,
        items={item: ITEMS[item].description for item in items},
        note=NOTE,
        warnings=warnings,
        citations=[
            f"Internal Revenue Service, Statistics of Income, Historic Table 2, tax "
            f"year {year}, {file.url}, retrieved {file.retrieved_at:%Y-%m-%d}."
            for year, file in zip(asked, loaded, strict=True)
        ],
        provenance=[file.provenance("irs-soi-historic-table-2") for file in loaded],
    )


def _rank(rows: list[IncomeRow], rank_by: IncomeRank, lowest: bool) -> list[IncomeRow]:
    valued = [row for row in rows if getattr(row, rank_by) is not None]
    sign = 1 if lowest else -1
    return sorted(valued, key=lambda row: (sign * getattr(row, rank_by), row.state))
