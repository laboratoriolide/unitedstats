"""Do Census's economic indicator files answer cloud machines, and how are they laid out?"""

import asyncio
import csv
import io
import zipfile
from collections import defaultdict

from unitedstats.core.http import get_file

URL = "https://www.census.gov/econ_getzippedfile/?programCode="


async def main() -> None:
    for code in ("MARTS", "MRTS", "RESCONST", "VIP", "HV"):
        got = await get_file(URL + code)
        archive = zipfile.ZipFile(io.BytesIO(got.content))
        print(f"\n######## {code}", len(got.content), got.last_modified)
        print([(i.filename, i.file_size) for i in archive.infolist()])
        raw = archive.read(archive.namelist()[0])
        for encoding in ("utf-8", "cp1252"):
            try:
                text = raw.decode(encoding)
                print("encoding", encoding, raw[:3])
                break
            except UnicodeDecodeError:
                pass
        text = text.replace("\r\n", "\n")
        head, _, data = text.partition("\nDATA\n")
        if code == "MARTS":
            print(archive.read("/README").decode("utf-8", "replace"))
        print("\n".join(l for l in head.splitlines() if not l[:1].isdigit() or len(l) > 9)[:9000])
        rows = list(csv.reader(io.StringIO(data.strip())))
        print("data heading", rows[0], len(rows), "last row", rows[-1])
        periods = dict(
            r[:2] for r in csv.reader(io.StringIO(head.partition("TIME PERIODS")[2])) if len(r) == 2 and r[0].isdigit()
        )
        print("period names", list(periods.items())[:2], list(periods.items())[-2:])
        seen = defaultdict(list)
        odd = defaultdict(int)
        for r in rows[1:]:
            if len(r) < 7:
                odd["short row " + str(r)] += 1
                continue
            seen[tuple(r[1:6])].append(int(r[0]))
            try:
                float(r[6])
            except ValueError:
                odd[r[6]] += 1
        print("not numbers", dict(odd))
        for key, value in sorted(seen.items(), key=lambda kv: [int(x) for x in kv[0]]):
            if code in ("MRTS", "VIP") and key[2] != "0":
                continue
            print("cat,dt,et,geo,adj", *key, "n", len(value), len(set(value)), min(value), max(value))


asyncio.run(main())
