"""The topic closest to a question that names none, by all its words together.

The terms of a topic are exact phrases, so a new wording can miss every one of them.
Here each topic has the everyday words people use around it, and the question goes to
the topic that shares the most, with rare words counting more. It runs only when no term
matched, and the plan says that it is a guess.

An entry holds single words. It belongs here if it points to the topic without naming
it: "nurse" for wages, "cashier" too. A phrase that settles the topic is a term.
"""

import re
from collections.abc import Sequence

from unitedstats.bls.search import named_occupations
from unitedstats.core.search import Index, query_words
from unitedstats.planner.topics import NOT_COVERED, TOPICS, Gap, Topic

# A word in both places, such as "home", weighs less in each.
HINTS: dict[str, str] = {
    "Consumer prices and inflation": (
        "price cost expensive cheaper pricier afford living bills basket goods gas "
        "gasoline fuel electricity clothes car used airfare inflation rising up dollar"
    ),
    "Rents over time": "rent tenant lease landlord apartment rising",
    "Producer prices": "producer wholesale factory gate input price",
    "Industrial production and capacity utilization": (
        "factory plant manufacturing industry industrial output production busy produce "
        "capacity mining utility idle assembly"
    ),
    "Consumer credit": (
        "credit card loan borrow owe balance debt student auto car consumer household "
        "revolving"
    ),
    "Unemployment and participation": (
        "unemployed unemployment jobless work job find looking working workforce idle "
        "labor market tight slack seeker"
    ),
    "Payroll jobs": (
        "job employment employer payroll added created hiring work worker industry staff"
    ),
    "Wages and hours": (
        "wage salary pay paid earn make income hourly raise paycheck home hour week "
        "worker occupation job profession nurse teacher driver cook engineer electrician "
        "waiter cashier mechanic pilot lawyer doctor accountant programmer janitor chef"
    ),
    "Job openings and quits": (
        "opening vacancy quit resign fired layoff hire turnover leaving job worker boss"
    ),
    "Treasury yields and other market interest rates": (
        "treasury bond yield note bill prime market rate long term investor curve"
    ),
    "Federal funds and overnight interest rates": (
        "fed federal reserve rate interest cut hike raise lower hold powell bank "
        "charging borrowing overnight fomc policy"
    ),
    "Productivity": "productivity productive output hour efficient worker",
    "Trade in goods": (
        "trade buy sell import export ship goods foreign partner abroad country gap "
        "surplus deficit customer supplier commerce"
    ),
    "Household income": (
        "income household family median middle class typical earn rich inequality money "
        "average make afford"
    ),
    "Poverty": "poverty needy struggling line below child destitute broke",
    "Health insurance": "insurance insured uninsured coverage health medicaid medicare",
    "Births and fertility": (
        "baby born birth newborn mother children child pregnant fertility women kid "
        "having fewer teen pregnancy delivery"
    ),
    "Deaths and causes of death": (
        "death die dead kill killer disease cancer heart fatal mortality overdose "
        "suicide murder illness stroke diabetes"
    ),
    "Population and origin": (
        "population people live inhabitant resident growing shrinking grow city big "
        "size census populous crowded ancestry immigrant origin many"
    ),
    "Moves between states, from tax returns": (
        "move leave leaving fleeing exodus relocate newcomer arriving state packing"
    ),
    "National debt": "debt national owe government treasury borrowed trillion indebted",
    "Federal budget: receipts, spending and the deficit": (
        "budget deficit surplus spend spending government washington uncle sam federal "
        "red revenue collect tax receipt outlay social security medicare medicaid "
        "defense military pentagon money congress"
    ),
    "Income and tax on tax returns, by state": (
        "tax return filer irs pay paid declare income state taxpayer refund wealthy"
    ),
    "Federal contracts, grants and aid": (
        "contract contractor grant award pentagon nasa agency company boeing raytheon "
        "lockheed supplier foreign aid funding money recipient federal"
    ),
    "Interest on the national debt": "interest debt paying servicing cost national",
    "Retail sales": (
        "retail store shop shopping shopper mall buying spend sale restaurant online "
        "consumer"
    ),
    "Home building: permits, starts and completions": (
        "build builder building construction new home house permit start apartment "
        "developer"
    ),
    "Construction spending": "construction spending road bridge project building private",
    "Homeownership and vacant homes": (
        "homeowner own owner renter vacant empty home house apartment vacancy unoccupied"
    ),
    "House prices": (
        "house home price value worth buy buying expensive cheap market property real "
        "estate metro"
    ),
    "Infant and maternal mortality": (
        "infant baby mother maternal newborn pregnancy childbirth birth die death"
    ),
    "Life expectancy": "life live long longer lifespan expectancy age old older die",
    "Health of adults: obesity, smoking and chronic conditions": (
        "health healthy healthier sick sickness illness obese obesity overweight weight "
        "smoke smoker smoking cigarette vape diabetes diabetic depressed asthma arthritis "
        "exercise drinking drinker cholesterol hypertension chronic condition fit"
    ),
    "Green cards and naturalizations": (
        "immigrant immigration green card resident citizen citizenship naturalized legal "
        "visa permanent oath"
    ),
    "Border encounters": (
        "border migrant crossing cross patrol mexico illegal illegally caught agent"
    ),
    "Refugees and asylum": (
        "refugee asylum resettled persecution protection humanitarian granted flee"
    ),
    "Deportations: removals and returns": (
        "deported deportation ice removal removed expelled returned sent back home"
    ),
    "Disasters and federal disaster aid": (
        "disaster hurricane fire wildfire flood storm tornado earthquake fema emergency "
        "relief victim damage"
    ),
    "Bank failures": "bank fail failed failure bust collapse closed closing bankrupt",
    "Banks: number, size and profits": (
        "bank largest biggest big asset profit many number left industry banking money"
    ),
    "Bank deposits and branches by place": "bank deposit branch local savings town",
    "Home loans: applications, loans made and denials": (
        "mortgage loan lender lending borrow borrower homebuyer applicant deny denied "
        "approve approved refinance redlining"
    ),
    "Food prices": (
        "food grocery supermarket egg milk meat beef chicken bread fruit vegetable "
        "coffee price cost eat restaurant meal"
    ),
    "Farm income, sales, costs and subsidies": (
        "farm farmer rancher crop corn soybean wheat cattle dairy hog subsidy "
        "agriculture field land"
    ),
    "Food insecurity and hunger": (
        "hunger hungry food eat meal skip starving enough insecure household family table"
    ),
    "SNAP (food stamps): people, benefits and cost": (
        "snap stamp ebt food benefit assistance recipient"
    ),
    "Deaths in traffic crashes": (
        "crash wreck collision road highway driver pedestrian motorcycle drunk killed"
    ),
    "Travel: flights, driving and transit": (
        "travel traveler airport airline plane flight passenger delay fly drive mile "
        "road highway traffic subway bus train metro transit rider freight"
    ),
    "Gasoline and diesel prices": "gasoline gas diesel fuel pump gallon fill tank",
    "School test scores in reading and mathematics": (
        "test score exam student pupil kid child school learn learning reading math "
        "mathematics grader grade proficient literacy"
    ),
    "Crime, from a survey of victims": (
        "crime criminal victim steal stolen thief robber burglar rob attack violence "
        "violent mugged assault rape vandal safe dangerous"
    ),
    "Temperature and precipitation": (
        "temperature hot heat hotter warm warmer cold colder cool rain rainy dry wet "
        "weather climate summer winter spring normal degree record heatwave"
    ),
    "Air quality": (
        "air breathe smog smoke smoky haze pollution polluted pollutant ozone particle "
        "dust soot lung clean dirty healthy unhealthy"
    ),
    "Education, rent and age": (
        "education school college degree rent age commute language speak spanish english "
        "travel time disability veteran internet married divorced"
    ),
    "Home sales": "home house sold selling sale realtor existing",
    "Greenhouse gas emissions": "greenhouse gas carbon dioxide emission methane co2",
    "Weather forecasts, daily or city weather, and snowfall": (
        "forecast tomorrow snow snowy snowiest blizzard"
    ),
    "Unauthorized immigrant population (an estimate, not a count)": (
        "undocumented unauthorized illegal immigrant"
    ),
    "Minimum wage (the wage series here are averages, not the legal minimum)": (
        "minimum wage legal floor"
    ),
    "GDP and national accounts, as they stand now": "gdp economy economic growth size",
    "Recessions: when they start and end": "recession downturn crash slump",
    "Mortgage rates": "mortgage refinance",
    "Harvests, acres, yields, animals and numbers of farms": (
        "harvest acre yield bushel cow animal count"
    ),
}
# The next one has to be clearly behind, or two topics would be a coin toss. Read on the
# questions of benchmark/fresh.py that had been used before.
ENOUGH, SHARE = 3.5, 1.1


def _stems(text: str) -> str:
    """'rained' and 'profitable' -> 'rain' and 'profit'."""
    return re.sub(r"\b(?!granted\b)(\w{4,}?)(?:ing|ed|able)\b", r"\1", text.lower())


ENTRIES: Sequence[Topic | Gap] = [
    e for e in (*TOPICS, *NOT_COVERED) if e.label in HINTS
]
_INDEX = Index([_stems(f"{' '.join(e.terms)} {HINTS[e.label]}") for e in ENTRIES])
WAGES = next(topic for topic in TOPICS if topic.label == "Wages and hours")


# They turn up in questions on anything.
GENERIC = re.compile(
    r"(?<=cold )snaps?\b|\b(?:people|persons?|states?|national|america|american|americans|years?|get|most|country|today)\b",
    re.IGNORECASE,
)


def nearest(question: str) -> tuple[Topic | Gap, list[str]] | None:
    """The closest topic or gap and the words it shares, or nothing if none stands out."""
    jobs = named_occupations(re.sub("(?i)social security", " ", question))
    if jobs:
        # Only its wages are here, whatever the question calls them.
        return WAGES, ["occupation"]
    question = _stems(GENERIC.sub(" ", question))
    scores = _INDEX.scores(question)
    first, second = sorted(range(len(scores)), key=lambda i: -scores[i])[:2]
    if scores[first] < ENOUGH or scores[first] < SHARE * scores[second]:
        return None
    shared = [w for w in query_words(question) if _INDEX.counts[first][w]]
    return ENTRIES[first], shared
