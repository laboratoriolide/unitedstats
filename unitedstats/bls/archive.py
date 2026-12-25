"""The headline series, kept through the BLS API.

BLS refuses automated downloads of its flat files from cloud machines (HTTP 403,
tested 2026-12-22), so the copy is the API's reply for the curated series.
"""

import json
from datetime import UTC, datetime

from unitedstats.archive.model import ArchivedFile, Reading
from unitedstats.bls import constants
from unitedstats.bls.client import parse_observation
from unitedstats.bls.series import BY_ID
from unitedstats.core.errors import UpstreamUnavailable
from unitedstats.core.http import Download, post_json


async def _fetch() -> Download:
    this_year = datetime.now(UTC).year
    reply = await post_json(
        constants.V1.url,
        {
            "seriesid": sorted(BY_ID),
            "startyear": str(this_year - constants.V1.max_years + 1),
            "endyear": str(this_year),
        },
    )
    if reply.get("status") != "REQUEST_SUCCEEDED":
        raise UpstreamUnavailable(f"BLS did not process the request: {reply}")
    # The rest of the reply (response time, messages) differs on every call.
    results = json.dumps(reply["Results"], sort_keys=True).encode()
    return Download(results, datetime.now(UTC))


def _read(content: bytes, series_id: str) -> Reading | None:
    rows = next(
        (
            s["data"]
            for s in json.loads(content)["series"]
            if s["seriesID"] == series_id.upper()
        ),
        None,
    )
    if not rows:
        return None
    observations = [parse_observation(row) for row in rows]
    known = BY_ID.get(series_id.upper())
    adjusted = "seasonally adjusted" if known and known.seasonally_adjusted else None
    return Reading(
        title=f"{known.title}, {adjusted or 'not seasonally adjusted'}"
        if known
        else series_id,
        units=known.units if known else None,
        values={o.period: o.value for o in observations},
        preliminary=frozenset(o.period for o in observations if o.preliminary),
    )


ARCHIVED = (
    ArchivedFile(
        file_id="bls-headline-series",
        agency="U.S. Bureau of Labor Statistics",
        title="Headline series on prices, jobs, unemployment and wages",
        url=constants.V1.url,
        read=_read,
        example_series="CES0000000001",
        series_help="One of these BLS series IDs: " + ", ".join(sorted(BY_ID)),
        notice=constants.NOTICE,
        earlier=(
            "For total payroll jobs (CES0000000001), phillyfed_get_payroll_revisions has "
            "every jobs report since December 1964."
        ),
        fetch=_fetch,
    ),
)
