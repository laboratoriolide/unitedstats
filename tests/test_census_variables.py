import asyncio
import json
from datetime import UTC, datetime

import pytest

from unitedstats.census import files, variables
from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.core.http import Download

API = "http://api.census.gov/data"


def dataset(path, year, title, **more):
    address = f"{API}/{year}/{path}" if year else f"{API}/{path}"
    return {
        "c_dataset": path.split("/"),
        "c_variablesLink": f"{address}/variables.json",
        "title": title,
        "description": "A survey.",
        **({"c_vintage": year} if year else {}),
        **more,
    }


ANSWERS = {
    "data.json": {
        "dataset": [
            dataset("cps/voting/nov", y, f"Nov {y} CPS: Voting", c_isMicrodata=True)
            for y in (2022, 2024)
        ]
        + [dataset("timeseries/intltrade/exports/hs", None, "Exports by product")]
    },
    "2024/cps/voting/nov/variables.json": {
        "variables": {
            "for": {"label": "Census API FIPS 'for' clause"},
            "PES1": {
                "label": "Voting-did you vote in the election",
                "suggested-weight": "PWSSWGT",
                "values": {"item": {"1": "Yes", "2": "No"}},
            },
            "PRTAGE": {"label": "Demographics - age", "group": "N/A"},
        }
    },
    "exports/hs/variables.json": {
        "variables": {
            "ALL_VAL_MO": {"label": "Total Value!!Month:", "concept": "Measures"}
        }
    },
}


@pytest.fixture(autouse=True)
def census(monkeypatch):
    asked = []

    async def get_file(url):
        asked.append(url)
        content = next(v for k, v in ANSWERS.items() if url.endswith(k))
        return Download(json.dumps(content).encode(), datetime.now(UTC))

    monkeypatch.setattr(files, "get_file", get_file)
    cache.clear()
    yield asked
    cache.clear()


def search(*arguments):
    return asyncio.run(variables.search_variables(*arguments))


def test_dataset_is_listed_once_with_its_years():
    result = asyncio.run(variables.search_datasets("voting", None))
    assert [(m.dataset, m.years) for m in result.matches] == [
        ("cps/voting/nov", [2022, 2024])
    ]
    assert "2024" not in result.matches[0].title
    assert not asyncio.run(variables.search_datasets("voting", 1999)).matches


def test_variable_with_its_codes_and_weight(census):
    result = search("did they vote", "cps/voting/nov", None)
    best = result.matches[0]
    assert (result.year, best.name, best.weight) == (2024, "PES1", "PWSSWGT")
    assert best.codes == {"1": "Yes", "2": "No"}
    assert len(result.warnings) == 2
    # Census lists its addresses with http.
    assert all(url.startswith("https://") for url in census)


def test_time_series_has_no_year():
    result = search("value", "timeseries/intltrade/exports/hs", 2024)
    assert result.year is None
    assert result.matches[0].label == "Total Value > Month"


def test_exact_name_returns_only_that_variable():
    matches = search("prtage", "cps/voting/nov", 2024).matches
    assert [(m.name, m.group) for m in matches] == [("PRTAGE", None)]


def test_wrong_dataset_or_year():
    with pytest.raises(InvalidInput):
        search("x", "../secret?key=1", None)
    with pytest.raises(NotFound, match="census_search_datasets"):
        search("x", "cps/none", None)
    with pytest.raises(NotFound, match="2022, 2024"):
        search("x", "cps/voting/nov", 2023)


def test_repeated_headings_do_not_win():
    labels = {
        "A": "Median income!!NONFAMILY HOUSEHOLDS!!Nonfamily households",
        "B": "Households!!Median income",
    }
    content = json.dumps({"variables": {k: {"label": v} for k, v in labels.items()}})
    found = variables.parse_variables(content.encode())
    assert found.ranking.best("median household income", 1) == [1]
