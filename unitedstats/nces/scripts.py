"""Python and R scripts for the NAEP tools.

Each script asks the service for the newest test first, as the tools do, and then makes
the tool's requests. Places, subjects and years are checked against the tool's own
lists, so nothing a caller types becomes code.
"""

import json
from datetime import UTC, datetime

from pydantic import ConfigDict, validate_call

from unitedstats.core.errors import InvalidInput
from unitedstats.nces import constants, scores
from unitedstats.nces.client import address, parameters
from unitedstats.nces.constants import (
    NATION,
    PUBLIC,
    SCALES,
    STATES,
    Grade,
    Measure,
    Subject,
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

SERVICE = "{service}"
ABOUT = "{about}"
# R3 is the version with accommodations for students who need them, and R2 without.
SAMPLES = {samples}
PLACES = {places}
{settings}

raw_dir = Path("data/raw/{tool}")
raw_dir.mkdir(parents=True, exist_ok=True)


def fetch(kind, places, years):
    url = f"{{SERVICE}}?type={{kind}}&{{ABOUT}}&jurisdiction={{places}}&Year={{years}}"
    request = urllib.request.Request(url, headers={{"User-Agent": "unitedstats-script"}})
    with urllib.request.urlopen(request, timeout=120) as response:
        raw = response.read()
    (raw_dir / f"{{kind}}_{{places[:5]}}_{{years[:6]}}.json").write_bytes(raw)
    return pl.DataFrame(json.loads(raw)["result"], infer_schema_length=None)


def samples_of(*years):
    return ",".join(s for s in SAMPLES if int(s[:4]) in years)


# 1. Fetch ----

# The newest test, in case there is one after this script was written.
newest = fetch("data", "NT", "Current")["year"][0]
if f"{{newest}}R3" not in SAMPLES:
    SAMPLES.append(f"{{newest}}R3")
{body}
print(data)
"""

R = """\
{header}
# 0. Setup ----

library(dplyr)
library(httr2)
library(jsonlite)

service <- "{service}"
about <- "{about}"
# R3 is the version with accommodations for students who need them, and R2 without.
samples <- c({samples})
places <- c({places})
{settings}

raw_dir <- "data/raw/{tool}"
dir.create(raw_dir, recursive = TRUE, showWarnings = FALSE)

fetch <- function(kind, places, years) {{
  url <- paste0(
    service, "?type=", kind, "&", about, "&jurisdiction=", places, "&Year=", years
  )
  name <- paste0(kind, "_", substr(places, 1, 5), "_", substr(years, 1, 6), ".json")
  path <- file.path(raw_dir, name)
  request(url) |>
    req_user_agent("unitedstats-script") |>
    req_perform(path = path)
  as_tibble(fromJSON(path)$result)
}}

samples_of <- function(years) {{
  paste(samples[substr(samples, 1, 4) %in% years], collapse = ",")
}}

# 1. Fetch ----

# The newest test, in case there is one after this script was written.
newest <- fetch("data", "NT", "Current")$year[1]
samples <- union(samples, paste0(newest, "R3"))
{body}
print(data)
"""

SCORES_PY = """
data = pl.concat([fetch("data", place, ",".join(SAMPLES)) for place in PLACES])

# 2. Prepare. A figure that NCES does not publish comes as 999 ----

data = data.select(
    place="jurisLabel",
    year="year",
    accommodations=pl.col("sample") == "R3",
    value=pl.when(pl.col("isStatDisplayable") == 1).then("value"),
    standard_error=pl.when(
        (pl.col("isStatDisplayable") == 1) & (pl.col("stdError") > 0)
    ).then("stdError"),
).filter(
    pl.col("value").is_not_null(),
    pl.col("year").is_between(START_YEAR or 0, END_YEAR or 9999),
)

# 3. The change between two years, by NCES's own test at the 5 percent level ----

years = sorted({int(s[:4]) for s in SAMPLES if int(s[:4]) <= (END_YEAR or 9999)})
last = years[-1]
first = COMPARE_YEAR or years[-2]
tests = fetch("sigacrossyear", ",".join(PLACES), samples_of(first, last))
changes = (
    tests.filter(
        pl.col("focalYear") == last,
        pl.col("targetYear") == first,
        pl.col("isSigDisplayable") == 1,
    )
    # The version with accommodations, where there are two.
    .sort("focalSample", "targetSample", descending=True)
    .unique("jurisLabel", keep="first", maintain_order=True)
    .select(
        place="jurisLabel",
        from_year="targetYear",
        to_year="focalYear",
        change="gap",
        p_value="pValue",
        significant=pl.col("pValue") < 0.05,
    )
)
print(changes)
"""

SCORES_R = """
data <- bind_rows(lapply(places, function(place) {
  fetch("data", place, paste(samples, collapse = ","))
}))

# 2. Prepare. A figure that NCES does not publish comes as 999 ----

data <- data |>
  filter(
    isStatDisplayable == 1,
    year >= coalesce(start_year, 0), year <= coalesce(end_year, 9999)
  ) |>
  transmute(
    place = jurisLabel,
    year,
    accommodations = sample == "R3",
    value,
    standard_error = if_else(stdError > 0, stdError, NA)
  )

# 3. The change between two years, by NCES's own test at the 5 percent level ----

years <- sort(unique(as.integer(substr(samples, 1, 4))))
years <- years[years <= coalesce(end_year, 9999)]
last <- max(years)
first <- coalesce(compare_year, years[length(years) - 1])
changes <- fetch(
  "sigacrossyear", paste(places, collapse = ","), samples_of(c(first, last))
) |>
  filter(focalYear == last, targetYear == first, isSigDisplayable == 1) |>
  # The version with accommodations, where there are two.
  arrange(desc(focalSample), desc(targetSample)) |>
  distinct(jurisLabel, .keep_all = TRUE) |>
  transmute(
    place = jurisLabel,
    from_year = targetYear,
    to_year = focalYear,
    change = gap,
    p_value = pValue,
    significant = pValue < 0.05
  )
print(changes)
"""

STATES_PY = """
YEAR = YEAR or newest
# In 1996 states took the version without accommodations only.
sample = samples_of(YEAR).split(",")[0 if YEAR == 1996 else -1]
values = fetch("data", ",".join(PLACES), sample)
tests = fetch("sigacrossjuris", ",".join(AGAINST), sample)

# 2. Prepare. A figure that NCES does not publish comes as 999 ----

values = values.filter(pl.col("isStatDisplayable") == 1).select(
    code="jurisdiction", place="jurisLabel", value="value", standard_error="stdError"
)
# Against the nation NCES tests each state alone. Against another state it corrects for
# the number of pairs, which `sig` does.
alone = (
    pl.when(pl.col("pValue") >= 0.05)
    .then(pl.lit("EQUAL"))
    .when(pl.col("gap") > 0)
    .then(pl.lit("HIGHER"))
    .otherwise(pl.lit("LOWER"))
)
tests = tests.filter(
    pl.col("targetJurisdiction") == OTHER, pl.col("isSigDisplayable") == 1
).select(
    code="focalJurisdiction",
    difference="gap",
    verdict=alone if OTHER == "NP" else pl.col("sig"),
)
data = values.join(tests, on="code", how="left")

# 3. The change since an earlier year, if asked for ----

if CHANGE_SINCE:
    moved = fetch("sigacrossyear", ",".join(PLACES), samples_of(CHANGE_SINCE, YEAR))
    moved = (
        moved.filter(
            pl.col("focalYear") == YEAR,
            pl.col("targetYear") == CHANGE_SINCE,
            pl.col("isSigDisplayable") == 1,
        )
        .sort("focalSample", "targetSample", descending=True)
        .unique("jurisdiction", keep="first", maintain_order=True)
        .select(code="jurisdiction", change="gap", change_verdict=alone)
    )
    data = data.join(moved, on="code", how="left")
data = data.sort("value", descending=True)
"""

STATES_R = """
year <- coalesce(year, newest)
found <- strsplit(samples_of(year), ",")[[1]]
# In 1996 states took the version without accommodations only.
sample <- if (year == 1996) found[1] else found[length(found)]
values <- fetch("data", paste(places, collapse = ","), sample)
tests <- fetch("sigacrossjuris", paste(against, collapse = ","), sample)

# 2. Prepare. A figure that NCES does not publish comes as 999 ----

values <- values |>
  filter(isStatDisplayable == 1) |>
  transmute(
    code = jurisdiction, place = jurisLabel, value, standard_error = stdError
  )
# Against the nation NCES tests each state alone. Against another state it corrects for
# the number of pairs, which `sig` does.
alone <- function(p_value, gap) {
  case_when(p_value >= 0.05 ~ "EQUAL", gap > 0 ~ "HIGHER", .default = "LOWER")
}
tests <- tests |>
  filter(targetJurisdiction == other, isSigDisplayable == 1) |>
  transmute(
    code = focalJurisdiction,
    difference = gap,
    verdict = if (other == "NP") alone(pValue, gap) else sig
  )
data <- left_join(values, tests, by = join_by(code))

# 3. The change since an earlier year, if asked for ----

if (!is.na(change_since)) {
  moved <- fetch(
    "sigacrossyear", paste(places, collapse = ","), samples_of(c(change_since, year))
  ) |>
    filter(focalYear == year, targetYear == change_since, isSigDisplayable == 1) |>
    arrange(desc(focalSample), desc(targetSample)) |>
    distinct(jurisdiction, .keep_all = TRUE) |>
    transmute(code = jurisdiction, change = gap, change_verdict = alone(pValue, gap))
  data <- left_join(data, moved, by = join_by(code))
}
data <- arrange(data, desc(value))
"""


def _python(value: object) -> str:
    return "None" if value is None else json.dumps(value)


def _r(value: object) -> str:
    if value is None:
        return "NA"
    if isinstance(value, list):
        return f"c({', '.join(map(json.dumps, value))})"
    return json.dumps(value)


def _code(
    tool: str,
    title: str,
    chosen: tuple[Subject, Grade, Measure],
    places: list[str],
    bodies: tuple[str, str],
    settings: dict[str, object],
    notes: list[str],
) -> ReproductionCode:
    subject, grade, _ = chosen
    params = parameters(
        "data", *chosen, places, ",".join(SCALES[subject, grade].samples)
    )
    fixed = ("subject", "grade", "subscale", "variable", "stattype", "QCData")
    header = (
        f"# {title}\n"
        f"# Written by UnitedStats ({tool}) on {datetime.now(UTC):%Y-%m-%d}\n"
        "# Source: National Center for Education Statistics, NAEP Data Service\n"
        f"# {constants.PAGE}\n"
        "# Output: `data`, and the raw replies in data/raw/\n"
    )
    shared = {
        "header": header,
        "tool": tool,
        "service": constants.SERVICE,
        "about": "&".join(f"{name}={params[name]}" for name in fixed),
    }
    codes = [constants.PLACES[place] for place in places]
    samples = list(SCALES[subject, grade].samples)
    python = PYTHON.format(
        **shared,
        samples=json.dumps(samples),
        places=json.dumps(codes),
        settings="\n".join(f"{k.upper()} = {_python(v)}" for k, v in settings.items()),
        body=bodies[0].rstrip("\n"),
    )
    r = R.format(
        **shared,
        samples=", ".join(map(json.dumps, samples)),
        places=", ".join(map(json.dumps, codes)),
        settings="\n".join(f"{k} <- {_r(v)}" for k, v in settings.items()),
        body=bodies[1].rstrip("\n"),
    )
    return ReproductionCode(
        tool=tool,
        source_url=address(params),
        scripts=[
            Script(language="python", code=python, packages=["polars"]),
            Script(language="r", code=r, packages=["dplyr", "httr2", "jsonlite"]),
        ],
        notes=[
            f"Units: {scores.units_of(*chosen)}.",
            "Say that a figure rose, fell or differs only if NCES's test finds it.",
            scores.SCALE_WARNING
            if chosen[2] == "average_score"
            else scores.LEVELS_WARNING,
            *notes,
            scores.REVISED_WARNING,
        ],
    )


@validate_call(config=STRICT)
def scores_scripts(
    subject: Subject,
    grade: Grade,
    places: list[str] | None = None,
    measure: Measure = "average_score",
    start_year: int | None = None,
    end_year: int | None = None,
    compare_year: int | None = None,
) -> ReproductionCode:
    names = scores.check_places(places, grade)
    if end_year is not None or compare_year is not None:
        scores.pick_years(SCALES[subject, grade].samples, end_year, compare_year)
    return _code(
        "nces_get_test_scores",
        f"NAEP {subject}, grade {grade}, {measure.replace('_', ' ')}",
        (subject, grade, measure),
        names,
        (SCORES_PY, SCORES_R),
        {
            "start_year": start_year,
            "end_year": end_year,
            "compare_year": compare_year,
        },
        [scores.NO_ACCOMMODATIONS]
        + ([] if names == [NATION] else [scores.PUBLIC_WARNING]),
    )


@validate_call(config=STRICT)
def states_scripts(
    subject: Subject,
    grade: Grade,
    measure: Measure = "average_score",
    year: int | None = None,
    compare_with: str | None = None,
    change_since: int | None = None,
) -> ReproductionCode:
    if grade == 12:
        raise InvalidInput("States are compared in grades 4 and 8 only.")
    other = scores.check_other(compare_with)
    samples = SCALES[subject, grade].samples
    if year is not None:
        scores.state_sample(samples, year)
    if change_since is not None:
        scores.pick_years(samples, year, change_since)
    everyone = [PUBLIC, *STATES]
    against = everyone if other == PUBLIC else list(STATES)
    return _code(
        "nces_compare_states",
        f"NAEP {subject}, grade {grade}, {measure.replace('_', ' ')}, by state",
        (subject, grade, measure),
        everyone,
        (STATES_PY, STATES_R),
        {
            "year": year,
            "against": [constants.PLACES[place] for place in against],
            "other": constants.PLACES[other],
            "change_since": change_since,
        },
        ["All figures are for public schools."],
    )
