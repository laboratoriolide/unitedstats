"""Reads the zipped XML file of a release. G.17 is 87 MB unzipped, so it is streamed."""

import math
import re
import xml.etree.ElementTree as ET
import zipfile
from array import array
from io import BytesIO
from typing import NamedTuple

from unitedstats.core.errors import UpstreamError
from unitedstats.frb.constants import (
    G17_MEASURES,
    H15_NAMES,
    SKIPPED_DATASETS,
    SKIPPED_FREQUENCIES,
)

FREQUENCIES = {
    "8": "daily",
    "9": "business days",
    "19": "weekly",
    "21": "weekly",
    "129": "monthly",
    "162": "quarterly",
    "203": "annual",
}
MULTIPLES = {1e6: "Millions of ", 1e9: "Billions of "}


class Series(NamedTuple):
    name: str
    title: str
    units: str
    frequency: str
    seasonally_adjusted: bool | None
    # Oldest first. Series with the same periods share the tuple: a daily rate has
    # about 18,000 of them.
    periods: tuple[str, ...]
    # Not a number where the Board publishes no value.
    numbers: array[float]

    @property
    def values(self) -> dict[str, float | None]:
        return {
            period: None if math.isnan(number) else number
            for period, number in zip(self.periods, self.numbers, strict=True)
        }

    def published(self) -> dict[str, float]:
        return {p: v for p, v in self.values.items() if v is not None}


def _period(day: str, frequency: str) -> str:
    """The file dates each value on the last day of its period."""
    year, month, _ = day.split("-")
    if frequency == "annual":
        return year
    if frequency == "quarterly":
        return f"{year}-Q{(int(month) + 2) // 3}"
    if frequency != "monthly":
        return day
    return f"{year}-{month}"


def _units(name: str, unit: str, multiplier: float) -> str:
    if unit in ("Percent", "Percentage", "Percent:_Per_Year"):
        return "Percent"
    if unit == "Months":
        return unit
    if index := re.fullmatch(r"Index:_(\d{4})_100", unit):
        return f"Index {index[1]}=100"
    if name.startswith("MVA."):
        what = "units, annual rate"
    elif unit == "Currency":
        what = "dollars"
    elif base := re.fullmatch(r"Currency:_Base_(\d{4})", unit):
        what = f"{base[1]} dollars, annual rate"
    else:
        raise ValueError(f"unknown unit {unit!r}")
    if multiplier == 1:
        return what.capitalize()
    return MULTIPLES[multiplier] + what


def _title(name: str, descriptions: list[str]) -> str:
    if name.startswith(H15_NAMES):
        # The short one says "10-year Treasury constant maturity", not that it is a
        # yield. A few of the long ones hold a stray "^".
        return " ".join(descriptions[-1].replace("^", " ").split())
    description = descriptions[0]
    measure = G17_MEASURES.get(name.split(".")[0])
    if measure is None:
        return description
    # "Mining  (NAICS = 21); s.a. IP": the ending repeats the name and adjustment.
    subject = " ".join(description.rsplit("; ", 1)[0].split())
    return f"{measure}: {subject}"


def _adjusted(attributes: dict[str, str], description: str) -> bool | None:
    if attributes["FREQ"] == "203":
        return None
    # The terms of credit carry no SA attribute, only the words. Market rates have
    # neither: they are not adjusted, and nobody says so.
    if "SA" not in attributes:
        return False if "not seasonally adjusted" in description else None
    return attributes["SA"] == "SA"


def _series(
    element: ET.Element, calendars: dict[tuple[str, ...], tuple[str, ...]]
) -> Series:
    attributes = element.attrib
    name = attributes["SERIES_NAME"]
    descriptions = [
        e.text or "" for e in element.iter() if e.tag.endswith("}AnnotationText")
    ]
    frequency = FREQUENCIES[attributes["FREQ"]]
    rows = [o.attrib for o in element if o.tag.endswith("}Obs")]
    periods = tuple(_period(row["TIME_PERIOD"], frequency) for row in rows)
    return Series(
        name=name,
        title=_title(name, descriptions),
        units=_units(name, attributes["UNIT"], float(attributes["UNIT_MULT"])),
        frequency=frequency,
        seasonally_adjusted=_adjusted(attributes, descriptions[0]),
        periods=calendars.setdefault(periods, periods),
        numbers=array(
            "d",
            # Other statuses carry the filler -9999.
            [
                float(row["OBS_VALUE"]) if row["OBS_STATUS"] == "A" else math.nan
                for row in rows
            ],
        ),
    )


def parse(content: bytes, only: str | None = None) -> dict[str, Series]:
    """Every series in the file, or just the one named `only`."""
    found: dict[str, Series] = {}
    calendars: dict[tuple[str, ...], tuple[str, ...]] = {}
    dataset: ET.Element | None = None
    dataset_id = None
    try:
        with zipfile.ZipFile(BytesIO(content)) as archive:
            member = next(n for n in archive.namelist() if n.endswith("_data.xml"))
            with archive.open(member) as file:
                for event, element in ET.iterparse(file, ("start", "end")):
                    if event == "start":
                        if element.tag.endswith("}DataSet"):
                            dataset = element
                            # Clearing the element below erases it.
                            dataset_id = element.get("id")
                        continue
                    if dataset is None or not element.tag.endswith("}Series"):
                        continue
                    name = element.attrib["SERIES_NAME"]
                    # G.17 repeats some series in several data sets.
                    if (
                        name not in found
                        and only in (None, name)
                        and dataset_id not in SKIPPED_DATASETS
                        and element.attrib["FREQ"] not in SKIPPED_FREQUENCIES
                    ):
                        found[name] = _series(element, calendars)
                    dataset.clear()
                    if only in found:
                        break
    except (
        zipfile.BadZipFile,
        ET.ParseError,
        StopIteration,
        LookupError,
        ValueError,
    ) as e:
        raise UpstreamError(
            f"The Federal Reserve Board's file has an unexpected layout: {e!r}"
        ) from e
    if only is None and not found:
        raise UpstreamError("The Federal Reserve Board's file has no series.")
    return found
