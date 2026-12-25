"""Small copies of Census's indicator files, in their layout, read on 2026-12-25.

The headline figures for October and November 2026 are the ones in the releases of
2026-12-16 (retail) and 2026-12-17 (housing). Values marked "made up" are not real.
"""

import io
import zipfile

from unitedstats.census.indicators import URL


def _pack(program, text):
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as archive:
        archive.writestr("/README", "How the file is laid out")
        archive.writestr(f"{program}-mf.csv", text)
    return packed.getvalue()


def _file(categories, kinds, errors, places, periods, updated, data):
    return f"""CATEGORIES
cat_idx,cat_code,cat_desc,cat_indent
{categories}


DATA TYPES
dt_idx,dt_code,dt_desc,dt_unit
{kinds}


ERROR TYPES
et_idx,err_code,err_desc,err_unit
{errors}


GEO LEVELS
geo_idx,geo_code,geo_desc
{places}


TIME PERIODS
per_idx,per_name
{periods}


NOTES
"NA = Not available.  Z = Estimates round to zero."


DATA UPDATED ON
{updated}

DATA
per_idx,cat_idx,dt_idx,et_idx,geo_idx,is_adj,val
{data}
"""


MONTHS = "1,Nov-2025\n2,Oct-2026\n3,Nov-2026\n4,Dec-2026"
RETAIL = '1,44X72,"44X72: Retail Trade and Food Services",0\n2,454,"454: Nonstore Retailers",0'
NATION = '1,US,"U.S. Total"'
# Levels but the newest, and everything not adjusted, are made up.
MARTS = _file(
    RETAIL,
    '1,SM,"Sales - Monthly",MLN$\n2,MPCSM,"Sales - Monthly Percent Change",PCT',
    '1,E_SM,"CV of Sales - Monthly",PCT\n'
    '2,E_MPCSM,"SE of Sales - Monthly Percent Change",PCT',
    NATION,
    MONTHS,
    "Wednesday, 16-Dec-26 07:30:39 EST",
    "1,1,1,0,1,1,704990\n2,1,1,0,1,1,748700\n3,1,1,0,1,1,748700\n"
    "3,1,1,0,1,0,760100\n2,1,2,0,1,1,0.3\n3,1,2,0,1,1,Z\n3,1,0,1,1,1,0.5\n"
    "3,1,0,2,1,1,0.2\n3,2,1,0,1,1,131000",
)
MRTS = _file(
    RETAIL,
    '1,SM,"Sales - Monthly",MLN$\n2,IR,"Inventories/Sales Ratio",RATIO',
    '1,E_SM,"CV of Sales - Monthly",PCT',
    NATION,
    MONTHS,
    "Wednesday, 16-Dec-26 10:00:39 EST",
    "1,2,1,0,1,0,120000\n2,2,1,0,1,0,(S)\n2,1,2,0,1,1,1.30",  # made up
)
RESCONST = _file(
    '4,ASTARTS,"Annual Rate for Housing Units Started",0\n'
    '5,STARTS,"Housing Units Started",0',
    '1,TOTAL,"Total Units",K',
    '1,E_TOTAL,"Relative Standard Error for Total Units",PCT',
    '1,US,"United States"\n2,NO,"Northeast"',
    MONTHS,
    "Thursday, 17-Dec-26 08:30:39 EST",
    "1,4,1,0,1,1,1319\n2,4,1,0,1,1,1282\n3,4,1,0,1,1,1191\n"
    "3,5,1,0,1,0,90.6\n2,5,1,0,1,0,110\n3,5,1,0,2,0,9.1\n3,5,0,1,1,0,6",  # errors, region and October made up
)
VIP = _file(
    '1,XXXX,"Total Construction",0\n20,AXXXX,"Annual Rate for Total Construction",0',
    '1,T,"Total Construction",MLN$\n4,MPCT,"Monthly Percent Change for Total Construction",PCT',
    '1,E_T,"Relative Standard Error for Total Construction",PCT',
    NATION,
    "1,Sep-2026\n2,Oct-2026",
    "Tuesday, 01-Dec-26 09:00:39 EST",
    "2,1,1,0,1,0,190000\n2,20,1,0,1,1,2170000\n2,1,4,0,1,1,-0.2",  # made up
)
HV = _file(
    '1,RATE,"Rate",0\n2,ESTIMATE,"Housing Inventory Estimate",0',
    '3,HOR,"Homeownership Rate",PCT\n4,SAHOR,"Seasonally Adjusted Homeownership Rate",PCT',
    '1,E_HOR,"Confidence Interval for Homeownership Rate",PCT',
    '1,US,"United States"\n2,NE,"Northeast"',
    "1,Q2-2026\n2,Q3-2026\n3,Q4-2026",
    "Wednesday, 28-Oct-26 09:02:12 EDT",
    "1,1,3,0,1,0,65.0\n2,1,3,0,1,0,65.3\n2,1,0,1,1,0,0.5\n2,1,4,0,1,1,65.2\n2,1,3,0,2,0,62.0",  # made up
)
FILES = {
    URL + program: _pack(program, text)
    for program, text in {
        "MARTS": MARTS,
        "MRTS": MRTS,
        "RESCONST": RESCONST,
        "VIP": VIP,
        "HV": HV,
    }.items()
}
