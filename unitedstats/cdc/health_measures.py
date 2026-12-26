"""The health conditions and habits of adults that the health tools cover.

Codes, columns and names were read from the API on 2026-12-25.
"""

from typing import Literal, NamedTuple

from unitedstats.cdc.constants import Dataset

BRFSS_FIELDS = (
    "year",
    "locationdesc",
    "break_out",
    "data_value",
    "confidence_limit_low",
    "confidence_limit_high",
    "data_value_footnote",
)
CRUDE = Dataset(
    "Behavioral Risk Factor Surveillance System (BRFSS), Prevalence Data",
    "dttw-5yxu",
    BRFSS_FIELDS,
)
AGE_ADJUSTED = Dataset(
    "Behavioral Risk Factor Surveillance System (BRFSS), Age-Adjusted Prevalence Data",
    "d2rk-yvas",
    BRFSS_FIELDS,
)
# Each release of PLACES is a dataset of its own. The live check looks for a newer one.
RELEASE = 2025
PLACES = Dataset(
    f"PLACES: Local Data for Better Health, County Data, {RELEASE} release",
    "swc5-untb",
    (
        "year",
        "locationid",
        "measureid",
        "data_value",
        "low_confidence_limit",
        "high_confidence_limit",
        "statedesc",
        "locationname",
    ),
)

FIRST_YEAR = 2011
# The newest year when this was written. The tool asks for the newest one there is.
KNOWN_YEAR = 2025

# Read at cdc.gov/other/agencymaterials.html on 2026-12-25.
NOTICE = (
    "Source: CDC, National Center for Chronic Disease Prevention and Health Promotion, "
    "Division of Population Health. The data are available free of charge at "
    "data.cdc.gov. Their use here does not imply endorsement by CDC, HHS or the United "
    "States Government."
)

# cdc.gov/nchs/products/databriefs/db508.htm, read 2026-12-25.
MEASURED_OBESITY = (
    "Obesity here is worked out from the height and weight people give. CDC's "
    "examinations (NHANES), which measure them, found 40.3 percent of U.S. adults obese "
    "in August 2021 to August 2023, more than these surveys. This server does not have "
    "NHANES: do not mix the two."
)

RateType = Literal["Crude", "Age-adjusted"]
Group = Literal["sex", "age", "race", "education", "income"]
StateMeasure = Literal[
    "obesity",
    "smoking",
    "vaping",
    "diabetes",
    "high_blood_pressure",
    "high_cholesterol",
    "depression",
    "asthma",
    "copd",
    "arthritis",
    "coronary_heart_disease",
    "stroke",
    "binge_drinking",
    "no_exercise",
    "poor_health",
    "frequent_mental_distress",
]
CountyMeasure = Literal[
    "obesity",
    "smoking",
    "diabetes",
    "high_blood_pressure",
    "high_cholesterol",
    "depression",
    "asthma",
    "copd",
    "arthritis",
    "coronary_heart_disease",
    "stroke",
    "cancer",
    "binge_drinking",
    "no_exercise",
    "short_sleep",
    "poor_health",
    "frequent_mental_distress",
    "disability",
]

GROUPS: dict[Group | None, str] = {
    None: "Overall",
    "sex": "Sex",
    "age": "Age Group",
    "race": "Race/Ethnicity",
    "education": "Education Attained",
    "income": "Household Income",
}
RATE_TYPES: dict[RateType, tuple[Dataset, str]] = {
    "Crude": (CRUDE, "CrdPrv"),
    "Age-adjusted": (AGE_ADJUSTED, "AgeAdjPrv"),
}


class Question(NamedTuple):
    # CDC gives a question a new code when it changes it, and none is in two places
    # for the same year.
    codes: tuple[str, ...]
    # The code of the answer that counts.
    answer: str


YES = "RESP046"
QUESTIONS: dict[StateMeasure, Question] = {
    "obesity": Question(("_BMI5CAT",), "RESP039"),
    "smoking": Question(("_RFSMOK3",), YES),
    "vaping": Question(("_CURECIG", "_CURECI1", "_CURECI2", "_CURECI3"), "RESP214"),
    "diabetes": Question(("DIABETE3", "DIABETE4"), YES),
    "high_blood_pressure": Question(("_RFHYPE5", "_RFHYPE6"), YES),
    "high_cholesterol": Question(("_RFCHOL", "_RFCHOL1", "_RFCHOL2", "_RFCHOL3"), YES),
    "depression": Question(("ADDEPEV2", "ADDEPEV3"), YES),
    "asthma": Question(("_CASTHM1",), YES),
    "copd": Question(("CHCCOPD", "CHCCOPD1", "CHCCOPD2", "CHCCOPD3"), YES),
    "arthritis": Question(("_DRDXAR1", "_DRDXAR2", "_DRDXAR3"), YES),
    "coronary_heart_disease": Question(("CVDCRHD4",), YES),
    "stroke": Question(("CVDSTRK3",), YES),
    "binge_drinking": Question(("_RFBING5", "_RFBING6"), YES),
    # Whether they did any physical activity: these said no.
    "no_exercise": Question(("_TOTINDA",), "RESP054"),
    "poor_health": Question(("_RFHLTH",), "RESP062"),
    "frequent_mental_distress": Question(("_MENT14D",), "RESP224"),
}
COUNTY_CODES: dict[CountyMeasure, str] = {
    "obesity": "OBESITY",
    "smoking": "CSMOKING",
    "diabetes": "DIABETES",
    "high_blood_pressure": "BPHIGH",
    "high_cholesterol": "HIGHCHOL",
    "depression": "DEPRESSION",
    "asthma": "CASTHMA",
    "copd": "COPD",
    "arthritis": "ARTHRITIS",
    "coronary_heart_disease": "CHD",
    "stroke": "STROKE",
    "cancer": "CANCER",
    "binge_drinking": "BINGE",
    "no_exercise": "LPA",
    "short_sleep": "SLEEP",
    "poor_health": "GHLTH",
    "frequent_mental_distress": "MHLTH",
    "disability": "DISABILITY",
}
# Who each percentage counts, after "Percent of adults".
MEANING: dict[str, str] = {
    "obesity": "with a body mass index of 30 or more",
    "smoking": "who smoke cigarettes now",
    "vaping": "who use e-cigarettes now",
    "diabetes": "ever told by a doctor that they have diabetes",
    "high_blood_pressure": "ever told that they have high blood pressure",
    "high_cholesterol": "told that their cholesterol was high, among those checked",
    "depression": "ever told that they have a form of depression",
    "asthma": "who have asthma now",
    "copd": "ever told that they have COPD",
    "arthritis": "ever told that they have arthritis",
    "coronary_heart_disease": "ever told that they have coronary heart disease",
    "stroke": "ever told that they had a stroke",
    "cancer": "ever told that they have cancer other than skin cancer, or melanoma",
    "binge_drinking": "who had four (women) or five (men) drinks or more on one "
    "occasion in the past month",
    "no_exercise": "with no physical activity outside work in the past month",
    "short_sleep": "who sleep less than seven hours",
    "poor_health": "who say that their health is fair or poor",
    "frequent_mental_distress": "whose mental health was not good on 14 or more of the "
    "past 30 days",
    "disability": "with any disability",
}


def units(measure: str) -> str:
    return f"Percent of adults {MEANING[measure]}"
