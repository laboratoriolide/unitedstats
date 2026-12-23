# UnitedStats

**US official statistics, cited.**

UnitedStats is a project by Laboratorio LIDE, an Ecuadorian development research lab, to build a Model Context Protocol (MCP) server for US official statistics, building on ideas and core code from MapleStats.

## Status

Early development. The server covers the Bureau of Labor Statistics (BLS) and the Bureau of Economic Analysis (BEA) and runs locally; there is no hosted version yet. The release on PyPI is still a placeholder.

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
| `bea_search_tables` | Finds a national accounts table or a state table from plain words |
| `bea_list_lines` | Lists the numbered lines of a BEA table, with units |
| `bea_get_table` | Returns GDP, income, spending and PCE price figures for the nation |
| `bea_get_state_data` | Returns income, GDP, spending or price levels by state, ranked |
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

## BEA files

No key is needed. The server reads the files BEA publishes at <https://apps.bea.gov>: one file of values per frequency for the national accounts, and one zip per group of state tables. It downloads a file the first time a question needs it and keeps it in memory until 14:00 UTC, so BEA gets at most one request per file per day from each running server. With every file in use that takes about 150 MB of memory.

BEA's [robots.txt](https://apps.bea.gov/robots.txt) asks automated clients to stay off these addresses, although its open data page offers the files for download. Settle that with BEA before running a public server. For the same reason the "Live BEA check" workflow runs only by hand.

The files hold current figures only. BEA replaces them at each release.

## Adding an agency

Each agency is a folder like `unitedstats/bls/`: `client.py` fetches and checks, `schemas.py` defines the results, `tools.py` holds the tools and `scripts.py` writes the code for `reproduce_code`. Then:

1. Add the tools to `unitedstats/server.py`, with the everyday words for them in each docstring. `search_tools` matches on those words.
2. Add the script builders to `BUILDERS` in `unitedstats/reproduce/tools.py`.
3. Add its topics to `unitedstats/planner/topics.py` and remove them from `NOT_COVERED` there.

Every result carries a `Provenance` block and a citation. Errors are raised, never returned.

Checks: `uv run ruff check . && uv run ruff format --check . && uv run mypy unitedstats && uv run pytest`. The R scripts are tested only where R, dplyr, httr2 and jsonlite are installed.

## Independence

UnitedStats is an independent project developed by Daniel Sánchez at Laboratorio LIDE. It is not affiliated with or endorsed by any US government agency.
