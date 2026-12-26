"""People enrolled in Medicaid and CHIP, by state and month."""

from collections import defaultdict
from typing import Literal, NamedTuple

from unitedstats.cms import constants
from unitedstats.cms.client import (
    MedicaidCount,
    MedicaidFile,
    load_medicaid,
    medicaid_provenance,
)
from unitedstats.cms.constants import FIFTY_AND_DC, NATION, TERRITORIES
from unitedstats.cms.places import check_dates, choose, read_places
from unitedstats.cms.schemas import MedicaidResult, MedicaidRow, Report
from unitedstats.core.errors import InvalidInput, NotFound

Reports = Literal["latest", "preliminary"]

BASELINE = "2013-09"

TWO_REPORTS = (
    "CMS says that preliminary and updated reports are not comparable, because only the "
    "updated ones have people covered retroactively. The newest month is always "
    "preliminary, so set against the months before it shows a false fall. Compare "
    "preliminary_total in both months, or ask for report='preliminary'."
)
MEANING = (
    "People with full benefits on the last day of the month. People for whom Medicaid "
    "pays only some costs, such as Medicare premiums, are left out in most states. chip "
    "includes the children in Medicaid that CHIP money pays for."
)
NEVER_ADD = (
    "Some of these people are in Medicare too. Never add Medicaid or CHIP to Medicare "
    "enrollment (cms_get_medicare_enrollment)."
)
SUM = (
    "The national figure is the sum of the 50 states and the District of Columbia, as "
    "in CMS's own reports. It has no territories."
)
FIRST = (
    "2013-09 is the average of July to September 2013, before the Affordable Care Act "
    "expanded Medicaid. It has only the total, and none for Connecticut and Maine. The "
    "months from then to June 2017 are not in this file."
)


class Break(NamedTuple):
    state: str
    month: str  # the first one counted in the new way
    national: bool
    text: str


# From the notes of CMS's enrollment snapshot for August 2026.
BREAKS = (
    Break(
        "California",
        "2026-03",
        True,
        "From March 2026 California leaves out people with limited benefits, and the "
        "earlier months were not corrected. Part of the fall that month, in the state "
        "and in the nation, comes from this.",
    ),
    Break(
        "Illinois",
        "2026-06",
        False,
        "Illinois corrected in June 2026 which children are in Medicaid and which in "
        "CHIP. Do not compare the two across that month.",
    ),
    Break(
        "Montana",
        "2026-08",
        False,
        "Montana corrected in August 2026 which children are in Medicaid and which in "
        "CHIP. Do not compare the two across that month.",
    ),
)


def resolve(places: list[str]) -> list[str]:
    selection = read_places(places)
    if selection.counties or selection.all_counties:
        raise InvalidInput(
            "Medicaid and CHIP enrollment comes by state here, not by county. "
            "cms_get_medicare_enrollment has counties, for Medicare."
        )
    everywhere = set(FIFTY_AND_DC) <= set(selection.states)
    lacking = [name for name in selection.states if name in TERRITORIES]
    if lacking and not everywhere:
        raise InvalidInput(f"CMS's file has no figures for {', '.join(lacking)}.")
    states = [name for name in selection.states if name not in TERRITORIES]
    return [NATION, *states] if selection.nation else states


def pick(reports: dict[str, MedicaidCount], report: Reports) -> Report | None:
    """Which of a month's reports to give: the updated one, once there is one."""
    if report == "latest" and "updated" in reports:
        return "updated"
    return "preliminary" if "preliminary" in reports else None


def _row(
    place: str, period: str, reports: dict[str, MedicaidCount], chosen: Report
) -> MedicaidRow:
    first = reports.get("preliminary")
    return MedicaidRow(
        place=place,
        period=period,
        report=chosen,
        preliminary_total=first.figures["total"] if first else None,
        **reports[chosen].figures,
    )


async def get_medicaid(
    places: list[str] | None = None,
    start: str | None = None,
    end: str | None = None,
    report: Reports = "latest",
) -> MedicaidResult:
    names = resolve(places or [NATION])
    start, end = check_dates(start, end, "month")
    file = await load_medicaid()
    known = [
        month for month, r in file.places[NATION].items() if pick(r, report) is not None
    ]
    few = len(names) <= constants.FEW_PLACES
    periods = choose(known, start, end, constants.DEFAULT_MONTHS if few else 1)
    if not periods:
        raise NotFound(
            f"CMS's file has nothing for those dates. It covers {BASELINE} (an average "
            f"of three months) and June 2017 to {max(known)}."
        )
    if len(names) * len(periods) > constants.MAX_ROWS:
        raise InvalidInput(
            f"That is {len(names) * len(periods):,} rows, and the limit is "
            f"{constants.MAX_ROWS}. Ask for fewer places or months."
        )
    rows = []
    counts: dict[tuple[str, str], MedicaidCount] = {}
    for period in periods:
        group = []
        for name in names:
            reports = file.places[name].get(period, {})
            if chosen := pick(reports, report):
                group.append(_row(name, period, reports, chosen))
                counts[name, period] = reports[chosen]
        rows += sorted(group, key=lambda row: -(row.total or 0))
    if not rows:
        raise NotFound("CMS's file has no figure for those places and dates.")
    return MedicaidResult(
        rows=rows,
        data_as_of=file.released,
        citation=_cite(file),
        warnings=[*static_warnings(names), *_warnings(names, periods, rows, counts)],
        provenance=medicaid_provenance(file),
    )


def static_warnings(names: list[str]) -> list[str]:
    """What holds whatever the figures are, so that the scripts can say it too."""
    warnings = [TWO_REPORTS, MEANING, NEVER_ADD]
    if NATION in names:
        warnings.append(SUM)
    if len(names) > constants.FEW_PLACES:
        warnings.append(
            "States differ in population, so the ones with most people are mostly the "
            "largest. For a rate, divide with calc_per_person."
        )
    return warnings


def _warnings(
    names: list[str],
    periods: list[str],
    rows: list[MedicaidRow],
    counts: dict[tuple[str, str], MedicaidCount],
) -> list[str]:
    warnings = [FIRST] if BASELINE in periods else []
    if rows[0].report == "preliminary":
        warnings.insert(0, f"{rows[0].period} is preliminary. Say so.")
    warnings += [
        b.text
        for b in BREAKS
        if (b.state in names or (b.national and NATION in names))
        and min(periods) < b.month <= max(periods)
    ]
    # The nation lacks a state in some months.
    without: defaultdict[tuple[str, str], list[str]] = defaultdict(list)
    for (_, period), count in counts.items():
        for measure, states in count.lacking.items():
            if period != BASELINE:
                without[measure, " and ".join(states)].append(period)
    warnings += [
        f"The national {measure} figure leaves out {states}, which gave none, in "
        f"{_span(months)}. CMS's own total can include a part of it."
        for (measure, states), months in without.items()
    ]
    notes: defaultdict[str, defaultdict[str, list[str]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for (name, period), count in counts.items():
        for note in count.notes:
            notes[note][name].append(period)
    for note, found in notes.items():
        who = [
            name if len(months) == len(periods) else f"{name} ({_span(months)})"
            for name, months in found.items()
        ]
        warnings.append(f"CMS notes on {', '.join(who)}: {note}.")
    empty = [
        f"{row.place} {row.period}"
        for row in rows
        if row.period != BASELINE
        and None in (row.total, row.medicaid, row.chip, row.children)
    ]
    if empty:
        warnings.append(
            f"Null means that the state gave no figure, not zero: {', '.join(empty[:12])}"
            f"{' and others' if len(empty) > 12 else ''}."
        )
    return warnings


def _span(months: list[str]) -> str:
    first, last = min(months), max(months)
    return first if first == last else f"{len(months)} months from {first} to {last}"


def _cite(file: MedicaidFile) -> str:
    released = f", released {file.released}" if file.released else ""
    return (
        f"{constants.AGENCY}, State Medicaid and CHIP Applications, Eligibility "
        f"Determinations, and Enrollment Data{released}, {constants.MEDICAID_PAGE}, "
        f"retrieved {file.download.retrieved_at:%Y-%m-%d}."
    )
