import re
from typing import Literal

Frequency = Literal["A", "Q", "M"]

NATIONAL_URL = "https://apps.bea.gov/national/Release/TXT/"
REGIONAL_URL = "https://apps.bea.gov/regional/zip/"
TABLE_REGISTER = f"{NATIONAL_URL}TablesRegister.txt"
SERIES_REGISTER = f"{NATIONAL_URL}SeriesRegister.txt"

# BEA releases at 8:30 a.m. Eastern. Files are kept until 14:00 UTC, after the release
# all year round, so each is downloaded at most once a day.
REFRESH_HOUR_UTC = 14
# Observations per call, so a result stays readable.
MAX_VALUES = 3_000

# bea.gov/help/faq/145, read 2026-12-22.
LICENCE = "Public domain. BEA asks to be cited as the source."

# Unit of a national series, from the register's metric, calculation and scale.
LEVELS = {
    "Current Dollars": "Millions of dollars",
    "Current Dollars (Period Rate)": "Millions of dollars, not at an annual rate",
    "Chained Dollars": "Millions of chained dollars",
    "Chained Dollars (Period Rate)": (
        "Millions of chained dollars, not at an annual rate"
    ),
    "Current Dollar Shares": "Percent",
    "Quantity Contributions": "Percentage points",
    "Price Contributions": "Percentage points",
    "Persons": "Thousands of persons",
    "Fisher Price Index": "Index",
    "Fisher Quantity Index": "Index",
    "Fixed Weighted Price Index": "Index",
    "Chained Dollar IPDs": "Index",
}

# Regional tables: names from the files themselves, read 2026-12-23. The words after
# the bar are only for search.
REGIONAL_TABLES = {
    key: tuple(part.strip() for part in text.split("|"))
    for key, text in {
        "SASUMMARY": "State annual summary: personal income, GDP, consumer spending, "
        "price indexes and employment | overview profile economy",
        "SARPP": "Regional price parities by state | cost of living price level "
        "expensive cheap rent housing",
        "SARPI": "Real personal income and real personal consumption expenditures (PCE) "
        "by state | adjusted for prices inflation purchasing power",
        "SAIRPD": "Implicit regional price deflators by state | inflation",
        "SAINC1": "State annual personal income summary: personal income, population, "
        "per capita personal income | rich poor",
        "SAINC4": "Personal income and employment by major component | wages jobs",
        "SAINC5N": "Personal income by major component and earnings by NAICS industry",
        "SAINC6N": "Compensation of employees by NAICS industry | wages",
        "SAINC7N": "Wages and salaries by NAICS industry | pay",
        "SAINC11": "Contributions of earnings to percent change in personal income by "
        "industry",
        "SAINC12": "Personal income change by component | growth",
        "SAINC30": "Economic profile | average wages transfers",
        "SAINC35": "Personal current transfer receipts | social security medicare "
        "medicaid snap benefits",
        "SAINC40": "Property income | dividends interest rent",
        "SAINC50": "Personal current taxes",
        "SAINC51": "State annual disposable personal income summary | after tax",
        "SAINC70": "Transactions of state and local government defined benefit pension "
        "plans",
        "SAINC91": "Gross flow of earnings | commuters",
        "SAGDP1": "State annual gross domestic product (GDP) summary",
        "SAGDP2": "Gross domestic product (GDP) by state and industry, annual | economy "
        "size",
        "SAGDP3": "Taxes on production and imports less subsidies by state",
        "SAGDP4": "Compensation of employees by state (GDP component)",
        "SAGDP5": "Subsidies by state",
        "SAGDP6": "Taxes on production and imports by state",
        "SAGDP7": "Gross operating surplus by state",
        "SAGDP8": "Chain-type quantity indexes for real GDP by state",
        "SAGDP9": "Real GDP by state and industry, annual",
        "SAGDP11": "Contributions to percent change in real GDP by state, annual | "
        "growth economic",
        "SAPCE1": "Personal consumption expenditures (PCE) by state by major type of "
        "product | consumer spending",
        "SAPCE2": "Per capita personal consumption expenditures (PCE) by state by major "
        "type of product | consumer spending per person",
        "SAPCE3": "Personal consumption expenditures (PCE) by state by type of product",
        "SAPCE4": "Personal consumption expenditures (PCE) by state by function",
        "SAPCE5": "Category contributions to percent change in personal consumption "
        "expenditures (PCE) by state",
        "SQGDP1": "State quarterly gross domestic product (GDP) summary",
        "SQGDP2": "Gross domestic product (GDP) by state and industry, quarterly",
        "SQGDP8": "Chain-type quantity indexes for real GDP by state, quarterly",
        "SQGDP9": "Real GDP by state and industry, quarterly",
        "SQGDP11": "Contributions to percent change in real GDP by state, quarterly | "
        "growth economic",
        "SQINC1": "State quarterly personal income summary: personal income, population, "
        "per capita personal income",
        "SQINC4": "Personal income by major component, quarterly",
        "SQINC5N": "Personal income by major component and earnings by NAICS industry, "
        "quarterly",
        "SQINC6N": "Compensation of employees by NAICS industry, quarterly",
        "SQINC7N": "Wages and salaries by NAICS industry, quarterly",
        "SQINC11": "Contributions of earnings to percent change in personal income by "
        "industry, quarterly",
        "SQINC12": "Personal income change by component, quarterly",
        "SQINC35": "Personal current transfer receipts, quarterly",
    }.items()
}

STATES = dict(
    pair.split("=")
    for pair in re.split(
        r",\s*",
        """AL=Alabama, AK=Alaska, AZ=Arizona, AR=Arkansas, CA=California, CO=Colorado,
        CT=Connecticut, DE=Delaware, DC=District of Columbia, FL=Florida, GA=Georgia,
        HI=Hawaii, ID=Idaho, IL=Illinois, IN=Indiana, IA=Iowa, KS=Kansas, KY=Kentucky,
        LA=Louisiana, ME=Maine, MD=Maryland, MA=Massachusetts, MI=Michigan,
        MN=Minnesota, MS=Mississippi, MO=Missouri, MT=Montana, NE=Nebraska, NV=Nevada,
        NH=New Hampshire, NJ=New Jersey, NM=New Mexico, NY=New York, NC=North Carolina,
        ND=North Dakota, OH=Ohio, OK=Oklahoma, OR=Oregon, PA=Pennsylvania,
        RI=Rhode Island, SC=South Carolina, SD=South Dakota, TN=Tennessee, TX=Texas,
        UT=Utah, VT=Vermont, VA=Virginia, WA=Washington, WV=West Virginia,
        WI=Wisconsin, WY=Wyoming, US=United States""",
    )
)
REGIONS = (
    "New England",
    "Mideast",
    "Great Lakes",
    "Plains",
    "Southeast",
    "Southwest",
    "Rocky Mountain",
    "Far West",
)
