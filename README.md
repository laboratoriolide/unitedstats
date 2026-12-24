# UnitedStats

**US official statistics, cited.**

UnitedStats is a project by Laboratorio LIDE, an Ecuadorian development research lab, to build a Model Context Protocol (MCP) server for US official statistics, building on ideas and core code from MapleStats.

## Status

Early development. The server covers the Bureau of Labor Statistics (BLS) and births and deaths from the CDC, and runs locally; there is no hosted version yet. The release on PyPI is still a placeholder.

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
| `cdc_get_birth_rates` | Returns national birth and fertility rates by month |
| `cdc_get_death_rates` | Returns national death rates by cause and month |
| `cdc_get_infant_maternal_mortality` | Returns infant or maternal mortality rates |
| `cdc_get_birth_death_counts` | Returns the number of births, deaths or infant deaths, by month and state |
| `cdc_get_deaths` | Returns the number of deaths by month or year, for the nation and each state |
| `cdc_get_state_death_rates` | Returns death rates by state, cause and quarter |
| `cdc_get_leading_causes` | Returns final yearly deaths for the ten leading causes, by state |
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

## CDC data

The CDC tools read [data.cdc.gov](https://data.cdc.gov/), the open data site of the Centers for Disease Control and Prevention, which needs no key. The figures come from its National Center for Health Statistics. Results are cached for six hours.

| Data | Places | Period (checked 2026-12-24) | Status |
|---|---|---|---|
| [Birth, death, infant and maternal mortality rates](https://data.cdc.gov/d/uy5v-d493) | Nation | Since January 2019. Births to October 2026, deaths to August 2026 | Provisional |
| [Number of deaths](https://data.cdc.gov/d/r8kw-7aab) | Nation and states | Since January 2020, updated weekly | Provisional |
| [Number of births, deaths and infant deaths](https://data.cdc.gov/d/hmz2-vwda) | Nation and states | January 2023 to June 2024 | Provisional |
| [Death rates by cause](https://data.cdc.gov/d/489q-934x) | Nation and states | 2023 to the third quarter of 2025. CDC no longer updates it | Provisional |
| [Leading causes of death](https://data.cdc.gov/d/bi63-dtpu) | Nation and states | 1999 to 2017 | Final |

The data are in the public domain. They are available free of charge at data.cdc.gov, and their use here does not imply endorsement by CDC, HHS or the United States Government.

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
