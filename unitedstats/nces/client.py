"""Calls to the NAEP Data Service, and what its answers and flags mean."""

from datetime import UTC, datetime
from typing import Any, Literal, NamedTuple
from urllib.parse import urlencode

from unitedstats.core import cache
from unitedstats.core.errors import UpstreamError
from unitedstats.core.http import get_json
from unitedstats.core.models import Provenance
from unitedstats.nces import constants
from unitedstats.nces.constants import (
    CACHE_SECONDS,
    LICENCE,
    NAMES,
    SCALES,
    SERVICE,
    SIGNIFICANT,
    STATISTICS,
    Grade,
    Measure,
    Subject,
)
from unitedstats.nces.schemas import Verdict

Kind = Literal["data", "sigacrossyear", "sigacrossjuris"]
SOURCE = "naep-data-service"


class Cell(NamedTuple):
    place: str
    year: int
    accommodations: bool
    value: float | None
    standard_error: float | None
    no_data: bool
    note: str | None


class Comparison(NamedTuple):
    """The last year against the first, or one place against another."""

    place: str
    other_place: str
    year: int
    other_year: int
    # 'R3R2': the later one had accommodations and the earlier did not.
    samples: str
    difference: float
    p_value: float
    # At 5 percent, for this pair alone. NCES tests a change, or a state against the
    # nation, in this way.
    alone: Verdict
    # Stricter, because the request compares many pairs. NCES's reports use it for one
    # state against each of the others.
    among_all: Verdict


class Reply[T](NamedTuple):
    rows: list[T]
    provenance: Provenance


def parameters(
    kind: Kind,
    subject: Subject,
    grade: Grade,
    measure: Measure,
    places: list[str],
    years: str,
) -> dict[str, str]:
    return {
        "type": kind,
        "subject": subject,
        "grade": str(grade),
        "subscale": SCALES[subject, grade].code,
        "variable": "TOTAL",
        "jurisdiction": ",".join(constants.PLACES[place] for place in places),
        "stattype": STATISTICS[measure],
        "Year": years,
        # Adds the standard errors, and the p-values of the tests.
        "QCData": "true",
    }


def address(params: dict[str, str]) -> str:
    return f"{SERVICE}?{urlencode(params, safe=',:')}"


def _note(flag: int, shown: bool) -> str | None:
    if shown:
        if flag & constants.HIGH_VARIATION:
            return "NCES says this figure varies too much to give its standard error."
        if flag & constants.LOW_RESPONSE:
            return "NCES warns that under 85 percent of those chosen took part."
        return None
    if flag & constants.NO_DATA:
        return "No data"
    if flag & constants.ZERO:
        return "It rounds to zero. NCES gives no exact figure."
    return "NCES does not publish it: it did not meet its reporting standards."


def _cell(row: dict[str, Any]) -> Cell:
    flag, shown = int(row["errorFlag"]), row["isStatDisplayable"] == 1
    error = float(row["stdError"])
    # A figure that is not shown comes as 999, with a standard error of -1.
    return Cell(
        NAMES[row["jurisdiction"]],
        int(row["year"]),
        row["sample"] == "R3",
        float(row["value"]) if shown else None,
        error if shown and error > 0 and not flag & constants.HIGH_VARIATION else None,
        not shown and bool(flag & constants.NO_DATA),
        _note(flag, shown),
    )


WORDS: dict[str, Verdict] = {
    "HIGHER": "higher",
    "LOWER": "lower",
    "EQUAL": "not significantly different",
}


def _comparison(row: dict[str, Any]) -> Comparison:
    gap, p_value = float(row["gap"]), float(row["pValue"])
    alone: Verdict = "not significantly different"
    if p_value < SIGNIFICANT:
        alone = "higher" if gap > 0 else "lower"
    if "focalYear" in row:
        place = other = NAMES[row["jurisdiction"]]
        year, other_year = int(row["focalYear"]), int(row["targetYear"])
        samples = row["focalSample"] + row["targetSample"]
    else:
        place = NAMES[row["focalJurisdiction"]]
        other = NAMES[row["targetJurisdiction"]]
        year = other_year = int(row["year"])
        samples = row["sample"]
    return Comparison(
        place,
        other,
        year,
        other_year,
        samples,
        gap,
        p_value,
        alone,
        WORDS[row["sig"]],
    )


async def _fetch(params: dict[str, str]) -> Reply[Any]:
    url = address(params)

    async def make() -> Reply[Any]:
        payload = await get_json(SERVICE, params)
        rows = payload.get("result")
        # It answers some mistakes with HTTP 200 and a sentence in place of the rows.
        if payload.get("status") != 200 or not isinstance(rows, list):
            raise UpstreamError("The NAEP Data Service answered with an error.")
        try:
            read: list[Any] = (
                [_cell(row) for row in rows]
                if params["type"] == "data"
                # Each pair comes twice, once from each side. Without data, it has no test.
                else [_comparison(row) for row in rows if row["isSigDisplayable"] == 1]
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise UpstreamError(
                "The NAEP Data Service answered in an unexpected shape."
            ) from exc
        provenance = Provenance(
            source=SOURCE,
            url=url,
            queried_at=datetime.now(UTC),
            cached=False,
            licence=LICENCE,
        )
        return Reply(read, provenance)

    reply, hit = await cache.load(f"nces {url}", make, CACHE_SECONDS)
    if hit:
        kept = reply.provenance.model_copy(update={"cached": True})
        return reply._replace(provenance=kept)
    return reply


async def fetch_cells(
    subject: Subject, grade: Grade, measure: Measure, places: list[str], years: str
) -> Reply[Cell]:
    return await _fetch(parameters("data", subject, grade, measure, places, years))


async def fetch_changes(
    subject: Subject, grade: Grade, measure: Measure, places: list[str], years: str
) -> Reply[Comparison]:
    return await _fetch(
        parameters("sigacrossyear", subject, grade, measure, places, years)
    )


async def fetch_differences(
    subject: Subject, grade: Grade, measure: Measure, places: list[str], year: str
) -> Reply[Comparison]:
    return await _fetch(
        parameters("sigacrossjuris", subject, grade, measure, places, year)
    )


async def samples_of(subject: Subject, grade: Grade) -> tuple[str, ...]:
    """Every assessment, oldest first, with one published after this was written.

    "Current" cannot share a request with other years: the service then leaves them out.
    """
    reply = await fetch_cells(
        subject, grade, "average_score", [constants.NATION], "Current"
    )
    if not reply.rows:
        raise UpstreamError("The NAEP Data Service does not name its newest year.")
    known = SCALES[subject, grade].samples
    newest = f"{reply.rows[0].year}R3"
    return known if newest in known else (*known, newest)
