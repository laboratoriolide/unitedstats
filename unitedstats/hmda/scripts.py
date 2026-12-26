"""Python and R scripts for the HMDA tool.

The API's site refuses the short name that this project's other scripts send (HTTP 403,
tried on 2026-12-25) and answers the server's own, which says what the project is and
links to it. These scripts send that one. Places pass the client's checks, so nothing a
caller types becomes code.
"""

import json
import re
from datetime import UTC, datetime

from pydantic import ConfigDict, validate_call

from unitedstats.core.http import USER_AGENT
from unitedstats.hmda import client
from unitedstats.hmda.constants import ACTIONS, GROUPS, LICENCE, PAGE, Group
from unitedstats.reproduce.schemas import ReproductionCode, Script

HEADER = """\
# Applications for home loans, loans made and denial rates (HMDA)
# Written by UnitedStats (hmda_get_home_loans) on {today}
# Source: FFIEC and Consumer Financial Protection Bureau, HMDA Data Browser API (no key)
# {page}
# Output: `data`, and the raw replies in data/raw/
"""

PYTHON = """\
{header}
# 0. Setup ----

import json
import urllib.request
from pathlib import Path

import polars as pl

FILES = [
    # place, year, file, address
{files}
]
# How the API writes each {what}, and its name.
GROUPS = {groups}

# 1. Fetch, keeping the raw replies ----

raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)
for _, _, file, url in FILES:
    request = urllib.request.Request(url, headers={{"User-Agent": "{agent}"}})
    with urllib.request.urlopen(request, timeout=120) as response:
        (raw_dir / file).write_bytes(response.read())

rows = [
    {{
        "place": place,
        "year": year,
        "group": GROUPS[row.get("{field}", "")],
        "action": row["actions_taken"],
        "count": int(row["count"]),
        "amount": float(row["sum"]),
    }}
    for place, year, file, _ in FILES
    for row in json.loads((raw_dir / file).read_text(encoding="utf-8"))["aggregations"]
]

# 2. Prepare ----


def count(action):
    return pl.col("count").filter(pl.col("action") == action).sum()


data = (
    pl.DataFrame(rows)
    .group_by("place", "year", "group")
    .agg(
        applications=pl.col("count").sum(),
{counts}
        originated_amount=pl.col("amount").filter(pl.col("action") == "1").sum(),
    )
    # An area the API does not have that year gets zeros in every line.
    .filter(pl.col("applications").sum().over("place", "year") > 0)
    .with_columns(
        decided=pl.col("originated") + pl.col("approved_not_accepted") + pl.col("denied")
    )
    # Withdrawn and incomplete applications had no decision.
    .with_columns(
        denial_rate=pl.when(pl.col("decided") > 0).then(
            100 * pl.col("denied") / pl.col("decided")
        )
    )
    .drop("decided")
    .sort("place", "year", "group", descending=[False, True, False])
)
print(data)
"""

R = """\
{header}
# 0. Setup ----

library(dplyr)
library(httr2)
library(jsonlite)

files <- tribble(
  ~place, ~year, ~file, ~url,
{files}
)
# How the API writes each {what}, and its name.
groups <- c({groups})

# 1. Fetch, keeping the raw replies ----

dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)
fetch_reply <- function(i) {{
  path <- file.path("data/raw", files$file[i])
  request(files$url[i]) |>
    req_user_agent("{agent}") |>
    req_perform(path = path)
  reply <- fromJSON(path)$aggregations
  tibble(
    place = files$place[i],
    year = files$year[i],
    group = {r_group},
    action = reply$actions_taken,
    count = reply$count,
    amount = reply$sum
  )
}}
rows <- bind_rows(lapply(seq_len(nrow(files)), fetch_reply))

# 2. Prepare ----

data <- rows |>
  summarise(
    applications = sum(count),
{counts}
    originated_amount = sum(amount[action == "1"]),
    .by = c(place, year, group)
  ) |>
  # An area the API does not have that year gets zeros in every line.
  filter(sum(applications) > 0, .by = c(place, year)) |>
  # Withdrawn and incomplete applications had no decision.
  mutate(
    decided = originated + approved_not_accepted + denied,
    denial_rate = if_else(decided > 0, 100 * denied / decided, NA)
  ) |>
  select(-decided) |>
  arrange(place, desc(year), group)
print(data)
"""


def file_name(request: client.Request) -> str:
    """'harris-county-texas-2024-race.json'."""
    place = re.sub(r"[^a-z0-9]+", "-", request.place.name.lower()).strip("-")
    group = f"-{request.by.replace('_', '-')}" if request.by else ""
    return f"{place}-{request.year}{group}.json"


@validate_call(config=ConfigDict(extra="forbid"))
def home_loans_scripts(
    places: list[str] | None = None,
    by: Group | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
) -> ReproductionCode:
    requests = client.resolve(places, by, start_year, end_year)
    field, groups = GROUPS[by] if by else ("", {"": "All"})
    header = HEADER.format(today=f"{datetime.now(UTC):%Y-%m-%d}", page=PAGE)
    # json.dumps writes strings that are valid in Python and R.
    files = [
        ", ".join(map(json.dumps, (r.place.name, r.year, file_name(r), r.url)))
        for r in requests
    ]
    r_groups = ", ".join(f"`{k}` = {json.dumps(v)}" for k, v in groups.items())
    python = PYTHON.format(
        header=header,
        agent=USER_AGENT,
        files="\n".join(f"    ({line})," for line in files),
        what=by.replace("_", " ") if by else "group",
        groups=json.dumps(groups),
        field=field,
        counts="\n".join(f'        {n}=count("{a}"),' for a, n in ACTIONS.items()),
    )
    r = R.format(
        header=header,
        agent=USER_AGENT,
        files=",\n".join(f"  {line}" for line in files),
        what=by.replace("_", " ") if by else "group",
        groups=r_groups if by else '"All"',
        r_group=f"unname(groups[reply${field}])" if by else "groups",
        counts="\n".join(
            f'    {n} = sum(count[action == "{a}"]),' for a, n in ACTIONS.items()
        ),
    )
    return ReproductionCode(
        tool="hmda_get_home_loans",
        source_url=requests[0].url,
        scripts=[
            Script(language="python", code=python, packages=["polars"]),
            Script(language="r", code=r, packages=["dplyr", "httr2", "jsonlite"]),
        ],
        notes=[
            f"Units: {client.UNITS}.",
            *client.notes(requests),
            f"Licence: {LICENCE}",
            "The rows are in alphabetical order. Without `by`, the group is 'All'.",
        ],
    )
