"""Python and R scripts for the FEMA tools.

Each script downloads the tool's two datasets and repeats its joins, filters and sums.
Names go through json.dumps, whose strings are valid in Python and R.
"""

import json
from collections.abc import Sequence
from datetime import UTC, datetime

from pydantic import ConfigDict, validate_call

from unitedstats.core.errors import InvalidInput
from unitedstats.fema.client import (
    UNITS,
    OrderBy,
    check_limit,
    check_years,
    params,
    static_warnings,
    storm_name,
    storm_pattern,
)
from unitedstats.fema.constants import (
    COVID,
    DECLARATIONS,
    SUMMARIES,
    Dataset,
    DeclarationType,
    GroupBy,
)
from unitedstats.reproduce.schemas import ReproductionCode, Script

STRICT = ConfigDict(extra="forbid")

PYTHON = """\
{header}
# 0. Setup ----

import json
import urllib.request
from pathlib import Path

import polars as pl

DECLARATIONS = "{declarations}"
SUMMARIES = "{summaries}"

raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)


# 1. Fetch, keeping the raw replies ----

def fetch(url, name):
    request = urllib.request.Request(url, headers={{"User-Agent": "unitedstats-script"}})
    with urllib.request.urlopen(request, timeout=120) as response:
        raw = response.read()
    (raw_dir / f"{{name}}.json").write_bytes(raw)
    payload = json.loads(raw)
    rows = payload[name]
    if len(rows) != int(payload["metadata"]["count"]):
        raise ValueError(f"FEMA returned an incomplete {{name}} dataset")
    return pl.DataFrame(rows, infer_schema_length=None)


declarations = fetch(DECLARATIONS, "FemaWebDisasterDeclarations")
summaries = fetch(SUMMARIES, "FemaWebDisasterSummaries")

# 2. Prepare: one row per disaster ----

types = {{
    "Major Disaster": "major_disaster",
    "Emergency": "emergency",
    "Fire Management": "fire",
    "Fire Suppression": "fire",
}}
aid = ["individual_assistance", "public_assistance", "hazard_mitigation"]


def add_up(column):
    # Null, not 0, where FEMA gives no amount at all.
    return pl.when(pl.col(column).count() > 0).then(pl.col(column).sum().round(2))


data = (
    declarations.join(summaries, on="disasterNumber", how="left")
    .select(
        disaster_number="disasterNumber",
        name=pl.col("disasterName").str.strip_chars(),
        declaration_type=pl.col("declarationType").str.strip_chars().replace_strict(types),
        declared=pl.col("declarationDate").str.head(10),
        state_code=pl.col("stateCode").str.strip_chars(),
        state=pl.col("stateName").str.strip_chars(),
        incident_type=pl.col("incidentType").str.strip_chars(),
        people_approved=pl.col("totalNumberIaApproved").cast(pl.Int64),
        individual_assistance=pl.col("totalAmountIhpApproved").cast(pl.Float64),
        public_assistance=pl.col("totalObligatedAmountPa").cast(pl.Float64),
        hazard_mitigation=pl.col("totalObligatedAmountHmgp").cast(pl.Float64),
    )
    .with_columns(
        year=pl.col("declared").str.head(4).cast(pl.Int64),
        total_assistance=pl.when(pl.any_horizontal(pl.col(aid).is_not_null()))
        .then(pl.sum_horizontal(aid).round(2)),
    )
)
{prepare}
print(data)
"""

R = """\
{header}
# 0. Setup ----

library(dplyr)
library(httr2)
library(jsonlite)

declarations_url <- "{declarations}"
summaries_url <- "{summaries}"
dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)

# 1. Fetch, keeping the raw replies ----

fetch <- function(url, name) {{
  path <- file.path("data/raw", paste0(name, ".json"))
  request(url) |>
    req_user_agent("unitedstats-script") |>
    req_perform(path = path)
  payload <- fromJSON(path)
  if (nrow(payload[[name]]) != as.integer(payload$metadata$count)) {{
    stop(paste("FEMA returned an incomplete", name, "dataset"))
  }}
  as_tibble(payload[[name]])
}}

declarations <- fetch(declarations_url, "FemaWebDisasterDeclarations")
summaries <- fetch(summaries_url, "FemaWebDisasterSummaries")

# 2. Prepare: one row per disaster ----

types <- c(
  "Major Disaster" = "major_disaster",
  "Emergency" = "emergency",
  "Fire Management" = "fire",
  "Fire Suppression" = "fire"
)

# NA, not 0, where FEMA gives no amount at all.
add_up <- function(x) if (all(is.na(x))) NA else round(sum(x, na.rm = TRUE), 2)

data <- declarations |>
  left_join(summaries, by = "disasterNumber") |>
  transmute(
    disaster_number = disasterNumber,
    name = trimws(disasterName),
    declaration_type = unname(types[trimws(declarationType)]),
    declared = substr(declarationDate, 1, 10),
    state_code = trimws(stateCode),
    state = trimws(stateName),
    incident_type = trimws(incidentType),
    people_approved = as.numeric(totalNumberIaApproved),
    individual_assistance = as.numeric(totalAmountIhpApproved),
    public_assistance = as.numeric(totalObligatedAmountPa),
    hazard_mitigation = as.numeric(totalObligatedAmountHmgp),
    year = as.integer(substr(declared, 1, 4)),
    total_assistance = if_else(
      is.na(individual_assistance) & is.na(public_assistance) &
        is.na(hazard_mitigation),
      NA,
      round(
        coalesce(individual_assistance, 0) + coalesce(public_assistance, 0) +
          coalesce(hazard_mitigation, 0),
        2
      )
    )
  )
{prepare}
print(data)
"""

AMOUNTS = (
    "people_approved",
    "individual_assistance",
    "public_assistance",
    "hazard_mitigation",
    "total_assistance",
)
COUNTS = {
    "major_disasters": "major_disaster",
    "emergencies": "emergency",
    "fires": "fire",
}
NEWER = "A later run can return other figures: FEMA adds disasters and updates amounts."


def _address(dataset: Dataset) -> str:
    # Written out, because `$` and commas are safe in this address.
    return (
        f"{dataset.url}?" + "&".join(f"{k}={v}" for k, v in params(dataset).items())
    ).replace("$", "%24")


def _code(
    tool: str,
    title: str,
    python: str,
    r: str,
    start_year: int | None,
    extra: Sequence[str] = (),
) -> ReproductionCode:
    header = (
        f"# {title}\n"
        f"# Written by UnitedStats ({tool}) on {datetime.now(UTC):%Y-%m-%d}\n"
        f"# Source: FEMA, {DECLARATIONS.title}\n"
        f"# and {SUMMARIES.title}\n"
        "# This product uses the Federal Emergency Management Agency's OpenFEMA API,\n"
        "# but is not endorsed by FEMA. The Federal Government or FEMA cannot vouch\n"
        "# for the data or analyses derived from these data after the data have been\n"
        "# retrieved from the Agency's website(s).\n"
        "# Output: `data`, and the raw replies in data/raw/\n"
    )
    addresses = {
        "declarations": _address(DECLARATIONS),
        "summaries": _address(SUMMARIES),
    }
    return ReproductionCode(
        tool=tool,
        source_url=SUMMARIES.url,
        scripts=[
            Script(
                language="python",
                code=PYTHON.format(
                    header=header, prepare=python.strip("\n"), **addresses
                ),
                packages=["polars"],
            ),
            Script(
                language="r",
                code=R.format(header=header, prepare=r.strip("\n"), **addresses),
                packages=["dplyr", "httr2", "jsonlite"],
            ),
        ],
        notes=[
            f"Units: {UNITS}.",
            *static_warnings(start_year),
            *extra,
            NEWER,
            "FEMA requires the notice in the header with its data.",
        ],
    )


def _filters(
    states: list[str] | None,
    start_year: int | None,
    end_year: int | None,
    incident_types: list[str] | None,
    declaration_types: list[DeclarationType] | None,
) -> tuple[str, str]:
    check_years(start_year, end_year)
    python, r = "", ""
    for column, wanted in (
        ("state", states),
        ("incident_type", incident_types),
        ("declaration_type", declaration_types),
    ):
        if wanted is None:
            continue
        if not wanted:
            raise InvalidInput(f"Give at least one {column.replace('_', ' ')}.")
        names = ", ".join(json.dumps(w.strip().lower()) for w in wanted)
        py = f'pl.col("{column}").str.to_lowercase().is_in([{names}])'
        rr = f"tolower({column}) %in% c({names})"
        if column == "state":
            py += f'\n    | pl.col("state_code").str.to_lowercase().is_in([{names}])'
            rr += f" | tolower(state_code) %in% c({names})"
        python += f"data = data.filter(\n    {py}\n)\n"
        r += f"data <- filter(data, {rr})\n"
    for sign, year in ((">=", start_year), ("<=", end_year)):
        if year is not None:
            python += f'data = data.filter(pl.col("year") {sign} {year})\n'
            r += f"data <- filter(data, year {sign} {year})\n"
    return python, r


@validate_call(config=STRICT)
def totals_scripts(
    group_by: list[GroupBy] | None = None,
    states: list[str] | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
    incident_types: list[str] | None = None,
    declaration_types: list[DeclarationType] | None = None,
) -> ReproductionCode:
    python, r = _filters(
        states, start_year, end_year, incident_types, declaration_types
    )
    groups = list(dict.fromkeys(["year"] if group_by is None else group_by))
    sums = "".join(f'    {name}=add_up("{name}"),\n' for name in AMOUNTS)
    counts = "".join(
        f'    {name}=(pl.col("declaration_type") == "{kind}").sum(),\n'
        for name, kind in COUNTS.items()
    )
    by = f".group_by({json.dumps(groups)}).agg" if groups else ".select"
    python += f"\n# 3. Add up ----\n\ndata = data{by}(\n    declarations=pl.len(),\n{counts}{sums})\n"
    first = "year" if "year" in groups else "total_assistance"
    rest = [g for g in ("state", "incident_type") if g in groups]
    if groups:
        python += (
            f"data = data.sort({json.dumps([first, *rest])}, "
            f"descending={[True, *(False for _ in rest)]}, nulls_last=True)\n"
        )
    r += (
        "\n# 3. Add up ----\n\ndata <- data |>\n  summarise(\n    declarations = n(),\n"
        + "".join(
            f'    {name} = sum(declaration_type == "{kind}"),\n'
            for name, kind in COUNTS.items()
        )
        + "".join(f"    {name} = add_up({name}),\n" for name in AMOUNTS)
        + f"    .by = c({', '.join(groups)})\n  )"
        + (
            # The C locale orders names as Python does.
            f' |>\n  arrange({", ".join([f"desc({first})", *rest])}, .locale = "C")'
            if groups
            else ""
        )
    )
    covid = (
        f"Declarations for COVID-19 have the incident type '{COVID}' and are large. Say "
        "so if they are in a total."
    )
    return _code(
        "fema_get_disaster_totals",
        "Disasters and FEMA aid",
        python,
        r,
        start_year,
        [] if incident_types or "incident_type" in groups else [covid],
    )


@validate_call(config=STRICT)
def disasters_scripts(
    query: str | None = None,
    states: list[str] | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
    incident_types: list[str] | None = None,
    declaration_types: list[DeclarationType] | None = None,
    order_by: OrderBy = "newest",
    limit: int = 20,
) -> ReproductionCode:
    check_limit(limit)
    python, r = _filters(
        states, start_year, end_year, incident_types, declaration_types
    )
    if query is not None:
        text = json.dumps(query.strip().lower())
        storm = storm_name(query.strip().lower())
        python_storm = r_storm = ""
        if storm:
            pattern = json.dumps(storm_pattern(storm))
            python_storm = (
                "    # FEMA can give one storm another type in each state.\n"
                f'    | pl.col("name").str.to_lowercase().str.contains({pattern})\n'
            )
            r_storm = (
                " |\n    # FEMA can give one storm another type in each state.\n"
                f"    grepl({pattern}, tolower(name), perl = TRUE)"
            )
        python += (
            "data = data.filter(\n"
            f'    pl.col("name").str.to_lowercase().str.contains({text}, literal=True)\n'
            f'    | (pl.col("disaster_number").cast(pl.String) == {text})\n'
            f"{python_storm})\n"
        )
        r += (
            "data <- filter(\n  data,\n"
            f"  grepl({text}, tolower(name), fixed = TRUE) | disaster_number == {text}{r_storm}\n)\n"
        )
    if order_by == "newest":
        python += 'data = data.sort("declared", "disaster_number", descending=True)'
        r += "data <- arrange(data, desc(declared), desc(disaster_number))"
    else:
        python += (
            'data = data.with_columns(size=pl.col("total_assistance").fill_null(0))\n'
            'data = data.sort("size", "disaster_number", descending=[True, False])'
        )
        r += "data <- arrange(data, desc(coalesce(total_assistance, 0)), disaster_number)"
    keep = [
        "disaster_number", "name", "declaration_type", "declared", "state",
        "incident_type", *AMOUNTS,
    ]  # fmt: skip
    python += f".head({limit})\ndata = data.select(\n    {json.dumps(keep)}\n)"
    r += f" |>\n  head({limit}) |>\n  select(\n    {', '.join(keep)}\n  )"
    return _code(
        "fema_search_disasters", "Disasters declared by FEMA", python, r, start_year
    )
