"""Python and R scripts for the HMDA tool.

The API's site answers this server's client and refuses the name the scripts of this
project go by (HTTP 403, tried on 2026-12-25). The scripts do not go by another one: they
read the replies a person saves from a browser. Places pass the client's checks, so
nothing a caller types becomes code.
"""

import json
import re
from datetime import UTC, datetime

from pydantic import ConfigDict, validate_call

from unitedstats.hmda import client
from unitedstats.hmda.constants import ACTIONS, GROUPS, LICENCE, PAGE, Group
from unitedstats.reproduce.schemas import ReproductionCode, Script

HEADER = """\
# Applications for home loans, loans made and denial rates (HMDA)
# Written by UnitedStats (hmda_get_home_loans) on {today}
# Source: FFIEC and Consumer Financial Protection Bureau, HMDA Data Browser API (no key)
# {page}
# Output: `data`, from the replies that you save in data/raw/
"""

PYTHON = """\
{header}
# 0. Setup ----

import json
from pathlib import Path

import polars as pl

# Open each address in a browser and save the page in data/raw/ under this name.
FILES = [
    # place, year, file, address
{files}
]
# How the API writes each {what}, and its name.
GROUPS = {groups}

raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)
missing = [f"{{url}}\\n  as {{raw_dir / file}}" for _, _, file, url in FILES
           if not (raw_dir / file).exists()]
if missing:
    raise SystemExit("Save these pages from a browser first:\\n" + "\\n".join(missing))

# 1. Read the saved replies ----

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
library(jsonlite)

# Open each address in a browser and save the page in data/raw/ under this name.
files <- tribble(
  ~place, ~year, ~file, ~url,
{files}
)
# How the API writes each {what}, and its name.
groups <- c({groups})

dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)
files$path <- file.path("data/raw", files$file)
missing <- files[!file.exists(files$path), ]
if (nrow(missing) > 0) {{
  stop(
    "Save these pages from a browser first:\\n",
    paste0(missing$url, "\\n  as ", missing$path, collapse = "\\n")
  )
}}

# 1. Read the saved replies ----

read_reply <- function(i) {{
  reply <- fromJSON(files$path[i])$aggregations
  tibble(
    place = files$place[i],
    year = files$year[i],
    group = {r_group},
    action = reply$actions_taken,
    count = reply$count,
    amount = reply$sum
  )
}}
rows <- bind_rows(lapply(seq_len(nrow(files)), read_reply))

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
        files="\n".join(f"    ({line})," for line in files),
        what=by.replace("_", " ") if by else "group",
        groups=json.dumps(groups),
        field=field,
        counts="\n".join(f'        {n}=count("{a}"),' for a, n in ACTIONS.items()),
    )
    r = R.format(
        header=header,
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
            Script(language="r", code=r, packages=["dplyr", "jsonlite"]),
        ],
        notes=[
            f"Units: {client.UNITS}.",
            (
                "Save the pages first: the agency's site refuses requests from these "
                "scripts, so they read the files you save from a browser. Run without "
                "them, a script lists what to save."
            ),
            *client.notes(requests),
            f"Licence: {LICENCE}",
            "The rows are in alphabetical order. Without `by`, the group is 'All'.",
        ],
    )
