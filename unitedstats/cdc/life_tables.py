"""Life expectancy figures copied from CDC's reports.

data.cdc.gov stops at 2018 for the nation and at 2021 for the states. CDC publishes the
later years in reports, on a site that refuses programs, and in Excel files on
ftp.cdc.gov, whose robots.txt closes it to programs. So these were copied from the
reports, which are in the public domain. Add a year when CDC publishes it: the nation's
come out in December or January, and the states' some months later.
"""

from typing import NamedTuple

COPIED_ON = "2026-12-25"


class Report(NamedTuple):
    title: str
    url: str


_BRIEFS = "https://www.cdc.gov/nchs/data/databriefs/"
NATION_REPORTS = {
    2018: Report(
        "Death Rates and Life Expectancy at Birth", "https://data.cdc.gov/d/w9j2-ggv5"
    ),
    2019: Report(
        "U.S. State Life Expectancy by Sex, 2019", "https://data.cdc.gov/d/ncvk-7amm"
    ),
    2020: Report(
        "U.S. State Life Expectancy by Sex, 2020", "https://data.cdc.gov/d/ss2j-8ajj"
    ),
    2021: Report(
        "U.S. State Life Tables, 2021",
        "https://www.cdc.gov/nchs/data/nvsr/nvsr73/nvsr73-07.pdf",
    ),
    2022: Report("Mortality in the United States, 2023", f"{_BRIEFS}db521.pdf"),
    2023: Report("Mortality in the United States, 2024", f"{_BRIEFS}db548.pdf"),
    2024: Report("Mortality in the United States, 2025", f"{_BRIEFS}db581.pdf"),
    2025: Report("Mortality in the United States, 2025", f"{_BRIEFS}db581.pdf"),
}
# Both sexes, male, female. 2018 is also on data.cdc.gov; the state tables need it.
NATION_YEARS = {
    2018: (78.7, 76.2, 81.2),
    2019: (78.8, 76.3, 81.4),
    2020: (77.0, 74.2, 79.9),
    2021: (76.4, 73.5, 79.3),
    2022: (77.5, 74.8, 80.2),
    2023: (78.4, 75.8, 81.1),
    2024: (79.0, 76.5, 81.4),
    2025: (79.3, 76.8, 81.8),
}

STATE_REPORTS = {
    2022: Report(
        "U.S. State Life Tables, 2022",
        "https://www.cdc.gov/nchs/data/nvsr/nvsr74/nvsr74-12.pdf",
    ),
    2023: Report(
        "U.S. State Life Tables: Methodology, 2023",
        "https://www.cdc.gov/nchs/data/nvss/2023-us-state-life-tables-methodology.pdf",
    ),
    2024: Report(
        "U.S. State Life Tables: Methodology, 2024",
        "https://www.cdc.gov/nchs/data/nvss/2024-us-state-life-tables-methodology.pdf",
    ),
}
# In the order printed, highest first. State, then the life expectancy and its standard
# error for both sexes, for men and for women.
_PRINTED = {
    2022: """
Hawaii|80.0|0.120|77.1|0.174|83.0|0.160
Massachusetts|79.8|0.050|77.4|0.074|82.2|0.065
New Jersey|79.6|0.044|77.1|0.064|82.0|0.057
New York|79.5|0.031|76.9|0.045|82.1|0.041
Connecticut|79.4|0.073|76.8|0.108|82.1|0.094
California|79.3|0.022|76.7|0.032|82.1|0.029
Minnesota|79.3|0.058|77.0|0.084|81.6|0.078
Rhode Island|79.2|0.129|76.6|0.192|81.8|0.163
Utah|79.0|0.076|77.3|0.111|80.9|0.102
New Hampshire|78.7|0.115|76.5|0.169|81.0|0.150
Colorado|78.5|0.059|76.1|0.086|81.0|0.079
Idaho|78.4|0.100|76.4|0.145|80.6|0.136
Washington|78.4|0.050|76.1|0.072|80.9|0.067
Nebraska|78.3|0.101|76.0|0.144|80.7|0.136
Vermont|78.3|0.182|75.8|0.260|80.8|0.250
Wisconsin|78.1|0.059|75.7|0.086|80.7|0.079
North Dakota|77.9|0.170|75.4|0.240|80.8|0.230
Iowa|77.9|0.078|75.6|0.112|80.4|0.106
Florida|77.9|0.032|75.2|0.046|80.7|0.042
Maryland|77.8|0.059|75.1|0.086|80.5|0.077
Oregon|77.7|0.069|75.2|0.101|80.4|0.091
Illinois|77.5|0.041|74.9|0.059|80.3|0.054
Virginia|77.5|0.049|75.0|0.070|79.9|0.065
Pennsylvania|77.3|0.040|74.7|0.058|79.9|0.054
South Dakota|77.3|0.162|75.2|0.228|79.5|0.227
Montana|77.3|0.142|74.9|0.205|80.0|0.190
Texas|77.1|0.026|74.6|0.038|79.8|0.035
Wyoming|76.8|0.194|74.6|0.280|79.3|0.261
Michigan|76.8|0.046|74.3|0.067|79.3|0.062
Arizona|76.7|0.056|73.7|0.082|79.9|0.074
Maine|76.6|0.130|73.9|0.190|79.6|0.172
District of Columbia|76.6|0.189|73.3|0.275|79.6|0.252
Delaware|76.5|0.152|73.6|0.225|79.5|0.198
Kansas|76.5|0.085|74.1|0.123|78.9|0.115
Nevada|76.4|0.08|74.0|0.115|79.1|0.108
Georgia|75.9|0.045|73.1|0.066|78.6|0.059
North Carolina|75.9|0.046|73.0|0.067|78.7|0.061
Alaska|75.8|0.181|73.7|0.255|78.3|0.249
Ohio|75.6|0.043|73.0|0.063|78.3|0.058
Indiana|75.4|0.057|72.7|0.083|78.2|0.077
Missouri|75.2|0.061|72.5|0.088|78.1|0.081
South Carolina|75.1|0.067|72.2|0.098|78.1|0.088
New Mexico|74.5|0.112|71.2|0.162|78.1|0.147
Arkansas|73.9|0.087|71.3|0.124|76.6|0.118
Oklahoma|73.8|0.074|71.3|0.106|76.5|0.101
Tennessee|73.8|0.057|70.9|0.083|76.9|0.075
Alabama|73.8|0.067|70.8|0.099|77.0|0.089
Louisiana|73.8|0.073|70.6|0.106|77.2|0.096
Kentucky|73.6|0.070|71.1|0.100|76.2|0.094
Mississippi|72.6|0.091|69.5|0.133|75.7|0.121
West Virginia|72.2|0.117|69.5|0.167|75.1|0.159
""",
    2023: """
New Jersey|80.6|0.044|78.3|0.065|83.0|0.057
Hawaii|80.6|0.120|77.7|0.174|83.8|0.159
Massachusetts|80.5|0.049|78.2|0.073|82.9|0.064
New York|80.4|0.031|78.0|0.045|83.0|0.041
Connecticut|80.4|0.072|77.9|0.107|82.9|0.093
California|80.2|0.022|77.7|0.033|83.0|0.029
Minnesota|80.0|0.058|77.9|0.083|82.2|0.078
Rhode Island|79.7|0.132|77.3|0.192|82.0|0.177
Utah|79.6|0.076|77.7|0.111|81.5|0.102
New Hampshire|79.4|0.113|77.3|0.166|81.7|0.149
Colorado|79.3|0.059|76.8|0.086|81.9|0.076
Idaho|79.2|0.100|77.1|0.147|81.4|0.133
Vermont|79.0|0.176|76.4|0.269|81.7|0.216
Washington|79.0|0.051|76.5|0.075|81.6|0.068
Wisconsin|78.9|0.059|76.6|0.085|81.3|0.079
North Dakota|78.8|0.165|76.2|0.233|81.6|0.225
Florida|78.8|0.031|76.1|0.046|81.6|0.041
Nebraska|78.7|0.100|76.5|0.143|81.0|0.135
Maryland|78.7|0.059|76.0|0.087|81.4|0.077
Illinois|78.6|0.041|76.0|0.060|81.4|0.053
Iowa|78.6|0.078|76.3|0.113|81.1|0.103
Virginia|78.5|0.048|76.1|0.071|80.9|0.064
South Dakota|78.4|0.157|76.3|0.222|80.7|0.218
Pennsylvania|78.3|0.040|75.8|0.058|80.9|0.052
Montana|78.3|0.140|76.3|0.202|80.3|0.190
Oregon|78.2|0.070|75.5|0.104|81.1|0.091
Texas|78.1|0.026|75.7|0.038|80.7|0.034
Arizona|77.9|0.055|75.1|0.081|80.9|0.073
Wyoming|77.8|0.190|75.8|0.277|80.0|0.252
Michigan|77.8|0.046|75.4|0.067|80.3|0.061
Maine|77.8|0.125|75.2|0.186|80.4|0.161
Delaware|77.7|0.149|74.9|0.223|80.5|0.193
Kansas|77.6|0.085|75.3|0.122|80.1|0.115
Nevada|77.3|0.083|74.6|0.121|80.4|0.109
District of Columbia|77.3|0.198|74.4|0.293|80.0|0.265
Georgia|76.9|0.045|74.3|0.066|79.5|0.059
Ohio|76.8|0.043|74.2|0.063|79.5|0.057
North Carolina|76.8|0.046|74.1|0.067|79.6|0.060
Indiana|76.6|0.056|74.0|0.082|79.3|0.075
Missouri|76.5|0.060|73.8|0.087|79.4|0.079
Alaska|76.3|0.184|73.9|0.256|79.0|0.257
South Carolina|76.2|0.066|73.3|0.098|79.1|0.087
New Mexico|75.7|0.111|72.3|0.162|79.3|0.146
Oklahoma|75.1|0.075|72.6|0.107|77.7|0.101
Tennessee|74.9|0.057|72.0|0.084|77.8|0.075
Arkansas|74.8|0.087|72.1|0.125|77.6|0.117
Louisiana|74.8|0.073|71.5|0.107|78.1|0.095
Kentucky|74.6|0.070|72.1|0.100|77.3|0.095
Alabama|74.6|0.068|71.5|0.101|77.7|0.089
West Virginia|73.9|0.116|71.2|0.166|76.7|0.156
Mississippi|73.8|0.092|70.7|0.134|76.9|0.121
""",
    2024: """
New Jersey|81.2|0.042|79.0|0.062|83.4|0.055
Massachusetts|81.1|0.048|79.1|0.070|83.1|0.064
New York|81.0|0.030|78.7|0.045|83.5|0.040
Hawaii|80.9|0.116|78.2|0.168|83.9|0.155
Connecticut|80.9|0.071|78.5|0.104|83.2|0.093
California|80.8|0.022|78.5|0.032|83.5|0.029
Rhode Island|80.3|0.126|78.0|0.184|82.6|0.167
Minnesota|80.3|0.056|78.2|0.082|82.4|0.075
New Hampshire|79.9|0.111|77.8|0.164|82.2|0.145
Utah|79.9|0.075|78.3|0.109|81.6|0.100
Colorado|79.7|0.058|77.6|0.084|82.1|0.077
Idaho|79.6|0.097|77.6|0.143|81.7|0.128
Washington|79.6|0.050|77.3|0.072|82.0|0.066
Wisconsin|79.5|0.057|77.4|0.083|81.7|0.078
Florida|79.4|0.030|77.0|0.044|82.1|0.040
Maryland|79.2|0.057|76.8|0.084|81.7|0.074
Illinois|79.2|0.040|76.8|0.058|81.7|0.053
Vermont|79.2|0.184|76.8|0.266|81.6|0.248
Virginia|79.1|0.047|77.0|0.069|81.3|0.063
Nebraska|79.0|0.099|76.9|0.142|81.2|0.135
Pennsylvania|79.0|0.039|76.6|0.056|81.4|0.052
North Dakota|78.9|0.163|76.6|0.234|81.5|0.221
Iowa|78.8|0.076|76.6|0.110|81.1|0.103
Oregon|78.7|0.070|76.2|0.102|81.3|0.093
Texas|78.6|0.025|76.3|0.037|81.1|0.034
District of Columbia|78.4|0.191|75.2|0.282|81.5|0.250
Michigan|78.4|0.045|76.1|0.066|80.7|0.059
Delaware|78.3|0.146|75.8|0.216|80.8|0.194
South Dakota|78.3|0.159|75.8|0.231|81.0|0.213
Maine|78.2|0.122|75.7|0.179|80.9|0.161
Arizona|78.2|0.054|75.7|0.079|81.0|0.072
Montana|78.2|0.141|75.8|0.205|80.7|0.187
Kansas|78.0|0.083|75.9|0.120|80.2|0.113
Wyoming|77.8|0.191|76.0|0.271|79.7|0.263
Nevada|77.7|0.081|75.1|0.118|80.7|0.108
North Carolina|77.6|0.044|75.1|0.065|80.1|0.058
Ohio|77.5|0.042|75.2|0.061|79.8|0.056
Georgia|77.4|0.043|74.9|0.064|80.0|0.057
Indiana|77.2|0.055|74.7|0.081|79.7|0.073
Missouri|76.9|0.059|74.5|0.086|79.5|0.078
Alaska|76.8|0.182|74.5|0.259|79.4|0.249
South Carolina|76.8|0.065|74.0|0.096|79.6|0.086
New Mexico|76.3|0.109|73.2|0.159|79.6|0.144
Tennessee|75.6|0.055|73.1|0.080|78.2|0.073
Louisiana|75.5|0.071|72.5|0.104|78.6|0.094
Kentucky|75.5|0.067|73.0|0.097|78.0|0.090
Arkansas|75.3|0.085|72.7|0.122|77.9|0.115
Oklahoma|75.3|0.074|72.8|0.107|77.8|0.099
Alabama|75.2|0.067|72.2|0.098|78.3|0.087
West Virginia|74.8|0.113|72.6|0.163|77.1|0.153
Mississippi|73.9|0.092|70.7|0.133|77.2|0.123
""",
}


def _parse(printed: str) -> dict[str, tuple[float, ...]]:
    lines = [line.split("|") for line in printed.strip().splitlines()]
    return {name: tuple(map(float, values)) for name, *values in lines}


STATE_YEARS = {year: _parse(printed) for year, printed in _PRINTED.items()}
