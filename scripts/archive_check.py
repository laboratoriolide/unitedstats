"""Read the example series of every kept file back through us_get_vintage.

Prints the two newest periods of each, and exits with an error if one is missing.
Run it after unitedstats.archive.collect, with UNITEDSTATS_ARCHIVE_DIR set.
"""

import asyncio

from unitedstats.archive import store
from unitedstats.archive.files import FILES
from unitedstats.archive.tools import us_get_vintage


async def main() -> None:
    copies = (await store.read_index()).copies
    for file in FILES:
        copy = next(c for c in reversed(copies) if c.file_id == file.file_id)
        reading = file.read(await store.read_copy(copy), file.example_series)
        assert reading is not None
        result = await us_get_vintage(
            file.file_id,
            file.example_series,
            sorted(reading.values)[-2:],
            f"{copy.retrieved_at:%Y-%m-%d}",
        )
        assert result.values
        print(f"{file.file_id}: modified {copy.last_modified}, {copy.size:,} bytes")
        for value in result.values:
            print(f"  {result.title}: {value.period} = {value.value} {result.units}")


asyncio.run(main())
