"""Ask BLS for the employment of every occupation in the list, and name those it lacks.

Run it each May, when BLS publishes new estimates and may change the list. It takes 36
queries and BLS allows 25 a day per address without a key, so it runs in two parts on
two machines: python scripts/check_occupations.py 1, then 2.
"""

import asyncio
import sys

from unitedstats.bls import client, constants
from unitedstats.bls.catalogue import wages_id
from unitedstats.bls.occupations import OCCUPATIONS
from unitedstats.core.errors import NotFound


async def main(part: int) -> None:
    codes = list(OCCUPATIONS)
    half = len(codes) // 2
    codes = codes[:half] if part == 1 else codes[half:]
    size = constants.V1.max_series
    missing = []
    years = set()
    for i in range(0, len(codes), size):
        ids = {wages_id("01", code): code for code in codes[i : i + size]}
        try:
            result = await client.get_series(list(ids))
        except NotFound:
            missing += ids.values()
            continue
        for series in result.series:
            del ids[series.series_id]
            years |= {o.period for o in series.observations}
        missing += ids.values()
    print(f"{len(codes)} occupations asked, for {sorted(years)}")
    if missing:
        sys.exit("Not in BLS: " + "; ".join(f"{c} {OCCUPATIONS[c]}" for c in missing))
    print("OK")


asyncio.run(main(int(sys.argv[1])))
