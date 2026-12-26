"""Rates of crime from the National Crime Victimization Survey, as BJS publishes them."""

import re
from collections.abc import Sequence

from unitedstats.bjs.constants import (
    CRIMES,
    EARLIER_ONLY,
    EDITIONS,
    FIRST_EDITION,
    FIRST_TREND_YEAR,
    HEADINGS,
    LAST_EARLIER,
    NEW_ONLY,
    NEWEST,
    PROPERTY,
    VIOLENT,
    Characteristic,
    Crime,
    Measure,
)
from unitedstats.bjs.files import Figure, Key, Report, Table, cite, load, provenance
from unitedstats.bjs.files import table as read_table
from unitedstats.bjs.schemas import (
    CrimeRow,
    Difference,
    Estimate,
    GroupResult,
    GroupRow,
    TrendResult,
    TrendRow,
    VictimizationResult,
)
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError

# In the Methodology of Criminal Victimization, 2024: "+/- 1.52 x 1.96".
Z_95 = 1.96
DIFFERENCES: dict[int, Difference] = {
    95: "significant at 95 percent",
    90: "significant at 90 percent",
    0: "not significant",
}
PER_PERSON = "per 1,000 persons age 12 or older"
PER_HOUSEHOLD = "per 1,000 households"
REPORTED = "percent reported to police"

COVERAGE = (
    "From a survey of households, the National Crime Victimization Survey (NCVS). It "
    "counts crimes that were and were not reported to police, attempts and threats "
    "too. It leaves out homicide, crimes against children under 12 and crimes against "
    "businesses. FBI figures count crimes known to police: do not compare the two as "
    "if they were the same measure."
)
TESTS = (
    "Say that a figure rose or fell only where change_since says significant: that is "
    "BJS's own test against the comparison year. BJS publishes no test between two "
    "other years or between two groups here, so do not call those differences "
    "significant."
)
TWO_BASES = (
    "Violent crime is per 1,000 persons and property crime is per 1,000 households. Do "
    "not add or compare the two rates."
)
OVERLAP = (
    "The kinds overlap: Assault is aggravated plus simple assault, and domestic, "
    "intimate partner and stranger violence, injury and weapon are other ways to count "
    "the same crimes. Do not add them."
)
REDESIGN = (
    "The survey has a new questionnaire, which finds more crime: for 2024 it gives 28.7 "
    "violent victimizations per 1,000 persons, and the earlier one 23.3. BJS says that "
    "the two are not comparable. Do not join these figures with those of other reports "
    "or of bjs_get_violent_crime_trend."
)
PRELIMINARY = (
    "The 2025 figures are preliminary. BJS plans to publish the final ones in 2027. No "
    "interviews were made in October and November 2025, when the government was shut "
    "down, and BJS adjusted the weights for it."
)
LAST_OF_EARLIER = (
    "These are from the survey's earlier questionnaire, whose last year is 2024. Its "
    "2024 figures come from half of the sample, so their margins of error are larger. "
    "BJS says that its new questionnaire, used for 2025, is not comparable."
)
EARLIER = (
    "These are from the survey's earlier questionnaire, which ended in 2024. BJS says "
    "that the figures of its new one, used for 2025, are not comparable."
)
GROUPS_NOTE = (
    "White and Black leave out Hispanic people, who can be of any race. Other is "
    "American Indians, Alaska Natives and people of two or more races; its sample is "
    "small."
)
RESIDENCE_NOTE = "Residence is where the victim lives, not where the crime happened."
TREND_ERRORS = (
    "BJS computes the standard errors of this table with another method than those of "
    "bjs_get_victimization, so the two differ a little for the same year."
)
CAUTION = (
    "BJS says to interpret the figures marked use_with_caution with caution: 10 or "
    "fewer sample cases, or a coefficient of variation over 50 percent."
)


def unit(crime: str, measure: Measure = "rate") -> str:
    if measure == "percent_reported":
        return REPORTED
    if measure == "number":
        return "victimizations"
    return PER_HOUSEHOLD if crime in PROPERTY else PER_PERSON


def margin(figure: Figure, units: str) -> float | None:
    if figure.error is None:
        return None
    return round(figure.error * Z_95, 0 if units == "victimizations" else 2)


def _estimate(key: Key, figure: Figure, units: str, comparison: int) -> Estimate:
    tested = figure.value is not None and key.year != comparison
    return Estimate(
        year=key.year,
        value=figure.value,
        unit=units,
        standard_error=figure.error,
        margin_of_error=margin(figure, units),
        change_since=DIFFERENCES[figure.significant] if tested else None,
        use_with_caution=figure.caution,
    )


def _report_year(year: int | None, default: int, newest: int = NEWEST) -> int:
    if year is None:
        return default
    if not FIRST_EDITION <= year <= newest:
        raise InvalidInput(
            f"There is no report for {year} here. Use {FIRST_EDITION} to {newest}. "
            "bjs_get_violent_crime_trend has violent crime since 1993."
        )
    return year


def available(year: int, measure: Measure) -> list[str]:
    """The kinds of crime with this measure in the report for a year."""
    if EDITIONS[year].survey == "earlier":
        return [crime for crime in CRIMES if crime not in NEW_ONLY]
    if measure == "percent_reported":
        return []
    return [crime for crime in CRIMES if crime not in EARLIER_ONLY]


def choose(
    crimes: list[Crime] | None, measure: Measure, report_year: int | None
) -> tuple[int, list[str]]:
    """The report to read, and the kinds of crime to take from it."""
    if crimes == []:
        raise InvalidInput("Give at least one kind of crime, or leave `crimes` out.")
    year = _report_year(report_year, NEWEST)
    asked: list[str] = list(dict.fromkeys(crimes or []))
    wanted = asked or available(year, measure)
    lacks = not wanted or set(wanted) - set(available(year, measure))
    if lacks and report_year is None:
        year = LAST_EARLIER
        wanted = asked or available(year, measure)
    missing = [crime for crime in wanted if crime not in available(year, measure)]
    if missing or not wanted:
        raise NotFound(
            f"The report for {year} does not have {'; '.join(missing) or measure}. "
            f"Only the one for {NEWEST} has vandalism. Only those for {FIRST_EDITION} "
            f"to {LAST_EARLIER} have domestic, intimate partner and stranger violence, "
            "injury, weapon and percent_reported. Ask for them in separate calls."
        )
    return year, wanted


def tables_for(crimes: list[str], measure: Measure) -> list[str]:
    if measure == "percent_reported":
        return ["reported"]
    kinds = {"violent": VIOLENT, "property": PROPERTY}
    return [name for name, known in kinds.items() if set(crimes) & set(known)]


def by_crime(report: Report, crimes: list[str], measure: Measure) -> dict[Key, Figure]:
    """The figures of each crime, in the order of `crimes`, newest year first."""
    figures = {
        key: figure
        for name in tables_for(crimes, measure)
        for key, figure in read_table(report, name).figures.items()
        if key.label in crimes and key.column in (measure, "")
    }
    if absent := set(crimes) - {key.label for key in figures}:
        raise UpstreamError(
            f"{report.edition.title} no longer has {'; '.join(sorted(absent))}."
        )
    order = sorted(figures, key=lambda key: (crimes.index(key.label), -key.year))
    return {key: figures[key] for key in order}


def _warnings(report: Report, rows: Sequence[Estimate]) -> list[str]:
    if report.edition.survey == "redesigned":
        found = [COVERAGE, REDESIGN, PRELIMINARY, TESTS]
    else:
        last = report.year == LAST_EARLIER
        found = [COVERAGE, LAST_OF_EARLIER if last else EARLIER, TESTS]
    if any(row.use_with_caution for row in rows):
        found.append(CAUTION)
    return found


async def get_victimization(
    crimes: list[Crime] | None, measure: Measure, report_year: int | None
) -> VictimizationResult:
    year, chosen = choose(crimes, measure, report_year)
    report = await load(year)
    rows = [
        CrimeRow(
            crime=key.label,
            **_estimate(key, figure, unit(key.label, measure), year).model_dump(),
        )
        for key, figure in by_crime(report, chosen, measure).items()
    ]
    warnings = _warnings(report, rows)
    if report_year is None and year != NEWEST:
        warnings.insert(
            0,
            f"BJS's newest report, for {NEWEST}, does not have all of this. These are "
            f"from the report for {year}.",
        )
    tables = tables_for(chosen, measure)
    if measure == "rate" and len(tables) == 2:
        warnings.append(TWO_BASES)
    if len(chosen) > 1:
        warnings.append(OVERLAP)
    return VictimizationResult(
        report=f"{report.edition.title} ({report.edition.number})",
        preliminary=report.edition.survey == "redesigned",
        comparison_year=year,
        rows=rows,
        citation=cite(report, *tables),
        warnings=warnings,
        provenance=provenance(report),
    )


def plain(label: str) -> str:
    """'18-24' for the '18–24' of the file."""
    return re.sub(r"\s*\N{EN DASH}\s*", "-", label)


def by_group(report: Report, by: Characteristic) -> dict[Key, Figure]:
    """The total and each group. The column of a key is the crime."""
    table = read_table(report, "residence" if by == "residence" else "groups")
    return {
        key._replace(label=plain(key.label)): figure
        for key, figure in table.figures.items()
        if by == "residence" or key.section in (HEADINGS[by], "")
    }


def group_report(year: int | None) -> int:
    return _report_year(year, LAST_EARLIER, LAST_EARLIER)


async def get_by_group(by: Characteristic, report_year: int | None) -> GroupResult:
    year = group_report(report_year)
    report = await load(year)
    figures = by_group(report, by)
    columns = list(dict.fromkeys(key.column for key in figures))
    labels = list(dict.fromkeys(key.label for key in figures))
    order = sorted(
        figures.items(),
        key=lambda item: (
            columns.index(item[0].column),
            labels.index(item[0].label),
            -item[0].year,
        ),
    )
    rows = [
        GroupRow(
            crime=key.column,
            group=key.label,
            **_estimate(key, figure, unit(key.column), year).model_dump(),
        )
        for key, figure in order
    ]
    warnings = _warnings(report, rows)
    if by == "race_or_hispanic_origin":
        warnings.append(GROUPS_NOTE)
    if by == "residence":
        warnings += [RESIDENCE_NOTE, TWO_BASES]
    return GroupResult(
        report=f"{report.edition.title} ({report.edition.number})",
        comparison_year=year,
        rows=rows,
        citation=cite(report, "residence" if by == "residence" else "groups"),
        warnings=warnings,
        provenance=provenance(report),
    )


async def load_trend() -> tuple[Report, Table]:
    # Only this report has the earlier survey up to its last year.
    report = await load(LAST_EARLIER)
    return report, read_table(report, "trend")


def trend_years(start_year: int | None, end_year: int | None) -> tuple[int, int]:
    first = FIRST_TREND_YEAR if start_year is None else start_year
    last = max(first, LAST_EARLIER) if end_year is None else end_year
    if first > last:
        raise InvalidInput("start_year is after end_year.")
    if last < FIRST_TREND_YEAR or first > LAST_EARLIER:
        raise NotFound(
            f"This table covers {FIRST_TREND_YEAR} to {LAST_EARLIER}. For newer "
            "figures use bjs_get_victimization: they come from a redesigned survey."
        )
    return first, last


async def get_trend(start_year: int | None, end_year: int | None) -> TrendResult:
    first, last = trend_years(start_year, end_year)
    report, table = await load_trend()
    rows = [
        TrendRow(
            counted="all" if key.label == "total" else "reported to police",
            **_estimate(key, figure, PER_PERSON, report.year).model_dump(),
        )
        for key, figure in sorted(
            table.figures.items(),
            key=lambda item: (-item[0].year, item[0].label != "total"),
        )
        if first <= key.year <= last
    ]
    warnings = [*_warnings(report, rows), TREND_ERRORS]
    if first < FIRST_TREND_YEAR or last > LAST_EARLIER:
        warnings.append(
            f"The table covers only {FIRST_TREND_YEAR} to {LAST_EARLIER}. For 2025 use "
            "bjs_get_victimization, and do not join the two."
        )
    if first <= 2006 <= last:
        warnings.append(
            "BJS gives no figure for 2006: the survey's methods changed that year and "
            "its estimates should not be compared with other years."
        )
    return TrendResult(
        report=f"{report.edition.title} ({report.edition.number})",
        comparison_year=report.year,
        rows=rows,
        citation=cite(report, "trend"),
        warnings=warnings,
        provenance=provenance(report),
    )
