"""Reads the zipped XML file of a release. G.17 is 87 MB unzipped, so it is streamed."""

import re
import xml.etree.ElementTree as ET
import zipfile
from io import BytesIO
from typing import NamedTuple

from unitedstats.core.errors import UpstreamError
from unitedstats.frb.constants import G17_MEASURES, SKIPPED_DATASETS

FREQUENCIES = {"129": "monthly", "162": "quarterly", "203": "annual"}
MULTIPLES = {1e6: "Millions of ", 1e9: "Billions of "}


class Series(NamedTuple):
    name: str
    title: str
    units: str
    frequency: str
    seasonally_adjusted: bool | None
    # Oldest first. None where the Board publishes no value.
    values: dict[str, float | None]

    def published(self) -> dict[str, float]:
        return {p: v for p, v in self.values.items() if v is not None}


def _period(day: str, frequency: str) -> str:
    """The file dates each value on the last day of its period."""
    year, month, _ = day.split("-")
    if frequency == "annual":
        return year
    if frequency == "quarterly":
        return f"{year}-Q{(int(month) + 2) // 3}"
    return f"{year}-{month}"


def _units(name: str, unit: str, multiplier: float) -> str:
    if unit in ("Percent", "Percentage"):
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


def _title(name: str, description: str) -> str:
    measure = G17_MEASURES.get(name.split(".")[0])
    if measure is None:
        return description
    # "Mining  (NAICS = 21); s.a. IP": the ending repeats the name and adjustment.
    subject = " ".join(description.rsplit("; ", 1)[0].split())
    return f"{measure}: {subject}"


def _adjusted(attributes: dict[str, str], description: str) -> bool | None:
    if attributes["FREQ"] == "203":
        return None
    # The terms of credit carry no SA attribute, only the words.
    if "SA" not in attributes:
        return "not seasonally adjusted" not in description
    return attributes["SA"] == "SA"


def _series(element: ET.Element) -> Series:
    attributes = element.attrib
    name = attributes["SERIES_NAME"]
    description = next(
        e.text or "" for e in element.iter() if e.tag.endswith("}AnnotationText")
    )
    frequency = FREQUENCIES[attributes["FREQ"]]
    return Series(
        name=name,
        title=_title(name, description),
        units=_units(name, attributes["UNIT"], float(attributes["UNIT_MULT"])),
        frequency=frequency,
        seasonally_adjusted=_adjusted(attributes, description),
        values={
            _period(o.attrib["TIME_PERIOD"], frequency): (
                float(o.attrib["OBS_VALUE"])
                # Other statuses carry the filler -9999.
                if o.attrib["OBS_STATUS"] == "A"
                else None
            )
            for o in element
            if o.tag.endswith("}Obs")
        },
    )


def parse(content: bytes, only: str | None = None) -> dict[str, Series]:
    """Every series in the file, or just the one named `only`."""
    found: dict[str, Series] = {}
    dataset: ET.Element | None = None
    try:
        with zipfile.ZipFile(BytesIO(content)) as archive:
            member = next(n for n in archive.namelist() if n.endswith("_data.xml"))
            with archive.open(member) as file:
                for event, element in ET.iterparse(file, ("start", "end")):
                    if event == "start":
                        if element.tag.endswith("}DataSet"):
                            dataset = element
                        continue
                    if dataset is None or not element.tag.endswith("}Series"):
                        continue
                    name = element.attrib["SERIES_NAME"]
                    # G.17 repeats some series in several data sets.
                    if (
                        name not in found
                        and only in (None, name)
                        and dataset.get("id") not in SKIPPED_DATASETS
                    ):
                        found[name] = _series(element)
                    dataset.clear()
                    if only in found:
                        break
    except (
        zipfile.BadZipFile,
        ET.ParseError,
        StopIteration,
        KeyError,
        ValueError,
    ) as e:
        raise UpstreamError(
            f"The Federal Reserve Board's file has an unexpected layout: {e!r}"
        ) from e
    if only is None and not found:
        raise UpstreamError("The Federal Reserve Board's file has no series.")
    return found
