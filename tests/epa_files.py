"""Rows cut from EPA's yearly files, as downloaded on 2026-12-25, and the list of files."""

import io
import zipfile

from unitedstats.epa.constants import FILE_LIST, FOLDER

NUMBERS = (
    '"Year","Days with AQI","Good Days","Moderate Days",'
    '"Unhealthy for Sensitive Groups Days","Unhealthy Days","Very Unhealthy Days",'
    '"Hazardous Days","Max AQI","90th Percentile AQI","Median AQI","Days CO",'
    '"Days NO2","Days Ozone","Days PM2.5","Days PM10"'
)
HEADERS = {
    "cbsa": '"CBSA","CBSA Code",' + NUMBERS,
    "county": '"State","County",' + NUMBERS,
}
ROWS = {
    "cbsa_1999": """\
"Ca¤on City, CO","15860",1999,59,57,2,0,0,0,0,85,28,11,0,0,0,0,59
"Houston-The Woodlands-Sugar Land, TX","26420",1999,365,125,140,37,37,26,0,271,185,61,1,73,227,52,12
"Lafayette, LA","29180",1999,365,217,121,24,3,0,0,161,90,44,0,0,281,84,0
"Lafayette-West Lafayette, IN","29200",1999,73,21,51,1,0,0,0,112,86,60,0,0,0,73,0
"Los Angeles-Long Beach-Anaheim, CA","31080",1999,365,15,180,140,29,1,0,203,140,97,11,159,88,104,3
"New York-Newark-Jersey City, NY-NJ-PA","35620",1999,365,62,220,44,25,14,0,232,156,67,4,133,115,113,0
"Phoenix-Mesa-Scottsdale, AZ","38060",1999,365,5,168,170,22,0,0,185,140,101,3,122,218,10,12
"Portland-South Portland, ME","38860",1999,328,272,32,18,5,1,0,209,84,34,0,104,206,0,18
"Portland-Vancouver-Hillsboro, OR-WA","38900",1999,365,196,155,13,1,0,0,162,72,47,43,2,73,246,1
"Washington-Arlington-Alexandria, DC-VA-MD-WV","47900",1999,365,54,222,49,29,11,0,220,156,70,1,43,138,183,0
""",
    "cbsa_2023": """\
"Ca¤on City, CO","15860",2023,163,162,1,0,0,0,0,71,21,12,0,0,0,0,163
"Houston-The Woodlands-Sugar Land, TX","26420",2023,365,36,272,45,11,1,0,205,126,65,0,1,115,229,20
"Lafayette, LA","29180",2023,365,207,157,1,0,0,0,112,64,47,0,0,200,163,2
"Lafayette-West Lafayette, IN","29200",2023,365,236,118,9,1,1,0,206,64,45,0,0,166,199,0
"Los Angeles-Long Beach-Anaheim, CA","31080",2023,365,41,237,52,32,3,0,210,147,67,0,5,150,203,7
"New York-Newark-Jersey City, NY-NJ-PA","35620",2023,365,107,234,17,6,1,0,278,87,56,0,15,101,249,0
"Phoenix-Mesa-Scottsdale, AZ","38060",2023,365,31,249,73,10,1,1,709,126,78,0,0,153,88,124
"Portland-South Portland, ME","38860",2023,365,261,101,3,0,0,0,120,66,41,0,6,200,155,4
"Portland-Vancouver-Hillsboro, OR-WA","38900",2023,365,219,140,4,2,0,0,153,65,43,0,4,156,205,0
"Washington-Arlington-Alexandria, DC-VA-MD-WV","47900",2023,365,158,187,16,3,1,0,222,84,52,0,5,161,198,1
""",
    "cbsa_2024": """\
"Ca¤on City, CO","15860",2024,362,354,8,0,0,0,0,59,29,13,0,0,0,0,362
"Houston-The Woodlands-Sugar Land, TX","26420",2024,366,43,260,46,16,1,0,201,122,63,0,4,134,213,15
"Lafayette, LA","29180",2024,366,179,184,3,0,0,0,108,64,51,0,0,120,246,0
"Lafayette-West Lafayette, IN","29200",2024,366,241,125,0,0,0,0,90,59,44,0,0,201,165,0
"Los Angeles-Long Beach-Anaheim, CA","31080",2024,366,37,195,78,47,9,0,230,164,80,0,1,197,159,9
"New York-Newark-Jersey City, NY-NJ-PA","35620",2024,366,164,178,21,3,0,0,156,93,52,0,18,155,193,0
"Phoenix-Mesa-Scottsdale, AZ","38060",2024,366,25,227,102,9,2,1,337,122,86,0,0,158,83,125
"Portland-South Portland, ME","38860",2024,366,289,76,1,0,0,0,129,58,39,0,1,243,118,4
"Portland-Vancouver-Hillsboro, OR-WA","38900",2024,366,280,80,6,0,0,0,127,61,38,0,2,215,149,0
"Washington-Arlington-Alexandria, DC-VA-MD-WV","47900",2024,366,199,159,8,0,0,0,133,75,49,0,15,192,159,0
""",
    "cbsa_2025": """\
"Ca¤on City, CO","15860",2025,362,338,24,0,0,0,0,77,45,23,0,0,0,263,99
"Houston-The Woodlands-Sugar Land, TX","26420",2025,365,37,282,35,11,0,0,179,112,63,0,1,114,228,22
"Lafayette, LA","29180",2025,365,234,131,0,0,0,0,79,60,46,0,0,169,196,0
"Lafayette-West Lafayette, IN","29200",2025,362,248,113,1,0,0,0,105,62,43,0,0,170,192,0
"Los Angeles-Long Beach-Anaheim, CA","31080",2025,365,39,227,67,31,1,0,201,147,74,0,6,193,151,15
"New York-Newark-Jersey City, NY-NJ-PA","35620",2025,365,154,186,21,4,0,0,161,87,53,0,25,130,210,0
"Phoenix-Mesa-Scottsdale, AZ","38060",2025,365,24,285,43,3,1,9,1215,108,78,0,0,141,76,148
"Portland-South Portland, ME","38860",2025,365,270,89,5,1,0,0,169,63,40,0,0,229,126,10
"Portland-Vancouver-Hillsboro, OR-WA","38900",2025,365,255,108,2,0,0,0,119,63,41,0,0,192,173,0
"Washington-Arlington-Alexandria, DC-VA-MD-WV","47900",2025,365,217,141,5,2,0,0,185,66,47,0,13,185,167,0
""",
    "county_2024": """\
"Alaska","Anchorage ",2024,366,297,69,0,0,0,0,90,55,24,10,0,0,250,106
"Alaska","Fairbanks North Star ",2024,366,213,128,15,8,1,1,325,89,42,0,0,128,233,5
"California","Los Angeles",2024,366,38,195,78,46,9,0,230,164,80,0,1,198,158,9
"Country Of Mexico","SONORA",2024,366,131,216,16,3,0,0,193,92,57,0,0,90,115,161
"District Of Columbia","District of Columbia",2024,366,233,129,4,0,0,0,133,65,45,0,18,191,157,0
"Maryland","Baltimore",2024,366,240,121,5,0,0,0,115,71,45,0,6,218,142,0
"Maryland","Baltimore (City)",2024,365,258,101,6,0,0,0,112,67,42,0,8,198,159,0
"Puerto Rico","Mayagnez",2024,341,341,0,0,0,0,0,39,26,11,0,0,226,115,0
"Texas","Harris",2024,366,50,269,33,13,1,0,201,108,61,0,7,108,235,16
"Virginia","Richmond City",2024,366,290,76,0,0,0,0,79,54,36,0,63,0,303,0
""",
    "county_2025": """\
"Alaska","Anchorage ",2025,365,289,75,1,0,0,0,110,61,26,5,0,0,187,173
"Alaska","Fairbanks North Star ",2025,365,206,139,10,10,0,0,190,85,44,0,0,89,276,0
"California","Los Angeles",2025,365,39,228,66,31,1,0,201,147,74,0,6,193,151,15
"Country Of Mexico","SONORA",2025,365,131,210,19,5,0,0,191,91,55,0,0,136,93,136
"District Of Columbia","District of Columbia",2025,365,241,120,2,2,0,0,185,64,45,0,11,182,172,0
"Maryland","Baltimore",2025,365,236,126,3,0,0,0,129,65,45,0,0,192,173,0
"Maryland","Baltimore (City)",2025,364,248,114,2,0,0,0,136,64,43,0,11,162,191,0
"Puerto Rico","Mayagnez",2025,227,222,1,2,0,1,1,350,21,9,0,0,227,0,0
"Texas","Harris",2025,365,40,287,28,10,0,0,172,101,62,0,1,99,241,24
"Virginia","Richmond City",2025,365,288,77,0,0,0,0,77,54,36,1,82,0,282,0
""",
    "county_2026": """\
"Alaska","Anchorage ",2026,80,76,4,0,0,0,0,71,31,6,0,0,0,0,80
"Alaska","Fairbanks North Star ",2026,90,33,57,0,0,0,0,99,75,54,0,0,0,90,0
"California","Los Angeles",2026,120,23,79,14,3,1,0,204,122,62,0,0,58,57,5
"Country Of Mexico","SONORA",2026,90,23,63,4,0,0,0,135,92,61,0,0,12,36,42
"District Of Columbia","District of Columbia",2026,152,86,65,1,0,0,0,115,66,48,1,7,81,63,0
"Maryland","Baltimore",2026,90,47,43,0,0,0,0,78,69,49,0,2,19,69,0
"Maryland","Baltimore (City)",2026,90,49,41,0,0,0,0,75,65,48,0,8,8,74,0
"Texas","Harris",2026,91,27,63,0,1,0,0,172,78,55,1,2,16,70,2
"Virginia","Richmond City",2026,151,116,35,0,0,0,0,66,57,35,20,25,0,106,0
""",
}
LIST = """\
Filename,Rows,Size,Created
annual_conc_by_monitor_2026.zip,27894,1351,2026-06-25
annual_aqi_by_county_2026.zip,827,15,2026-06-25
annual_aqi_by_cbsa_2025.zip,498,14,2026-06-25
annual_aqi_by_county_2025.zip,985,20,2026-06-25
annual_aqi_by_cbsa_2024.zip,501,14,2026-06-25
annual_aqi_by_county_2024.zip,997,20,2026-06-25
annual_aqi_by_cbsa_2023.zip,499,14,2026-06-25
annual_aqi_by_cbsa_1999.zip,528,16,2026-06-25
"""


def zipped(name: str, rows: str) -> bytes:
    file, _ = name.split("_")
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w") as archive:
        text = f"{HEADERS[file]}\n{rows}"
        archive.writestr(f"annual_aqi_by_{name}.csv", text.encode("utf-8"))
    return content.getvalue()


SERVED = {FILE_LIST: LIST.encode()} | {
    f"{FOLDER}/annual_aqi_by_{name}.zip": zipped(name, rows)
    for name, rows in ROWS.items()
}
