"""Downloads a release, finds series in it and cites them."""

import asyncio
import re
from datetime import UTC, datetime
from typing import NamedTuple

from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.core.http import get_file
from unitedstats.core.models import Provenance
from unitedstats.frb import constants
from unitedstats.frb.constants import G17_MEASURES, HEADLINES, RELEASES, ReleaseId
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


class Loaded(NamedTuple):
    series: dict[str, Series]
    retrieved_at: datetime
    last_modified: datetime | None


def release_of(name: str) -> ReleaseId:
    return "G17" if name.split(".")[0] in G17_MEASURES else "G19"


def resolve_request(
    series_names: list[str], start_year: int | None, end_year: int | None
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
    start = start_year or end - constants.DEFAULT_YEARS + 1
    if start > end:
        raise InvalidInput("start_year is after end_year.")
    return names, start, end


async def _load(release: ReleaseId) -> tuple[Loaded, bool]:
    url = RELEASES[release].url
    hit: Loaded | None = cache.get(url)
    if hit is not None:
        return hit, True
    download = await get_file(url)
    # Parsing takes seconds; keep the server free meanwhile.
    series = await asyncio.to_thread(parse, download.content)
    loaded = Loaded(series, download.retrieved_at, download.last_modified)
    cache.put(url, loaded, constants.CACHE_SECONDS)
    return loaded, False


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
    (g17, _), (g19, _) = await asyncio.gather(_load("G17"), _load("G19"))
    every = g17.series | g19.series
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
            "and .A in their place gives years. An empty query lists the headlines."
        ),
    )


async def get_series(
    series_names: list[str], start_year: int | None = None, end_year: int | None = None
) -> DataResult:
    names, start, end = resolve_request(series_names, start_year, end_year)
    releases = list(dict.fromkeys(release_of(name) for name in names))
    loaded = dict(
        zip(releases, await asyncio.gather(*map(_load, releases)), strict=True)
    )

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
        ]
        info = _info(series)
        if not observations:
            warnings.append(
                f"{name} has no value from {start} to {end}. It runs from "
                f"{info.first_period} to {info.last_period}."
            )
            continue
        if gaps := len(asked) - len(observations):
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
    total = sum(len(s.observations) for s in result)
    if total > constants.MAX_OBSERVATIONS:
        raise InvalidInput(
            f"That is {total:,} values, over the limit of "
            f"{constants.MAX_OBSERVATIONS:,}. Ask for fewer years or series."
        )
    return DataResult(
        series=result,
        warnings=[*warnings, REVISIONS],
        provenance=Provenance(
            source="federal-reserve-board-releases",
            url=" ".join(RELEASES[release].url for release in releases),
            queried_at=min(data.retrieved_at for data, _ in loaded.values()),
            cached=all(cached for _, cached in loaded.values()),
            limits=(
                f"At most {constants.MAX_SERIES} series and "
                f"{constants.MAX_OBSERVATIONS:,} values per call."
            ),
            licence=constants.LICENCE,
        ),
    )
