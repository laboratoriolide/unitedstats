"""Real replies of the HMDA Data Browser API, read on 2026-12-25, and a stand-in for it.

Each line is a cell: the action taken, the group if there is one, the count and the sum
of the amounts. The API answers the same as JSON.
"""

import json
from datetime import UTC, datetime

from unitedstats.core.errors import NotFound, UpstreamError
from unitedstats.hmda.constants import BASE

READ_ON = datetime(2026, 12, 25, tzinfo=UTC)

# (place, year, group) -> cells
CELLS = {
    ("nationwide", 2022, ""): """
4 | 2233245 | 837135525000.0
2 | 420518 | 117767630000.0
3 | 2525024 | 558285070000.0
1 | 8416071 | 2846023205000.0
5 | 747635 | 425879995000.0
""",
    ("nationwide", 2023, ""): """
2 | 310898 | 81384350000.0
4 | 1468108 | 489072340000.0
5 | 536137 | 120583875000.0
1 | 5710399 | 1776569595000.0
3 | 2037094 | 636800290000.0
""",
    ("nationwide", 2024, ""): """
2 | 361232 | 95148540000.0
1 | 6197085 | 2041219935000.0
3 | 2103462 | 444673410000.0
5 | 581940 | 134570370000.0
4 | 1538273 | 536222855000.0
""",
    ("nationwide", 2025, ""): """
1 | 6827891 | 2407172115000.0
2 | 417961 | 109225475000.0
3 | 2115090 | 1500516530000.0
5 | 695006 | 183747290000.0
4 | 1710723 | 646938105000.0
""",
    ("nationwide", 2024, "races"): """
1 | American Indian or Alaska Native | 36883 | 8889175000.0
1 | Black or African American | 450897 | 114568735000.0
1 | Asian | 392056 | 180948500000.0
1 | White | 4120886 | 1137458230000.0
1 | Native Hawaiian or Other Pacific Islander | 12058 | 3687980000.0
1 | Race Not Available | 1025046 | 537228630000.0
2 | American Indian or Alaska Native | 2885 | 526045000.0
1 | 2 or more minority races | 12673 | 3916015000.0
1 | Joint | 145735 | 54300845000.0
1 | Free Form Text Only | 851 | 221825000.0
2 | Asian | 21260 | 8427140000.0
2 | Black or African American | 32070 | 7193090000.0
2 | Native Hawaiian or Other Pacific Islander | 888 | 197220000.0
2 | White | 219461 | 51907815000.0
2 | 2 or more minority races | 871 | 173025000.0
2 | Joint | 6381 | 2103095000.0
2 | Free Form Text Only | 45 | 7695000.0
3 | American Indian or Alaska Native | 23390 | 3619460000.0
2 | Race Not Available | 77371 | 24613415000.0
3 | Asian | 111668 | 33501210000.0
3 | Black or African American | 279494 | 46741490000.0
3 | Native Hawaiian or Other Pacific Islander | 8172 | 1516720000.0
3 | 2 or more minority races | 8311 | 1486175000.0
3 | White | 1210530 | 223305550000.0
3 | Free Form Text Only | 1288 | 184540000.0
3 | Joint | 36948 | 8416400000.0
3 | Race Not Available | 423661 | 125901865000.0
4 | American Indian or Alaska Native | 11857 | 2966115000.0
4 | Black or African American | 150274 | 39715490000.0
4 | White | 898215 | 275548865000.0
4 | Asian | 110748 | 55137040000.0
4 | 2 or more minority races | 4187 | 1262725000.0
4 | Joint | 33286 | 13481820000.0
4 | Free Form Text Only | 380 | 87220000.0
5 | Asian | 38505 | 13848295000.0
4 | Race Not Available | 325604 | 146850210000.0
5 | American Indian or Alaska Native | 6735 | 1154765000.0
5 | Black or African American | 64793 | 13182925000.0
5 | White | 330487 | 70782295000.0
5 | Native Hawaiian or Other Pacific Islander | 1840 | 402950000.0
4 | Native Hawaiian or Other Pacific Islander | 3722 | 1173370000.0
5 | 2 or more minority races | 1831 | 386505000.0
5 | Joint | 10590 | 2980120000.0
5 | Race Not Available | 126747 | 31777285000.0
5 | Free Form Text Only | 412 | 55230000.0
""",
    ("nationwide", 2023, "loan_purposes"): """
1 | 32 | 648770 | 162613530000.0
1 | 2 | 608271 | 69672795000.0
1 | 1 | 3452630 | 1281895400000.0
1 | 4 | 563867 | 79666635000.0
1 | 5 | 1152 | 3893580000.0
1 | 31 | 435709 | 178827655000.0
2 | 1 | 162281 | 53404235000.0
2 | 2 | 40675 | 4017175000.0
2 | 31 | 24592 | 8179540000.0
2 | 32 | 40623 | 10770065000.0
2 | 4 | 42635 | 4391455000.0
3 | 1 | 639352 | 170877850000.0
2 | 5 | 92 | 621880000.0
3 | 2 | 424212 | 45103090000.0
3 | 31 | 168344 | 50614050000.0
3 | 4 | 480705 | 287960575000.0
3 | 32 | 323745 | 78333155000.0
4 | 1 | 850086 | 328822450000.0
3 | 5 | 736 | 3911570000.0
4 | 2 | 94705 | 13080325000.0
4 | 31 | 108396 | 45418190000.0
4 | 32 | 293183 | 80519575000.0
4 | 4 | 121300 | 18833440000.0
4 | 5 | 438 | 2398360000.0
5 | 1 | 193069 | 52823105000.0
5 | 32 | 144884 | 37172320000.0
5 | 31 | 53462 | 14550260000.0
5 | 2 | 64403 | 7099465000.0
5 | 5 | 150 | 26660000.0
5 | 4 | 80169 | 8912065000.0
""",
    ("states=TX", 2024, ""): """
2 | 31077 | 8653125000.0
3 | 184473 | 40674095000.0
4 | 140354 | 49545770000.0
1 | 494656 | 173350020000.0
5 | 55864 | 11952510000.0
""",
    ("states=TX", 2024, "races"): """
2 | Asian | 2419 | 959855000.0
2 | Black or African American | 2812 | 772180000.0
2 | Native Hawaiian or Other Pacific Islander | 58 | 12740000.0
5 | Asian | 4817 | 1714405000.0
5 | 2 or more minority races | 162 | 29460000.0
1 | Free Form Text Only | 114 | 28430000.0
3 | Race Not Available | 38973 | 13134745000.0
1 | Native Hawaiian or Other Pacific Islander | 890 | 231480000.0
4 | Joint | 3326 | 1207510000.0
3 | 2 or more minority races | 689 | 126555000.0
2 | Free Form Text Only | 7 | 1045000.0
5 | Joint | 1105 | 281575000.0
5 | American Indian or Alaska Native | 766 | 110170000.0
3 | White | 104656 | 18715000000.0
4 | Asian | 14040 | 5741760000.0
5 | Native Hawaiian or Other Pacific Islander | 133 | 21795000.0
5 | White | 31735 | 6002335000.0
1 | Asian | 49821 | 19704255000.0
1 | 2 or more minority races | 1352 | 421880000.0
1 | American Indian or Alaska Native | 4290 | 1089580000.0
4 | Race Not Available | 29904 | 14939520000.0
3 | Joint | 3623 | 794125000.0
4 | White | 77220 | 22994400000.0
2 | American Indian or Alaska Native | 275 | 56855000.0
4 | 2 or more minority races | 402 | 128550000.0
1 | White | 298200 | 88092970000.0
2 | White | 18422 | 4581040000.0
1 | Joint | 13181 | 4648625000.0
5 | Black or African American | 5339 | 1101995000.0
4 | American Indian or Alaska Native | 1401 | 344355000.0
5 | Race Not Available | 11757 | 2687315000.0
4 | Free Form Text Only | 63 | 12625000.0
3 | Black or African American | 21412 | 4102440000.0
4 | Black or African American | 13725 | 4102065000.0
5 | Free Form Text Only | 50 | 3460000.0
1 | Black or African American | 39790 | 12044400000.0
2 | Race Not Available | 6384 | 2049800000.0
3 | American Indian or Alaska Native | 2475 | 398585000.0
1 | Race Not Available | 87018 | 47088400000.0
3 | Native Hawaiian or Other Pacific Islander | 746 | 99320000.0
2 | Joint | 624 | 202050000.0
4 | Native Hawaiian or Other Pacific Islander | 273 | 74985000.0
2 | 2 or more minority races | 76 | 17560000.0
3 | Free Form Text Only | 185 | 24535000.0
3 | Asian | 11714 | 3278790000.0
""",
    ("counties=48201", 2024, ""): """
2 | 3641 | 1039925000.0
3 | 24451 | 6872995000.0
4 | 18060 | 6569920000.0
1 | 58870 | 21074580000.0
5 | 6281 | 1309075000.0
""",
    ("msamds=26420", 2024, ""): """
2 | 7398 | 2114720000.0
3 | 46702 | 11514840000.0
4 | 34008 | 11939570000.0
1 | 114808 | 39247400000.0
5 | 12500 | 2582000000.0
""",
    ("msamds=31080", 2024, ""): """
2 | 0 | 0.0
3 | 0 | 0.0
4 | 0 | 0.0
1 | 0 | 0.0
5 | 0 | 0.0
""",
    ("counties=09001", 2024, ""): """
2 | 0 | 0.0
3 | 0 | 0.0
4 | 0 | 0.0
1 | 0 | 0.0
5 | 0 | 0.0
""",
    ("counties=09001", 2023, ""): """
2 | 597 | 333535000.0
3 | 4975 | 1539075000.0
4 | 3461 | 2007385000.0
1 | 14326 | 7556690000.0
5 | 1362 | 513400000.0
""",
    ("counties=48301", 2024, "races"): """
2 | Asian | 0 | 0.0
2 | Black or African American | 0 | 0.0
2 | Native Hawaiian or Other Pacific Islander | 0 | 0.0
5 | Asian | 0 | 0.0
5 | 2 or more minority races | 0 | 0.0
1 | Free Form Text Only | 0 | 0.0
3 | Race Not Available | 0 | 0.0
1 | Native Hawaiian or Other Pacific Islander | 0 | 0.0
4 | Joint | 0 | 0.0
3 | 2 or more minority races | 0 | 0.0
2 | Free Form Text Only | 0 | 0.0
5 | Joint | 0 | 0.0
5 | American Indian or Alaska Native | 0 | 0.0
3 | White | 0 | 0.0
4 | Asian | 0 | 0.0
5 | Native Hawaiian or Other Pacific Islander | 0 | 0.0
5 | White | 0 | 0.0
1 | Asian | 0 | 0.0
1 | 2 or more minority races | 0 | 0.0
1 | American Indian or Alaska Native | 0 | 0.0
4 | Race Not Available | 0 | 0.0
3 | Joint | 0 | 0.0
4 | White | 0 | 0.0
2 | American Indian or Alaska Native | 0 | 0.0
4 | 2 or more minority races | 0 | 0.0
1 | White | 1 | 175000.0
2 | White | 0 | 0.0
1 | Joint | 0 | 0.0
5 | Black or African American | 0 | 0.0
4 | American Indian or Alaska Native | 0 | 0.0
5 | Race Not Available | 0 | 0.0
4 | Free Form Text Only | 0 | 0.0
3 | Black or African American | 0 | 0.0
4 | Black or African American | 0 | 0.0
5 | Free Form Text Only | 0 | 0.0
1 | Black or African American | 0 | 0.0
2 | Race Not Available | 0 | 0.0
3 | American Indian or Alaska Native | 0 | 0.0
1 | Race Not Available | 1 | 325000.0
3 | Native Hawaiian or Other Pacific Islander | 0 | 0.0
2 | Joint | 0 | 0.0
4 | Native Hawaiian or Other Pacific Islander | 0 | 0.0
2 | 2 or more minority races | 0 | 0.0
3 | Free Form Text Only | 0 | 0.0
3 | Asian | 0 | 0.0
""",
}


def reply(place: str, year: int, by: str = "") -> dict:
    cells = []
    for line in CELLS[place, year, by].strip().splitlines():
        action, *group, count, amount = line.split(" | ")
        cell = {"count": int(count), "sum": float(amount), "actions_taken": action}
        cells.append(cell | ({by: group[0]} if by else {}))
    return {"parameters": {}, "aggregations": cells, "servedFrom": "cache"}


class Api:
    """Takes the place of get_json, and keeps the requests."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, int, str]] = []

    async def get(self, url: str, params: dict[str, str]) -> dict:
        kinds = [k for k in ("states", "counties", "msamds") if k in params]
        assert url == f"{BASE}{'' if kinds else '/nationwide'}/aggregations"
        place = f"{kinds[0]}={params[kinds[0]]}" if kinds else "nationwide"
        filters = [k for k in params if k not in ("years", "actions_taken", *kinds)]
        # The API refuses a third filter.
        assert len(filters) <= 1 and params["actions_taken"] == "1,2,3,4,5"
        key = (place, int(params["years"]), filters[0] if filters else "")
        self.asked.append(key)
        if key[1] > 2025:
            raise UpstreamError(f"{url} returned HTTP 400.")
        if key not in CELLS:
            raise NotFound(f"{url} returned HTTP 404.")
        return json.loads(json.dumps(reply(*key)))
