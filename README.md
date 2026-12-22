# UnitedStats

**US official statistics, cited.**

UnitedStats is a project by Laboratorio LIDE, an Ecuadorian development research lab, to build a Model Context Protocol (MCP) server for US official statistics, building on ideas and core code from MapleStats.

## Status

Early development. The server covers the Bureau of Labor Statistics (BLS) only and runs locally; there is no hosted version yet. The release on PyPI is still a placeholder.

## Tools

| Tool | What it does |
|---|---|
| `bls_search_series` | Finds the series ID in a curated list of national headline indicators |
| `bls_get_series` | Returns observations for any BLS series ID, with a citation |
| `bls_get_latest` | Returns the most recent observation of each series |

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

## Independence

UnitedStats is an independent project developed by Daniel Sánchez at Laboratorio LIDE. It is not affiliated with or endorsed by any US government agency.
