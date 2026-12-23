from typing import NamedTuple


class Tier(NamedTuple):
    url: str
    max_series: int
    max_years: int
    queries_per_day: int


# Limits from bls.gov/developers/api_faqs.htm, read 2026-12-21.
V1 = Tier("https://api.bls.gov/publicAPI/v1/timeseries/data/", 25, 10, 25)
V2 = Tier("https://api.bls.gov/publicAPI/v2/timeseries/data/", 50, 20, 500)

CACHE_SECONDS = 6 * 60 * 60
SERIES_PAGE = "https://data.bls.gov/timeseries/"
# bls.gov/bls/linksite.htm, read 2026-12-22.
LICENCE = "Public domain. BLS asks to be cited as the source."
NOTICE = (
    "BLS.gov cannot vouch for the data or analyses derived from these data after "
    "the data have been retrieved from BLS.gov."
)
