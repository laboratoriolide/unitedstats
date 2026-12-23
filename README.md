# UnitedStats

**US official statistics, cited.**

UnitedStats is a project by Laboratorio LIDE, an Ecuadorian development research lab, to build a Model Context Protocol (MCP) server for US official statistics, building on ideas and core code from MapleStats.

## Status

Early development. The server covers the Bureau of Labor Statistics (BLS) and the reference rates of the New York Fed, and runs locally; there is no hosted version yet. The release on PyPI is still a placeholder.

## Tools

A client sees three tools. The rest are found with `search_tools` and run with `call_tool`, so the list stays short as agencies are added.

| Tool | What it does |
|---|---|
| `plan_query` | Names the calls that answer a question, the mistakes to avoid, and what this server cannot answer yet |
| `search_tools` | Finds a tool from a plain description |
| `call_tool` | Runs a tool |

| Run with `call_tool` | What it does |
|---|---|
| `bls_search_series` | Finds the series ID in a curated list of national headline indicators |
| `bls_get_series` | Returns observations for any BLS series ID, with a citation |
| `bls_get_latest` | Returns the most recent observation of each series |
| `nyfed_get_rates` | Returns the effective federal funds rate with its target range, SOFR and related overnight rates, by day |
| `nyfed_get_target_changes` | Lists every change in the federal funds target since July 2000 |
| `us_list_archive` | Lists the files kept with their past versions, and since when |
| `us_get_vintage` | Returns a figure as it was published on a past date, or every version kept |
| `reproduce_code` | Writes a Python or R script that fetches the same data from the agency, with no key |

## Run it

```bash
uv run unitedstats-mcp
```

To add it to Claude Code from a clone of this repository:

```bash
claude mcp add unitedstats -- uv run --directory /path/to/unitedstats-mcp unitedstats-mcp
```

## BLS limits

Without a key the BLS API allows 25 queries a day. A free key from <https://data.bls.gov/registrationEngine/> raises that to 500; set it as `BLS_API_KEY`. Results are cached for six hours.

BLS.gov cannot vouch for the data or analyses derived from these data after the data have been retrieved from BLS.gov.

## New York Fed rates

The rates come from the [Markets Data API](https://markets.newyorkfed.org/static/docs/markets-api.html), which needs no key. The federal funds rate starts in July 2000, the overnight bank funding rate in March 2016, SOFR and the other repo rates in April 2018, and the SOFR averages and index in March 2020. The New York Fed only revises a rate on the day it publishes it, so the archive below does not keep them.

Its [Terms of Use](https://www.newyorkfed.org/privacy/termsofuse) allow redistribution with a notice and a copyright line. Every result carries both; keep them if you publish the data.

UnitedStats is not affiliated with the New York Fed. The New York Fed does not sanction, endorse, or recommend any products or services offered by UnitedStats.

SOFR and BGCR are calculated with data licensed to the New York Fed by DTCC Solutions LLC. DTCC Solutions, its affiliates and the third parties it obtained data from have no liability for the content of this material.

## Past versions of figures

Agencies replace old figures when they revise them. The `Archive` workflow downloads the files listed in `unitedstats/archive/files.py` twice a day and keeps a dated copy of each one that changed. The copies are attached to one GitHub release per year (`archive-2026`), and the index is `index.json` on the `archive` branch. The server reads both with no account.

- The archive starts with its first copy. It cannot answer for earlier dates, and `us_get_vintage` says so.
- BLS blocks automated downloads of its files from cloud machines, so the BLS copy is the API's reply for the headline series, with ten years of data.
- If a file fails to download or its layout changes, the workflow run fails. The other files are still kept.

To keep copies in your own folder, run `uv run python -m unitedstats.archive.collect FOLDER` and set `UNITEDSTATS_ARCHIVE_DIR` to that folder.

## Adding an agency

Each agency is a folder like `unitedstats/bls/`: `client.py` fetches and checks, `schemas.py` defines the results, `tools.py` holds the tools and `scripts.py` writes the code for `reproduce_code`. Then:

1. Add the tools to `unitedstats/server.py`, with the everyday words for them in each docstring. `search_tools` matches on those words.
2. Add the script builders to `BUILDERS` in `unitedstats/reproduce/tools.py`.
3. Add its topics to `unitedstats/planner/topics.py` and remove them from `NOT_COVERED` there.
4. If it publishes files that get revised, describe them in an `archive.py` like `unitedstats/bls/archive.py` and add them to `unitedstats/archive/files.py`.

Every result carries a `Provenance` block and a citation. Errors are raised, never returned.

Checks: `uv run ruff check . && uv run ruff format --check . && uv run mypy unitedstats && uv run pytest`. The R scripts are tested only where R, dplyr, httr2 and jsonlite are installed.

## Independence

UnitedStats is an independent project developed by Daniel Sánchez at Laboratorio LIDE. It is not affiliated with or endorsed by any US government agency.
