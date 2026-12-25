from typing import Literal, NamedTuple


class Dataset(NamedTuple):
    title: str
    # The dataset's code on data.cdc.gov.
    code: str
    # The columns to read.
    fields: tuple[str, ...]

    @property
    def page(self) -> str:
        return f"https://data.cdc.gov/d/{self.code}"


BASE = "https://data.cdc.gov/resource/"
CACHE_SECONDS = 6 * 60 * 60
# The API sends 1,000 rows unless asked for more.
PAGE_SIZE = 50_000

# Each dataset's licence on data.cdc.gov is "Public Domain U.S. Government". The rest
# is cdc.gov/other/agencymaterials.html. The site's robots.txt does not restrict
# /resource/. All read 2026-12-24.
LICENCE = (
    "Public domain. CDC asks reusers to credit it, to leave the content unchanged, and "
    "to say that the material is free on its website."
)
NOTICE = (
    "Source: CDC, National Center for Health Statistics. The data are available free of "
    "charge at data.cdc.gov. Their use here does not imply endorsement by CDC, HHS or "
    "the United States Government."
)

# Codes, columns and names below were read from the API on 2026-12-24.
EARLY = Dataset(
    "Vital Statistics Early Release",
    "uy5v-d493",
    (
        "year_and_month",
        "natality_topic",
        "indicator",
        "race_and_hispanic_origin",
        "rate",
        "unit",
        "flag",
    ),
)
COUNTS = Dataset(
    "State and National Provisional Counts for Live Births, Deaths, and Infant Deaths",
    "hmz2-vwda",
    ("year", "month", "state", "data_value"),
)
DEATHS = Dataset(
    "Provisional COVID-19 Death Counts by Week Ending Date and State",
    "r8kw-7aab",
    (
        "year",
        "month",
        "state",
        "end_date",
        "data_as_of",
        "total_deaths",
        "covid_19_deaths",
        "pneumonia_deaths",
        "influenza_deaths",
    ),
)
STATE_RATES = Dataset(
    "Quarterly Provisional Estimates for Selected Indicators of Mortality",
    "489q-934x",
    ("year_and_quarter", "cause_of_death"),
)
LEADING = Dataset(
    "Leading Causes of Death: United States",
    "bi63-dtpu",
    ("year", "state", "cause_name", "deaths", "aadr"),
)
# Life expectancy at birth. CDC names the columns differently each year; they are in the
# order place, sex, figure, standard error. Read on 2026-12-25.
LIFE_NATION = Dataset(
    "Death Rates and Life Expectancy at Birth",
    "w9j2-ggv5",
    ("year", "sex", "average_life_expectancy"),
)
LIFE_STATES = {
    2018: Dataset(
        "U.S. State Life Expectancy by Sex, 2018",
        "a5a8-jsrq",
        ("state", "sex", "leb", "se"),
    ),
    2019: Dataset(
        "U.S. State Life Expectancy by Sex, 2019",
        "ncvk-7amm",
        ("state", "sex", "leb", "se"),
    ),
    2020: Dataset(
        "U.S. State Life Expectancy by Sex, 2020",
        "ss2j-8ajj",
        ("state", "sex", "le", "se"),
    ),
    2021: Dataset(
        "U.S. State Life Expectancy by Sex, 2021",
        "it4f-frdc",
        ("area", "sex", "leb", "se"),
    ),
}

NATION = "United States"
NYC = "New York City"
PUERTO_RICO = "Puerto Rico"
STATES = tuple(
    """Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|
    District of Columbia|Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|
    Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|
    Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|
    North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|
    South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|
    West Virginia|Wisconsin|Wyoming""".replace("\n    ", "").split("|")
)

BirthTopic = Literal[
    "General Fertility Rates",
    "Age-specific Birth Rates",
    "Teen Birth Rates",
    "Preterm Birth Rates",
    "Term Birth Rates",
    "Low Birthweight Rates",
    "Cesarean Delivery Rates",
    "Vaginal Birth After Cesarean Delivery Rates",
    "NICU Admission Rates",
]
Race = Literal[
    "All races and origins",
    "American Indian or Alaska Native, Non-Hispanic",
    "Asian, Non-Hispanic",
    "Black, Non-Hispanic",
    "Hispanic",
    "More than one race, Non-Hispanic",
    "Native Hawaiian or Other Pacific Islander, Non-Hispanic",
    "White, Non-Hispanic",
]
Cause = Literal[
    "All causes",
    "Alzheimer disease",
    "Cancer",
    "Chronic liver disease and cirrhosis",
    "Chronic lower respiratory diseases",
    "COVID-19",
    "Diabetes",
    "Drug overdose",
    "Falls, ages 65 and over",
    "Firearm-related injury",
    "Heart disease",
    "HIV disease",
    "Homicide",
    "Hypertension",
    "Influenza and pneumonia",
    "Kidney disease",
    "Parkinson disease",
    "Pneumonitis due to solids and liquids",
    "Stroke",
    "Suicide",
    "Unintentional injuries",
]
FinalCause = Literal[
    "All causes",
    "Alzheimer's disease",
    "CLRD",
    "Cancer",
    "Diabetes",
    "Heart disease",
    "Influenza and pneumonia",
    "Kidney disease",
    "Stroke",
    "Suicide",
    "Unintentional injuries",
]
