"""Downloads a release, finds series in it and cites them."""

import asyncio
import re
from datetime import UTC, datetime
from functools import partial
from typing import NamedTuple

from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.core.http import get_file
from unitedstats.core.models import Provenance
from unitedstats.core.shared import together
from unitedstats.frb import constants
from unitedstats.frb.constants import (
    G17_MEASURES,
    H15_NAMES,
    HEADLINES,
    RELEASES,
    ReleaseId,
)
from unitedstats.frb.parse import Series, parse
from unitedstats.frb.schemas import (
    DataResult,
    Observation,
    SearchResult,
    SeriesData,
    SeriesInfo,
)

# G.17: "subject to revision in each of the subsequent five months"
# (federalreserve.gov/releases/g17/IpNotes.htm). G.19: its performance evaluation of
# December 2025. Both read 2026-12-25. The files do not mark which values are new.
REVISIONS = (
    "The newest months are preliminary. The Board revises each month of G.17 in the "
    "next five releases and G.19 regularly, and at times both further back. Give the "
    "date of the release with a recent figure."
)
# federalreserve.gov/releases/g19/g19_technical_qa.htm, read 2026-12-25. The months are
# those since 2010 in which the level and the Board's own growth rate disagree most.
BREAKS = (
    "Levels of consumer credit (G.19) jump when the Board changes its sources, as in "
    "December 2010, December 2015, June 2021, December 2024 and March 2025. Do not "
    "compute a change across such a month. Use the Board's own percent changes, such as "
    "DTCTL_@%A_BA.M, which leave the breaks out."
)


class Loaded(NamedTuple):
    series: dict[str, Series]
    retrieved_at: datetime
    last_modified: datetime | None


def release_of(name: str) -> ReleaseId:
    if name.split(".")[0] in G17_MEASURES:
        return "G17"
    return "H15" if name.startswith(H15_NAMES) else "G19"


def resolve_request(
    series_names: list[str],
    start_year: int | None,
    end_year: int | None,
    latest: int | None = None,
) -> tuple[list[str], int, int]:
    names = list(dict.fromkeys(name.strip().upper() for name in series_names))
    if not 1 <= len(names) <= constants.MAX_SERIES:
        raise InvalidInput(f"Give 1 to {constants.MAX_SERIES} series names.")
    for name in names:
        if not re.fullmatch(r"[A-Z0-9_.@%]{1,60}", name):
            raise InvalidInput(
                f"{name!r} is not a series name. Find one with frb_search_series."
            )
    end = end_year or datetime.now(UTC).year
    if latest is not None and latest < 1:
        raise InvalidInput("latest is how many values to return, so at least 1.")
    default = constants.FIRST_YEAR if latest else end - constants.DEFAULT_YEARS + 1
    start = start_year or default
    if start > end:
        raise InvalidInput("start_year is after end_year.")
    return names, start, end


async def _load(release: ReleaseId) -> tuple[Loaded, bool]:
    about = RELEASES[release]

    async def read() -> Loaded:
        download = await get_file(about.url)
        # Parsing takes seconds; keep the server free meanwhile.
        series = await asyncio.to_thread(parse, download.content)
        return Loaded(series, download.retrieved_at, download.last_modified)

    return await cache.load(about.url, read, cache.until_release(about.time))


def _info(series: Series) -> SeriesInfo:
    periods = list(series.published() or series.values)
    return SeriesInfo(
        series_name=series.name,
        title=series.title,
        units=series.units,
        frequency=series.frequency,
        seasonally_adjusted=series.seasonally_adjusted,
        first_period=periods[0],
        last_period=periods[-1],
    )


def _citation(series: Series, release: ReleaseId, loaded: Loaded) -> str:
    about = RELEASES[release]
    dated = f"file of {loaded.last_modified:%Y-%m-%d}, " if loaded.last_modified else ""
    return (
        f"{constants.AGENCY}, {about.title}, {series.title}, series {series.name}, "
        f"{dated}{about.page}, retrieved {loaded.retrieved_at:%Y-%m-%d}."
    )


def _words(text: str) -> set[str]:
    # A final "s" is dropped so that "semiconductors" finds "semiconductor".
    return {w.removesuffix("s") for w in re.findall(r"[a-z0-9]+", text.lower())}


async def search(query: str) -> SearchResult:
    loaded = await together([partial(_load, release) for release in RELEASES])
    every = {name: s for data, _ in loaded for name, s in data.series.items()}
    words = _words(query)
    if not words:
        matches = [every[name] for name in HEADLINES if name in every]
    else:
        ranked = []
        for series in every.values():
            text = f"{series.name} {series.title} {HEADLINES.get(series.name, '')}"
            score = len(words & _words(text))
            if score:
                order = (
                    -score,
                    series.name not in HEADLINES,
                    "discontinued" in series.title,
                    series.frequency != "monthly",
                    not series.seasonally_adjusted,
                    len(series.title),
                )
                ranked.append((order, series))
        ranked.sort(key=lambda pair: pair[0])
        matches = [series for _, series in ranked[: constants.MAX_MATCHES]]
    return SearchResult(
        matches=[_info(series) for series in matches],
        note=(
            f"At most {constants.MAX_MATCHES} matches, monthly and seasonally adjusted "
            "first. In G.17 names, .S is adjusted and .N is not; add .Q for quarters, "
            "and .A in their place gives years. In H.15 names, .B is each business "
            "day, .D each day, .WF or .WW a week's average, .M a month's and .A a "
            "year's. An empty query lists the headlines."
        ),
    )


def has_breaks(name: str) -> bool:
    """Whether it is a level of G.19, and not a flow or a percent change."""
    return name.startswith("DTCTL") and "%" not in name and "_XDF_" not in name


def static_warnings(names: list[str]) -> list[str]:
    """Those that do not depend on the values, so the scripts give them too."""
    warnings = [BREAKS] if any(map(has_breaks, names)) else []
    # Market rates are not revised.
    if any(release_of(name) != "H15" for name in names):
        warnings.append(REVISIONS)
    return warnings


def _provenance(
    releases: list[ReleaseId], loaded: list[tuple[Loaded, bool]]
) -> Provenance:
    return Provenance(
        source="federal-reserve-board-releases",
        url=" ".join(RELEASES[release].url for release in releases),
        queried_at=min(data.retrieved_at for data, _ in loaded),
        cached=all(cached for _, cached in loaded),
        limits=(
            f"At most {constants.MAX_SERIES} series and "
            f"{constants.MAX_OBSERVATIONS:,} values per call."
        ),
        licence=constants.LICENCE,
    )


async def read_whole(name: str) -> tuple[dict[str, Series], Provenance]:
    """One series from its first value, and the others of its release."""
    [name], _, _ = resolve_request([name], None, None)
    release = release_of(name)
    data, cached = await _load(release)
    if name not in data.series:
        raise NotFound(
            f"{name} is not in the {release} release. Find names with "
            "frb_search_series."
        )
    return data.series, _provenance([release], [(data, cached)])


async def get_series(
    series_names: list[str],
    start_year: int | None = None,
    end_year: int | None = None,
    latest: int | None = None,
) -> DataResult:
    names, start, end = resolve_request(series_names, start_year, end_year, latest)
    releases = list(dict.fromkeys(release_of(name) for name in names))
    files = await together([partial(_load, release) for release in releases])
    loaded = dict(zip(releases, files, strict=True))

    result, warnings = [], []
    for name in names:
        release = release_of(name)
        data = loaded[release][0]
        series = data.series.get(name)
        if series is None:
            warnings.append(f"{name} is not in the {release} release.")
            continue
        asked = {p: v for p, v in series.values.items() if start <= int(p[:4]) <= end}
        observations = [
            Observation(period=period, value=value)
            for period, value in reversed(asked.items())
            if value is not None
        ][:latest]
        info = _info(series)
        if not observations:
            warnings.append(
                f"{name} has no value from {start} to {end}. It runs from "
                f"{info.first_period} to {info.last_period}."
            )
            continue
        if series.periods[-1] in asked and asked[series.periods[-1]] is None:
            warnings.append(
                f"The newest value of {name} is for {info.last_period}. The Board has "
                f"published none since, in a file that runs to {series.periods[-1]}."
            )
        gaps = sum(value is None for value in asked.values())
        if gaps and latest is None:
            warnings.append(
                f"The Board publishes no value of {name} for {gaps} of the "
                f"{len(asked)} periods asked for; they are left out."
            )
        result.append(
            SeriesData(
                **info.model_dump(),
                observations=observations,
                citation=_citation(series, release, data),
            )
        )
    if not result:
        raise NotFound(" ".join(warnings) + " Find names with frb_search_series.")
    warnings += static_warnings(names)
    total = sum(len(s.observations) for s in result)
    if total > constants.MAX_OBSERVATIONS:
        raise InvalidInput(
            f"That is {total:,} values, over the limit of "
            f"{constants.MAX_OBSERVATIONS:,}. Ask for fewer years or series, or "
            "for only the latest values of each."
        )
    return DataResult(
        series=result,
        warnings=warnings,
        provenance=_provenance(releases, list(loaded.values())),
    )
