"""The files Census overwrites with revisions: goods trade and the indicators.

The ACS, income report and population files are not kept: each year has its own address, so a new
year does not replace an old one.
"""

from unitedstats.archive.model import ArchivedFile, Reading
from unitedstats.census import constants, indicators, trade
from unitedstats.core.http import Download, get_file

FLOWS = ("exports", "imports", "balance")


def _read(content: bytes, series_id: str) -> Reading | None:
    code, _, flow = series_id.strip().lower().partition("/")
    data = trade.parse(content)
    if code not in data.rows or flow not in FLOWS:
        return None
    years = data.rows[code]
    observations = [
        o
        for monthly in (False, True)
        for o in trade.observations(years, min(years), max(years), monthly, data)
        if o.months is None  # an incomplete year is not an annual figure
    ]
    adjusted = code == trade.WORLD_ADJUSTED
    return Reading(
        title=f"U.S. goods trade with {years[max(years)].name}, {flow}",
        units="Millions of U.S. dollars, nominal, seasonally adjusted"
        if adjusted
        else trade.UNITS,
        values={o.period: getattr(o, flow) for o in observations},
    )


def _indicators(program: str, example: str) -> ArchivedFile:
    url = indicators.URL + program

    def read(content: bytes, series_id: str) -> Reading | None:
        name = series_id.strip().upper()
        series = indicators.parse_csv(content, program).series.get(name)
        if series is None:
            return None
        return Reading(title=series.title, units=series.units, values=series.values)

    async def fetch() -> Download:
        # Census zips the same data again every day, so the zip always looks new.
        download = await get_file(url)
        return download._replace(
            content=indicators.unzip(download.content), last_modified=None
        )

    return ArchivedFile(
        file_id=f"census-indicators-{program.lower()}",
        agency="U.S. Census Bureau",
        title=indicators.PROGRAMS[program].title,
        url=url,
        read=read,
        example_series=example,
        series_help="An indicator from census_search_indicators.",
        notice=constants.NOTICE,
        fetch=fetch,
    )


ARCHIVED = (
    ArchivedFile(
        file_id="census-trade-country",
        agency="U.S. Census Bureau",
        title="U.S. trade in goods by country, monthly and yearly",
        url=constants.TRADE_FILE,
        read=_read,
        example_series="3310/exports",
        series_help=(
            "A Census country code and exports, imports or balance, such as "
            "3310/exports for Ecuador. census_get_trade gives the codes; 0015 is the "
            "world."
        ),
        notice=constants.NOTICE,
    ),
    _indicators("MARTS", "MARTS/44X72/SM/US/SA"),
    _indicators("MRTS", "MRTS/44X72/SM/US/SA"),
    _indicators("RESCONST", "RESCONST/ASTARTS/TOTAL/US/SA"),
    _indicators("VIP", "VIP/AXXXX/T/US/SA"),
    _indicators("HV", "HV/RATE/HOR/US/NSA"),
)
