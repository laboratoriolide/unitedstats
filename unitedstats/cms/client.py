"""Medicare enrollment from CMS's API, and the file on Medicaid and CHIP."""

import asyncio
import csv
import io
import re
from collections import defaultdict
from collections.abc import Mapping
from datetime import UTC, datetime
from types import MappingProxyType
from typing import Any, NamedTuple
from urllib.parse import urlencode

from unitedstats.cms import constants
from unitedstats.cms.constants import CACHE_SECONDS, FIFTY_AND_DC, NATION
from unitedstats.core import cache
from unitedstats.core.errors import UpstreamError
from unitedstats.core.http import Download, get_file, get_json
from unitedstats.core.models import Provenance

# Medicare

MONTHS = (
    "January", "February", "March", "April", "May", "June", "July", "August",
    "September", "October", "November", "December",
)  # fmt: skip
# Our name -> CMS's column.
MEDICARE = {
    "beneficiaries": "TOT_BENES",
    "original_medicare": "ORGNL_MDCR_BENES",
    "medicare_advantage": "MA_AND_OTH_BENES",
    "aged": "AGED_TOT_BENES",
    "disabled": "DSBLD_TOT_BENES",
    "part_d": "PRSCRPTN_DRUG_TOT_BENES",
    "dual_eligible": "DUAL_TOT_BENES",
}
PLACE = ("BENE_STATE_DESC", "BENE_COUNTY_DESC", "BENE_FIPS_CD")
COLUMNS = ("YEAR", "MONTH", "BENE_GEO_LVL", *PLACE, *MEDICARE.values())
HIDDEN = "*"


class Filter(NamedTuple):
    column: str
    operator: str
    values: list[str]


class MedicareCount(NamedTuple):
    state: str
    county: str
    code: str
    period: str
    figures: dict[str, int | None]


class Reply(NamedTuple):
    rows: list[MedicareCount]
    provenance: Provenance


def params(filters: list[Filter]) -> dict[str, str]:
    found = {"size": str(constants.PAGE_SIZE), "column": ",".join(COLUMNS)}
    for n, (column, operator, values) in enumerate(filters):
        name = f"filter[f{n}][condition]"
        found |= {f"{name}[path]": column, f"{name}[operator]": operator}
        if operator in ("IN", "BETWEEN"):
            found |= {f"{name}[value][{i}]": v for i, v in enumerate(values)}
        else:
            found[f"{name}[value]"] = values[0]
    return found


def url(filters: list[Filter]) -> str:
    return f"{constants.MEDICARE_API}?{urlencode(params(filters))}"


def _count(text: str) -> int | None:
    # Hidden counts are 1 to 10, or another that would give such a count away. A zero is
    # a zero.
    return None if text == HIDDEN else int(text)


def _medicare_row(row: dict[str, str]) -> MedicareCount:
    month = row["MONTH"]
    part = "" if month == "Year" else f"-{MONTHS.index(month) + 1:02d}"
    return MedicareCount(
        state=row["BENE_STATE_DESC"],
        county=row["BENE_COUNTY_DESC"],
        code=row["BENE_FIPS_CD"].strip(),
        period=row["YEAR"] + part,
        figures={name: _count(row[column]) for name, column in MEDICARE.items()},
    )


async def fetch_medicare(filters: list[Filter]) -> Reply:
    address = url(filters)
    hit: Reply | None = cache.get(address)
    if hit is not None:
        return Reply(hit.rows, hit.provenance.model_copy(update={"cached": True}))
    answer: Any = await get_json(constants.MEDICARE_API, params(filters))
    if not isinstance(answer, list):
        raise UpstreamError("CMS answered in an unexpected shape.")
    if len(answer) >= constants.PAGE_SIZE:
        raise UpstreamError(f"CMS cut its reply at {constants.PAGE_SIZE} rows.")
    try:
        rows = [_medicare_row(row) for row in answer]
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise UpstreamError(f"CMS sent a row this tool cannot read: {exc!r}.") from exc
    reply = Reply(
        rows,
        Provenance(
            source="cms-data-api",
            url=address,
            queried_at=datetime.now(UTC),
            cached=False,
            licence=constants.LICENCE,
        ),
    )
    cache.put(address, reply, CACHE_SECONDS)
    return reply


# Medicaid and CHIP

TOTAL = "Total Medicaid and CHIP Enrollment"
MEDICAID = {
    "total": TOTAL,
    "medicaid": "Total Medicaid Enrollment",
    "chip": "Total CHIP Enrollment",
    "children": "Medicaid and CHIP Child Enrollment",
    "adults": "Total Adult Medicaid Enrollment",
}
REPORTS = {"P": "preliminary", "U": "updated"}


class MedicaidCount(NamedTuple):
    figures: dict[str, int | None]
    # What CMS notes about the state's figures of the month.
    notes: tuple[str, ...] = ()
    # Only for the nation: the states without a figure, by measure.
    lacking: Mapping[str, list[str]] = MappingProxyType({})


# Place -> month -> "preliminary" or "updated" -> figures.
Medicaid = dict[str, dict[str, dict[str, MedicaidCount]]]


class MedicaidFile(NamedTuple):
    url: str
    # The date of the release.
    released: str | None
    download: Download
    cached: bool
    places: Medicaid


def _enrolled(text: str) -> int | None:
    # A state that could not report has 0 and a note, or nothing. No state has nobody.
    return int(text.replace(",", "") or 0) or None


def parse_medicaid(content: bytes) -> Medicaid:
    places: Medicaid = {name: {} for name in (NATION, *FIFTY_AND_DC)}
    names = {code: name for name, code in FIFTY_AND_DC.items()}
    for row in csv.DictReader(io.StringIO(content.decode("utf-8-sig"))):
        month = row["Reporting Period"]
        notes: dict[str, str] = {}
        for column in MEDICAID.values():
            for note in row[f"{column} - footnotes"].split(";"):
                if note.strip():
                    notes.setdefault(note.strip().lower(), note.strip())
        places[names[row["State Abbreviation"]]].setdefault(
            f"{month[:4]}-{month[4:]}", {}
        )[REPORTS[row["Preliminary or Updated"]]] = MedicaidCount(
            {name: _enrolled(row[column]) for name, column in MEDICAID.items()},
            tuple(notes.values()),
        )
    places[NATION] = _add_up(places)
    return places


def _add_up(places: Medicaid) -> dict[str, dict[str, MedicaidCount]]:
    """The nation, which the file lacks. CMS's own totals are this sum."""
    parts: defaultdict[tuple[str, str], dict[str, MedicaidCount]] = defaultdict(dict)
    for state in FIFTY_AND_DC:
        for month, reports in places[state].items():
            for report, count in reports.items():
                parts[month, report][state] = count
    nation: defaultdict[str, dict[str, MedicaidCount]] = defaultdict(dict)
    for (month, report), counts in parts.items():
        figures: dict[str, int | None] = {}
        lacking = {}
        for name in MEDICAID:
            known = {
                state: value
                for state, count in counts.items()
                if (value := count.figures[name]) is not None
            }
            figures[name] = sum(known.values()) if known else None
            if known and len(known) < len(FIFTY_AND_DC):
                lacking[name] = [state for state in FIFTY_AND_DC if state not in known]
        nation[month][report] = MedicaidCount(figures, lacking=lacking)
    return dict(nation)


async def _find_file() -> tuple[str, str | None]:
    record = await get_json(constants.MEDICAID_RECORD, {})
    try:
        address = record["distribution"][0]["downloadURL"]
        released = str(record.get("modified") or "")[:10] or None
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise UpstreamError(
            f"{constants.MEDICAID_RECORD} no longer names the file this tool reads."
        ) from exc
    # The address is data: only the agency's own site is asked.
    if not re.fullmatch(
        rf"{re.escape(constants.MEDICAID_FILES)}[\w./%-]+\.csv", str(address)
    ):
        raise UpstreamError(f"{constants.MEDICAID_RECORD} names an unknown address.")
    return address, released


async def load_medicaid() -> MedicaidFile:
    (address, released), _ = await cache.load("cms-medicaid", _find_file, CACHE_SECONDS)

    async def load() -> tuple[Download, Medicaid]:
        download = await get_file(address)
        try:
            places = await asyncio.to_thread(parse_medicaid, download.content)
        except (KeyError, ValueError, AttributeError) as exc:
            raise UpstreamError(f"{address} has another layout: {exc!r}.") from exc
        # The figures are enough: the file itself need not stay in memory.
        return download._replace(content=b""), places

    (download, places), cached = await cache.load(address, load, CACHE_SECONDS)
    return MedicaidFile(address, released, download, cached, places)


def medicaid_provenance(file: MedicaidFile) -> Provenance:
    return Provenance(
        source="medicaid-performance-indicators",
        url=file.url,
        queried_at=file.download.retrieved_at,
        cached=file.cached,
        licence=constants.LICENCE,
    )
