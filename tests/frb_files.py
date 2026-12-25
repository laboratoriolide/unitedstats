"""Small copies of the Board's files. The values are real, read on 2026-12-24."""

import io
import zipfile

HEADER = (
    '<?xml version="1.0" encoding="UTF-8"?><message:MessageGroup '
    'xmlns:message="http://www.SDMX.org/resources/SDMXML/schemas/v1_0/message" '
    'xmlns:common="http://www.SDMX.org/resources/SDMXML/schemas/v1_0/common" '
    'xmlns:frb="http://www.federalreserve.gov/structure/compact/common">'
)
FREQUENCY = {
    "M": "129",
    "Q": "162",
    "A": "203",
    "B": "9",
    "D": "8",
    "BW": "67",
    "WR": "20",
}


def series(name, frequency, unit, multiplier, title, values, sa="SA", long=None):
    adjusted = f'SA="{sa}" ' if sa else ""
    rows = "".join(
        f'<frb:Obs OBS_STATUS="{"ND" if value == "-9999" else "A"}" '
        f'OBS_VALUE="{value}" TIME_PERIOD="{day}" />'
        for day, value in values.items()
    )
    return (
        f'<kf:Series FREQ="{FREQUENCY[frequency]}" {adjusted}SERIES_NAME="{name}" '
        f'UNIT="{unit}" UNIT_MULT="{multiplier}"><frb:Annotations><common:Annotation>'
        "<common:AnnotationType>Short Description</common:AnnotationType>"
        f"<common:AnnotationText>{title}</common:AnnotationText>"
        "</common:Annotation><common:Annotation>"
        "<common:AnnotationType>Long Description</common:AnnotationType>"
        f"<common:AnnotationText>{long or title}</common:AnnotationText>"
        f"</common:Annotation></frb:Annotations>{rows}</kf:Series>"
    )


def release(name, datasets):
    body = "".join(
        f'<frb:DataSet id="{key}" xmlns:kf="http://www.federalreserve.gov/{key}">'
        f"{''.join(content)}</frb:DataSet>"
        for key, content in datasets.items()
    )
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as archive:
        archive.writestr(f"{name}_struct.xml", "<structure/>")
        archive.writestr(f"{name}_data.xml", f"{HEADER}{body}</message:MessageGroup>")
    return packed.getvalue()


INDEX = "Index:_2022_100"
TOTAL = series(
    "IP.B50001.S",
    "M",
    INDEX,
    "1",
    "Total index; s.a. IP",
    {"1919-01-31": "4.8115", "2026-11-30": "102.2902"},
)
G17 = release(
    "G17",
    {
        "IP_MAJOR_INDUSTRY_GROUPS": [
            TOTAL,
            series(
                "IP.B50001.S.Q",
                "Q",
                INDEX,
                "1",
                "Total index; s.a. IP",
                {"2026-09-30": "102.4350"},
            ),
            series(
                "IP.TB56400.A",
                "A",
                INDEX,
                "1",
                "Finished processing--gross value; n.s.a. IP",
                {"2025-12-31": "99.4537"},
                "NSA",
            ),
        ],
        "IP_MARKET_GROUPS": [
            TOTAL,
            series(
                "IP.G21.S",
                "M",
                INDEX,
                "1",
                "Mining  (NAICS = 21); s.a. IP",
                {"2026-11-30": "109.1451"},
            ),
        ],
        "MVA": [
            series(
                "MVA.TOTASS.S",
                "M",
                "Number",
                "1000000",
                "Total motor vehicle assemblies; s.a.",
                {"2026-11-30": "10.7055"},
            )
        ],
        "CAPUTL": [
            series(
                "CAPUTL.B50001.S",
                "M",
                "Percentage",
                "1",
                "Total index; s.a. CAPUTL",
                {"2026-11-30": "76.6880"},
            )
        ],
        "GVIP": [
            series(
                "GVIP.T50030.S",
                "M",
                "Currency:_Base_2017",
                "1e+09",
                "Final products and nonindustrial supplies--gross value; s.a. GVIP",
                {"2026-11-30": "4044.2402"},
            )
        ],
        "KW": [
            series(
                "KW.OLD.A", "A", "Unheard_of", "1", "Power", {"2004-12-31": "98.4694"}
            )
        ],
    },
)
G19 = release(
    "G19",
    {
        "CCOUT": [
            series(
                "DTCTL_@%A_BA.M",
                "M",
                "Percent",
                "1",
                "Percent change of total consumer credit, seasonally adjusted at an "
                "annual rate",
                {"1943-02-28": "-20.94", "2026-10-31": "1.42"},
            ),
            series(
                "DTCTL.M",
                "M",
                "Currency",
                "1000000",
                "Total consumer credit owned and securitized, seasonally adjusted level",
                {"1943-01-31": "6577.83", "2026-10-31": "5224398.15"},
            ),
        ],
        "TERMS": [
            series(
                "DTCTLVENA_N.M",
                "M",
                "Currency",
                "1",
                "Average amount financed for new car loans at finance companies, not "
                "seasonally adjusted",
                {
                    "2026-06-30": "41814.40",
                    "2026-07-31": "-9999",
                    "2026-08-31": "-9999",
                    "2026-09-30": "42734.14",
                },
                None,
            )
        ],
    },
)


def rate(name, frequency, title, long, values):
    return series(name, frequency, "Percent:_Per_Year", "1", title, values, None, long)


TEN = "10-year Treasury constant maturity"
TEN_LONG = (
    "Market yield on U.S. Treasury securities at 10-year  constant maturity, quoted on "
    "investment basis"
)
PRIME = "Average majority prime rate charged by banks  on short-term loans"
H15 = release(
    "H15",
    {
        "H15": [
            rate(
                "RIFLGFCY10_N.B",
                "B",
                TEN,
                TEN_LONG,
                {
                    "2026-12-16": "4.90",
                    "2026-12-17": "4.99",
                    "2026-12-18": "4.98",
                    "2026-12-21": "5.02",
                    "2026-12-22": "5.02",
                },
            ),
            rate("RIFLGFCY10_N.M", "M", TEN, TEN_LONG, {"2026-11-30": "4.97"}),
            rate("RIFLGFCY10_N.A", "A", TEN, TEN_LONG, {"2025-12-31": "4.29"}),
            rate(
                "RIFSPBLP_N.B",
                "B",
                "Prime rate",
                PRIME,
                {"1955-08-04": "3.25", "2026-12-22": "-9999"},
            ),
            rate("RIFSPBLP_N.D", "D", "Prime rate", PRIME, {"2026-12-22": "7.25"}),
            rate("RIFSPFF_N.BWAW", "BW", "Federal funds", "x", {"2026-12-09": "3.89"}),
        ],
        "discontinued": [
            rate("RIFLGFOLD_N.M", "M", "Old", "Old", {"2016-09-30": "3.41"}),
            rate("RIBLGNG20_N.WR", "WR", "Old", "Old", {"2016-10-06": "3.35"}),
        ],
    },
)
