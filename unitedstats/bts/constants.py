"""Datasets, columns and units of the BTS figures, read on data.bts.gov on 2026-12-25.

No key is needed, and robots.txt allows /resource/. www.bts.gov refuses programs, so
nothing here reads it.
"""

from typing import Literal, NamedTuple

BASE = "https://data.bts.gov/resource/"
CACHE_SECONDS = 6 * 60 * 60
# Far above the rows either dataset has: one a month, since 1947 at the earliest.
PAGE_SIZE = 5_000

# Each dataset's own record (data.bts.gov/api/views/crem-w557.json) says so.
LICENCE = (
    "Public domain: both datasets are marked 'Public Domain U.S. Government' "
    "(https://www.usa.gov/government-works)."
)


class Dataset(NamedTuple):
    title: str
    # Its code on data.bts.gov.
    code: str
    # The column with the month.
    date: str

    @property
    def page(self) -> str:
        return f"https://data.bts.gov/d/{self.code}"


STATISTICS = Dataset("Monthly Transportation Statistics", "crem-w557", "date")
# The same monthly counts as in STATISTICS, without its gaps and a month ahead of it.
INDEX = Dataset(
    "Transportation Services Index and Seasonally-Adjusted Transportation Data",
    "bw6n-ddqk",
    "obs_date",
)

Name = Literal[
    "air_passengers",
    "air_passengers_domestic",
    "air_passengers_international",
    "flights_on_time",
    "vehicle_miles",
    "transit_trips",
    "transit_trips_rail",
    "transit_trips_bus",
    "traffic_deaths",
    "traffic_death_rate",
    "gasoline_price",
    "diesel_price",
    "freight_index",
    "passenger_index",
]


class Series(NamedTuple):
    title: str
    dataset: Dataset
    # Columns that are added up. Most series are one.
    fields: tuple[str, ...]
    units: str
    # Who makes the figures. BTS only collects many of them.
    agency: str
    first: int
    # The seasonally adjusted column, where there is one.
    adjusted: str = ""
    # What the column is multiplied by to be in `units`, and the decimals it has then.
    scale: float = 1
    decimals: int = 0
    quarterly: bool = False
    # Whether the months or quarters of a year can be added.
    adds_up: bool = False
    # Whether the only version is seasonally adjusted.
    always_adjusted: bool = False
    # Months after which a newest figure means that the series stopped.
    stale_after: int = 7
    notes: tuple[str, ...] = ()


BTS = "Bureau of Transportation Statistics"
FHWA = "Federal Highway Administration"
FTA = "Federal Transit Administration, National Transit Database"
NHTSA = "National Highway Traffic Safety Administration"
EIA = "U.S. Energy Information Administration"

FLIERS = (
    "Passengers are counted on scheduled flights of U.S. airlines, once for each flight "
    "they board. Foreign airlines are left out."
)
TRIPS = (
    "Transit trips are boardings: a ride with one transfer counts as two. They are "
    "estimates, adjusted for changes in how they are collected, and past months are "
    "revised."
)
MILES = (
    "Vehicle miles are estimates from about 5,000 traffic counters. The newest month is "
    "preliminary, and the Federal Highway Administration revises the one before."
)
CRASHES = (
    "Traffic deaths come from the National Highway Traffic Safety Administration (NHTSA). "
    "Its newest quarters are statistical projections, not counts: in its report of "
    "November 2026, all of 2025 and 2026 were. BTS adds them late, so NHTSA may have "
    "published or revised a quarter since."
)
PUMP = (
    "Pump prices are national averages with taxes, in dollars of each month, not adjusted "
    "for inflation."
)
SERVICES = (
    "The index has 2000 = 100. It measures the output of for-hire transportation, so "
    "people driving their own cars are not in it. BTS revises past months."
)

# Titles, columns and units are those of the datasets. `first` is the first whole year.
SERIES: dict[Name, Series] = {
    "air_passengers": Series(
        "Airline passengers, domestic and international",
        INDEX, ("enplane",), "Passengers", BTS, 2000,
        adjusted="enplane_d11", scale=1000, adds_up=True, notes=(FLIERS,),
    ),
    "air_passengers_domestic": Series(
        "Airline passengers on domestic flights",
        INDEX, ("enplane_d",), "Passengers", BTS, 2000,
        adjusted="enplane_d_d11", scale=1000, adds_up=True, notes=(FLIERS,),
    ),
    "air_passengers_international": Series(
        "Airline passengers on international flights",
        INDEX, ("enplane_i",), "Passengers", BTS, 2000,
        adjusted="enplane_i_d11", scale=1000, adds_up=True, notes=(FLIERS,),
    ),
    "flights_on_time": Series(
        "Flights of U.S. marketing air carriers that were on time",
        STATISTICS, ("u_s_marketing_air_carriers_on_time_performance_percent",),
        "Percent of flights", BTS, 2018, scale=100, decimals=1,
        notes=(
            (
                "On time is less than 15 minutes after schedule. BTS's dataset does not "
                "say how canceled flights are counted."
            ),
        ),
    ),
    "vehicle_miles": Series(
        "Vehicle miles traveled on all roads",
        INDEX, ("vmt",), "Miles", FHWA, 2000,
        adjusted="vmt_d11", scale=1e6, adds_up=True, notes=(MILES,),
    ),
    "transit_trips": Series(
        "Trips on public transit",
        STATISTICS,
        (
            "system_use_transit_ridership",
            "system_use_transit_ridership_1",
            "system_use_transit_ridership_2",
        ),
        "Trips", FTA, 2002, adds_up=True, notes=(TRIPS,),
    ),
    "transit_trips_rail": Series(
        "Trips on urban rail: subway, light rail, streetcar and commuter rail",
        STATISTICS, ("system_use_transit_ridership",), "Trips", FTA, 2002,
        adds_up=True, notes=(TRIPS,),
    ),
    "transit_trips_bus": Series(
        "Trips on fixed-route buses",
        STATISTICS, ("system_use_transit_ridership_1",), "Trips", FTA, 2002,
        adds_up=True, notes=(TRIPS,),
    ),
    "traffic_deaths": Series(
        "Deaths in motor vehicle traffic crashes",
        STATISTICS, ("safety_highway_fatalities",), "Deaths", NHTSA, 2008,
        quarterly=True, adds_up=True, stale_after=13, notes=(CRASHES,),
    ),
    "traffic_death_rate": Series(
        "Deaths in motor vehicle traffic crashes per 100 million vehicle miles",
        STATISTICS, ("safety_highway_fatalities_1",),
        "Deaths per 100 million vehicle miles", NHTSA, 2013,
        decimals=2, quarterly=True, stale_after=13, notes=(CRASHES,),
    ),
    "gasoline_price": Series(
        "Average retail price of regular gasoline",
        STATISTICS, ("highway_fuel_prices_regular",), "Dollars per gallon", EIA, 1991,
        decimals=3, stale_after=4, notes=(PUMP,),
    ),
    "diesel_price": Series(
        "Average retail price of on-highway diesel",
        STATISTICS, ("highway_fuel_prices_on_highway",), "Dollars per gallon", EIA,
        1995, decimals=3, stale_after=4, notes=(PUMP,),
    ),
    "freight_index": Series(
        "Transportation Services Index for freight: truck, rail, water, pipeline and air",
        INDEX, ("tsi_freight",), "Index, 2000 = 100", BTS, 2000,
        decimals=1, always_adjusted=True, stale_after=5, notes=(SERVICES,),
    ),
    "passenger_index": Series(
        "Transportation Services Index for passengers: air, transit and rail",
        INDEX, ("tsi_passenger",), "Index, 2000 = 100", BTS, 2000,
        decimals=1, always_adjusted=True, stale_after=5, notes=(SERVICES,),
    ),
}  # fmt: skip

# On 2026-12-25 STATISTICS had two rows for April 2023 that differ in one column: 10,386
# deaths and 9,055. NHTSA's table has the first for that quarter, and the second for
# April to June 2025, which BTS leaves empty.
DEATHS_REPORT = "https://rosap.ntl.bts.gov/view/dot/94374"
RIGHT_VALUES = {("safety_highway_fatalities", "2023-04"): 10386.0}
MISPLACED = (
    "BTS has no traffic deaths for 2025-Q2, and so no total for 2025. It lists 9,055, "
    "NHTSA's estimate for that quarter, under April 2023 by mistake. NHTSA's own report "
    "of November 2026 (DOT HS 813 875) has 9,055 for 2025-Q2 and 36,640 for the year "
    f"2025, both projections: {DEATHS_REPORT}. Cite NHTSA if you use them."
)

DEFAULT_MONTHS = 13
DEFAULT_QUARTERS = 9
DEFAULT_YEARS = 10
# Well under the limit of an answer.
MAX_ROWS = 1_500
