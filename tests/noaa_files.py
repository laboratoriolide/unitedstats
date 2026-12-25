"""Small NOAA files in the layout of the real ones, read on 2026-12-24."""

from datetime import UTC, datetime

from unitedstats.core.http import Download
from unitedstats.noaa import client, constants

DATE = "20261207"
NOW = datetime(2026, 12, 24, tzinfo=UTC)
COUNTIES = """STATE|STATEFP|COUNTYFP|COUNTYNS|COUNTYNAME|CLASSFP|FUNCSTAT
CT|09|001|00212794|Fairfield County|H4|N
DC|11|001|01702382|District of Columbia|H6|F
MD|24|005|01695314|Baltimore County|H1|A
MD|24|510|01702381|Baltimore city|C7|F
TX|48|201|01383886|Harris County|H1|A
TX|48|203|01383887|Harrison County|H1|A
PR|72|001|01804480|Adjuntas Municipio|H1|A
"""


def lines(code, first, value, last=2026, element="02", rain=False):
    """Value of (year, month) in hundredths. December 2026 is missing, as printed."""
    missing = -9.99 if rain else -99.90 if len(code) == 4 else -99.99
    rows = []
    for year in range(first, last + 1):
        months = [
            missing if (year, m) == (2026, 12) else value(year, m) / 100
            for m in range(1, 13)
        ]
        rows.append(f"{code}{element}{year}" + "".join(f"{v:7.2f}" for v in months))
    return "".join(row + "   \n" for row in rows)


def warming(base, rate=1):
    """Tenths of a degree up each year, warmer in July. Negative in some winters."""
    return lambda year, m: (base + (6 - abs(7 - m)) * 80) + (year - 1895) * 10 * rate


def nation(year, month):
    return warming(3001)(year, month) + (year * 7 + month) % 10


STATE_TEMPERATURE = (
    lines("0410", 1895, warming(5000))  # Texas
    + lines("0180", 1895, warming(4000, -1))  # Maryland cools
    + lines("0500", 1925, warming(-1500))  # Alaska
    + lines("0490", 1991, warming(6500, 0))  # Hawaii: every year ties
    + lines("1100", 1895, nation)
    + lines("1070", 1895, warming(4500))
    + lines("1110", 1895, warming(4500))
)
COUNTY_TEMPERATURE = "".join(
    lines(code, 1895, warming(base, rate))
    for code, base, rate in [
        ("06001", 3500, 1),
        ("18005", 3900, 1),
        ("18510", 4100, 0),
        ("18511", 4200, 1),
        ("41201", 5500, 1),
        ("41203", 5300, -1),
    ]
)


def rain(year, month):
    return (year * 37 + month * 11) % 700


STATE_RAIN = lines("0410", 1895, rain, element="01", rain=True) + lines(
    "1100", 1895, lambda y, m: rain(y + 5, m), element="01", rain=True
)


def files(date=DATE):
    return {
        "procdate.txt": f"{date}\n".encode(),
        f"climdiv-tmpcst-v1.0.0-{date}": STATE_TEMPERATURE.encode(),
        f"climdiv-tmpccy-v1.0.0-{date}": COUNTY_TEMPERATURE.encode(),
        f"climdiv-pcpnst-v1.0.0-{date}": STATE_RAIN.encode(),
    }


async def get_file(url):
    if url == constants.COUNTY_NAMES:
        return Download(COUNTIES.encode(), NOW)
    name = url.removeprefix(f"{constants.FILES}/")
    if name not in files():
        raise client.NotFound(f"{url} does not exist (HTTP 404).")
    return Download(files()[name], NOW)
