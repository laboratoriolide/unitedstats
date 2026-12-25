"""Python and R scripts for frb_get_series.

Series names are checked against a fixed set of characters, none of which can end a
string, so nothing a caller types can become code.
"""

import json
from datetime import UTC, datetime

from pydantic import ConfigDict, validate_call

from unitedstats.archive.pins import Pins
from unitedstats.frb import constants
from unitedstats.frb.client import release_of, resolve_request, static_warnings
from unitedstats.frb.constants import RELEASES
from unitedstats.reproduce.schemas import ReproductionCode, Script

PYTHON = """\
{header}
# 0. Setup ----

import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import polars as pl

URLS = {urls}
SERIES = {names}
START_YEAR = {start}
END_YEAR = {end}
# Newest values to keep of each series, or None for all.
LATEST = {latest}

# 1. Fetch, keeping each raw file ----

raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)

rows = []
found = set()
for url in URLS:
    path = raw_dir / url.rsplit("/", 1)[1]{python_zip}
    request = urllib.request.Request(url, headers={{"User-Agent": "unitedstats-script"}})
    with urllib.request.urlopen(request, timeout=120) as response:
        path.write_bytes(response.read())
    with zipfile.ZipFile(path) as archive:
        member = next(n for n in archive.namelist() if n.endswith("_data.xml"))
        with archive.open(member) as file:
            for _, element in ET.iterparse(file):
                if not element.tag.endswith("}}Series"):
                    continue
                name = element.get("SERIES_NAME")
                # The file repeats some series.
                if name in SERIES and name not in found:
                    found.add(name)
                    for item in element:
                        # Any status other than A means no value was published.
                        if item.get("OBS_STATUS") == "A":
                            rows.append(
                                {{
                                    "series": name,
                                    "date": item.get("TIME_PERIOD"),
                                    "value": float(item.get("OBS_VALUE")),
                                    "unit": element.get("UNIT"),
                                    "multiplier": float(element.get("UNIT_MULT")),
                                }}
                            )
                element.clear()

missing = set(SERIES) - found
if missing:
    raise SystemExit(f"Not in the files: {{missing}}")

# 2. Prepare ----

# `date` is the day itself, or the last day of the week, month, quarter or year.
data = (
    pl.DataFrame(rows)
    .with_columns(pl.col("date").str.to_date())
    .filter(pl.col("date").dt.year().is_between(START_YEAR, END_YEAR))
    .sort(["series", "date"], descending=[False, True])
)
if LATEST:
    data = data.group_by("series", maintain_order=True).head(LATEST)
print(data)
"""

R = """\
{header}
# 0. Setup ----

library(dplyr)
library(httr2)
library(xml2)

urls <- c({urls})
series <- c({names})
start_year <- {start}
end_year <- {end}
# Newest values to keep of each series, or Inf for all.
latest <- {r_latest}

# 1. Fetch, keeping each raw file ----

dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)

fetch <- function(url) {{
  path <- file.path("data/raw", {r_name})
  request(url) |>
    req_user_agent("unitedstats-script") |>
    req_perform(path = path)
  member <- grep("_data[.]xml$", unzip(path, list = TRUE)$Name, value = TRUE)
  document <- read_xml(unzip(path, files = member, exdir = tempdir()), options = "HUGE")
  nodes <- xml_find_all(document, "//*[local-name() = 'Series']")
  names <- xml_attr(nodes, "SERIES_NAME")
  # The file repeats some series.
  nodes <- nodes[names %in% series & !duplicated(names)]
  bind_rows(lapply(nodes, function(node) {{
    # Any status other than A means no value was published.
    items <- xml_find_all(node, "./*[@OBS_STATUS = 'A']")
    tibble(
      series = xml_attr(node, "SERIES_NAME"),
      date = as.Date(xml_attr(items, "TIME_PERIOD")),
      value = as.numeric(xml_attr(items, "OBS_VALUE")),
      unit = xml_attr(node, "UNIT"),
      multiplier = as.numeric(xml_attr(node, "UNIT_MULT"))
    )
  }}))
}}

raw <- bind_rows(lapply(urls, fetch))
missing <- setdiff(series, raw$series)
if (length(missing) > 0) stop("Not in the files: ", toString(missing))

# 2. Prepare ----

# `date` is the day itself, or the last day of the week, month, quarter or year.
data <- raw |>
  filter(between(as.integer(format(date, "%Y")), start_year, end_year)) |>
  arrange(series, desc(date)) |>
  filter(row_number() <= latest, .by = series)
print(data)
"""


# Pins is a class of our own, so a caller cannot send one.
STRICT = ConfigDict(extra="forbid", arbitrary_types_allowed=True)


@validate_call(config=STRICT)
def series_scripts(
    series_names: list[str],
    start_year: int | None = None,
    end_year: int | None = None,
    latest: int | None = None,
    pins: Pins | None = None,
) -> ReproductionCode:
    if pins:
        end_year = end_year or pins.day.year
    names, start, end = resolve_request(series_names, start_year, end_year, latest)
    releases = list(dict.fromkeys(release_of(n) for n in names))
    urls = [
        pins.url(f"frb-{r.lower()}", f"{RELEASES[r].title}, {r}")
        if pins
        else RELEASES[r].url
        for r in releases
    ]
    header = (
        f"# {', '.join(names)}, {start} to {end}\n"
        f"# Written by UnitedStats (frb_get_series) on {datetime.now(UTC):%Y-%m-%d}\n"
        f"# Source: {constants.AGENCY} (no key)\n"
        "# Output: `data`, and the raw files in data/raw/\n"
    )
    result = ReproductionCode(
        tool="frb_get_series",
        source_url=" ".join(urls),
        scripts=[
            Script(
                language="python",
                code=PYTHON.format(
                    header=header,
                    urls=json.dumps(urls, indent=4),
                    names=json.dumps(names, indent=4),
                    start=start,
                    end=end,
                    latest=latest,
                    python_zip='.replace(".gz", ".zip")' if pins else "",
                ),
                packages=["polars"],
            ),
            Script(
                language="r",
                code=R.format(
                    header=header,
                    urls=", ".join(map(json.dumps, urls)),
                    names=", ".join(map(json.dumps, names)),
                    start=start,
                    end=end,
                    r_latest=latest or "Inf",
                    r_name='sub("[.]gz$", ".zip", basename(url))'
                    if pins
                    else "basename(url)",
                ),
                packages=["dplyr", "httr2", "xml2"],
            ),
        ],
        notes=[
            (
                "Units: each row has its own in the column `unit`. Multiply `value` by "
                "`multiplier` to get single dollars or units."
            ),
            (
                "In G.17 names, .S is seasonally adjusted and .N is not. In G.19 and "
                "H.15 names, _N is not."
            ),
            *static_warnings(releases),
            "The scripts date each value on the last day of its period.",
            constants.LICENCE,
        ],
    )
    return pins.fix(result) if pins else result
