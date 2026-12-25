# Working on UnitedStats

For people and AI agents who change this repository. The [README](README.md) says what the server does and holds the steps for [adding an agency](README.md#adding-an-agency).

## Where things are

| Folder | What it holds |
|---|---|
| `unitedstats/<agency>/` | One folder per agency |
| `unitedstats/core/` | What every agency uses: HTTP calls, cache, errors, provenance |
| `unitedstats/docs/` | The agencies' definitions and methods, searchable |
| `unitedstats/hosting/` | The web server: settings, token, limits. Local use needs none of it |
| `unitedstats/planner/`, `answer_check/`, `calc/`, `reproduce/`, `export/`, `archive/` | Tools that work across agencies |
| `benchmark/` | Questions with known answers |
| `scripts/` | Checks against the real agencies, run by the "Live" workflows |

## Rules

- **Download only with `core/http.py`.** It retries, sends equal requests once, pauses a site that keeps failing, and refuses a file too large for memory. A bare `httpx` call has none of this. Run downloads that do not depend on each other with `together` in `core/shared.py`, which keeps them to four at once.
- **Keep data only with `core/cache.py`.** Its limit bounds the server's memory. `cache.load` downloads and parses once for everyone who asks meanwhile, and `cache.until_release` drops a figure when the agency publishes the next. Do not change a value you got from it: other callers hold the same object.
- **Parse large files with `asyncio.to_thread`.** Otherwise everyone waits while one file is read.
- **Return a typed model, with `Provenance` and a citation when it has figures.** Raise the errors in `core/errors.py`; never return an error as a result.
- **Never put a key or an address that holds one in an error or a log.**
- **Every tool only reads.** Mark it `readOnlyHint`. The web server runs all tools for strangers, so none may write files there or run code. `export_excel` is the one exception: it saves a file, in local use only and only in the folder the user chose.
- **Never loop over what a caller sent without a limit.** One long loop stops the server for everyone, and the time limit cannot end it. `core/arguments.py` limits text, lists and years for every tool. Loop over what the file has, not over the range asked for.
- **Refuse an answer that is too large; never cut it without saying so.** `core/size.py` refuses any answer over 100 KB. Give each tool an argument that narrows it.
- **Take field names from a real answer, not from documentation.** Tests with made-up answers repeat the mistakes of whoever wrote them. Add a script to `scripts/` and run it with a "Live" workflow, because some agencies block cloud machines.
- **Check the terms of use before adding a source,** and carry any notice the agency requires in `Provenance.notice`.
- **No API keys,** except the free one for BEA.

## Checks

```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy unitedstats && uv run pytest -n auto
```

CI also runs the tests on Windows, runs the R scripts that `reproduce_code` writes, and builds and calls the Docker image.

## Updates

Dependabot proposes new versions once a month. `pyproject.toml` allows FastMCP only up to the last version the tests passed on. The "Newest FastMCP" workflow tests past that limit every Monday. Raise the limit after it passes on the new version.
