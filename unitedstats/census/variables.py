"""What every Census survey asks and publishes, from the list its data API keeps.

Census opens this list to everyone, but asks for a key to read the figures behind it.
So these tools name the dataset and the variable, and only census_get_* return data.
"""

import json
import re
from collections import defaultdict
from typing import Any, NamedTuple

from unitedstats.census import constants, files
from unitedstats.census.schemas import (
    DatasetMatch,
    DatasetSearchResult,
    VariableMatch,
    VariableSearchResult,
)
from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.core.search import Index, words

MAX_DATASETS = 10
MAX_VARIABLES = 15
MAX_CODES = 25
DATASET = re.compile(r"[a-z0-9_]+(/[a-z0-9_]+)*")
# Fields of the API's own language, which are not data.
API_WORDS = frozenset({"for", "in", "ucgid"})
KEY_NOTE = (
    "Census asks for a free key to read the figures of these variables, and this "
    "server has none. Give the figures only with a census_get_ tool, or say that "
    "they come from the address in api_url with the person's own key."
)
MICRODATA_NOTE = (
    "This dataset has one record per person or household, not totals. An estimate "
    "from it needs the survey weight in `weight`, and is the person's own "
    "calculation, not a Census figure."
)


class Family(NamedTuple):
    """One dataset in all its years."""

    dataset: str
    title: str
    description: str
    microdata: bool
    # Year -> address. A time series has no year, and is under None.
    addresses: dict[int | None, str]


class Variable(NamedTuple):
    name: str
    label: str
    concept: str | None
    group: str | None
    weight: str | None
    codes: dict[str, str]


class Catalogue(NamedTuple):
    families: list[Family]
    ranking: Index


class VariableList(NamedTuple):
    variables: list[Variable]
    ranking: Index


def _address(entry: dict[str, Any]) -> str:
    link: str = entry["c_variablesLink"]
    # The list can still write http.
    return link.removesuffix("/variables.json").replace("http://", "https://", 1)


def _without_year(title: str) -> str:
    return " ".join(re.sub(r"\b(19|20)\d\d\b", " ", title).split())


def parse_catalogue(content: bytes) -> Catalogue:
    by_path: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for entry in json.loads(content)["dataset"]:
        by_path["/".join(entry["c_dataset"])].append(entry)
    families = []
    for path, entries in by_path.items():
        entries.sort(key=lambda e: int(e.get("c_vintage") or 0))
        newest = entries[-1]
        families.append(
            Family(
                path,
                _without_year(newest["title"]),
                " ".join((newest.get("description") or "").split()),
                bool(newest.get("c_isMicrodata")),
                {
                    int(e["c_vintage"]) if e.get("c_vintage") else None: _address(e)
                    for e in entries
                },
            )
        )
    if not families:
        raise ValueError("no datasets")
    # The title counts double: descriptions repeat the same words about the survey.
    texts = [f"{f.dataset} {f.title} {f.title} {f.description}" for f in families]
    return Catalogue(families, Index(texts))


def parse_variables(content: bytes) -> VariableList:
    variables = []
    for name, entry in json.loads(content)["variables"].items():
        if name in API_WORDS:
            continue
        codes = (entry.get("values") or {}).get("item") or {}
        group = entry.get("group")
        variables.append(
            Variable(
                name,
                " > ".join(p.strip(" :") for p in entry["label"].split("!!") if p),
                entry.get("concept"),
                None if group == "N/A" else group,
                entry.get("suggested-weight"),
                {str(code): str(text) for code, text in codes.items()},
            )
        )
    if not variables:
        raise ValueError("no variables")
    # Each word once: labels repeat those of the headings above them, which would put
    # "Nonfamily households > Nonfamily households" first for "household".
    texts = [
        " ".join(dict.fromkeys(words(f"{v.name} {v.label} {v.concept or ''}")))
        for v in variables
    ]
    return VariableList(variables, Index(texts))


async def _catalogue() -> files.Loaded[Catalogue]:
    return await files.load(constants.API_CATALOGUE, parse_catalogue)


def _years(family: Family) -> list[int]:
    return sorted(year for year in family.addresses if year is not None)


async def search_datasets(query: str, year: int | None) -> DatasetSearchResult:
    loaded = await _catalogue()
    families, ranking = loaded.value
    found = [families[i] for i in ranking.best(query, len(families))]
    if year is not None:
        found = [f for f in found if year in f.addresses or None in f.addresses]
    return DatasetSearchResult(
        query=query,
        matches=[
            DatasetMatch(
                dataset=f.dataset,
                title=f.title,
                description=f.description[:400],
                years=_years(f),
                microdata=f.microdata,
            )
            for f in found[:MAX_DATASETS]
        ],
        provenance=loaded.provenance("census-api-datasets"),
    )


async def search_variables(
    query: str, dataset: str, year: int | None
) -> VariableSearchResult:
    path = dataset.strip().strip("/").lower()
    if not DATASET.fullmatch(path):
        raise InvalidInput(
            f"Not a dataset: {dataset!r}. Take it from census_search_datasets, such as "
            "acs/acs1/subject."
        )
    families = (await _catalogue()).value.families
    family = next((f for f in families if f.dataset == path), None)
    if family is None:
        raise NotFound(
            f"Census has no dataset {path!r}. Find it with census_search_datasets."
        )
    years = _years(family)
    if None in family.addresses:
        year = None
    elif year is None:
        year = years[-1]
    elif year not in years:
        raise NotFound(
            f"{path} has no {year}. Its years: {', '.join(map(str, years))}."
        )
    address = family.addresses[year]
    loaded = await files.load(f"{address}/variables.json", parse_variables)
    variables, ranking = loaded.value
    named = [v for v in variables if v.name.lower() == query.strip().lower()]
    chosen = named or [variables[i] for i in ranking.best(query, MAX_VARIABLES)]
    when = f"{year} " if year else ""
    return VariableSearchResult(
        dataset=path,
        title=family.title,
        year=year,
        matches=[
            VariableMatch(
                name=v.name,
                label=v.label,
                concept=v.concept,
                group=v.group,
                weight=v.weight,
                codes=dict(list(v.codes.items())[:MAX_CODES]) or None,
                codes_left_out=max(0, len(v.codes) - MAX_CODES),
            )
            for v in chosen
        ],
        api_url=address,
        citation=f"U.S. Census Bureau, {when}{family.title}, {address}/variables.html.",
        warnings=[KEY_NOTE, *([MICRODATA_NOTE] if family.microdata else [])],
        provenance=loaded.provenance("census-api-variables"),
    )
