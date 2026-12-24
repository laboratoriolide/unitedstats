# UnitedStats

**US official statistics, cited.**

UnitedStats is a project by Laboratorio LIDE, an Ecuadorian development research lab, to build a Model Context Protocol (MCP) server for US official statistics, building on ideas and core code from MapleStats.

## Status

Early development. The server covers the Bureau of Labor Statistics (BLS) and two releases of the Federal Reserve Board, industrial production (G.17) and consumer credit (G.19), and runs locally; there is no hosted version yet. The release on PyPI is still a placeholder.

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
| `frb_search_series` | Finds a Federal Reserve Board series on industrial production, capacity utilization or consumer credit |
| `frb_get_series` | Returns observations for those series, with a citation |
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

## Federal Reserve Board releases

`frb_search_series` and `frb_get_series` read the XML file the Board publishes with each release, with no key. The Board is retiring its [Data Download Program](https://www.federalreserve.gov/feeds/g19.html) on July 1, 2027 and names these files as a replacement, so UnitedStats does not use that program.

- The first call for G.17 downloads about 9 MB. Results are cached for six hours.
- The discontinued G.17 series on electric power use are left out.
- The Board's information is in the [public domain](https://www.federalreserve.gov/disclaimer.htm) and it asks to be cited as the source.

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

Checks: `uv run ruff check . && uv run ruff format --check . && uv run mypy unitedstats && uv run pytest`. The R scripts are tested only where R, dplyr, httr2, jsonlite and xml2 are installed.

## Independence

UnitedStats is an independent project developed by Daniel Sánchez at Laboratorio LIDE. It is not affiliated with or endorsed by any US government agency.
