"""Everyday wordings that a list of terms cannot hold.

Each pattern reads the question in lowercase. A topic uses one in `asks` to be found by
it, or in `unless` to leave out words that mean something else there.
"""

import re
from collections.abc import Callable

from unitedstats.bls.search import named_occupations
from unitedstats.census import questions
from unitedstats.census.constants import STATE_FIPS

# Any words of the same sentence, up to a length.
NEAR = r"[^.?!]{0,40}?"
US = (
    r"(?:the )?(?:\bus\b|u\.s\.(?:a\.)?|\busa\b|united states"
    r"|(?<!latin )(?<!central )(?<!north )(?<!south )\bamerica\b|the country\b)"
)
STATES = "|".join(sorted(map(str.lower, STATE_FIPS), key=len, reverse=True))
# "Born in Georgia" is far more often the state.
COUNTRIES = "|".join(name.lower() for name in questions.PARTNERS if name != "Georgia")
MOVED = r"\b(?:mov(?:e|es|ed|ing)|left|leav(?:e|es|ing)|relocat\w+|fled|flee\w*)"
# "Left their jobs in Texas" is not a move.
NOT_IN = r"(?: (?!in\b)\w+){0,2}?"


def said(pattern: str) -> Callable[[str], str]:
    """A test for `asks`: the words that fit the pattern, or nothing."""
    compiled = re.compile(pattern)

    def find(text: str) -> str:
        match = compiled.search(text)
        return match[0].strip() if match else ""

    return find


def pay_of_an_occupation(text: str) -> str:
    """ "What do nurses make?", but not "how many cars do they make?"."""
    match = re.search(r"\b(?:what|how much)\b.*\b(?:make|makes|made|making)\b", text)
    return "make" if match and named_occupations(text) else ""


def aid_to_a_country(text: str) -> str:
    match = re.search(
        rf"\b(?:aid|assistance)\b|\b(?:giv(?:e|es|en)|gave|sen[dt]s?)\b{NEAR}\bmoney\b"
        rf"|\bmoney\b{NEAR}\b(?:giv(?:e|es|en)|gave|sen[dt]s?)\b",
        text,
    )
    return match[0] if match and questions.countries(text) else ""


# Population
GAINED_PEOPLE = (
    r"\b(?:gain|add|attract|los(?:e|t|ing)\b)\w* (?:the )?(?:most |more |fewest )?"
    r"(?:new )?(?:people|residents|inhabitants)\b"
    r"|\b(?:fastest|slowest)[- ](?:growing|shrinking) (?:us )?(?:state|count(?:y|ie))s?\b"
    r"|\b(?:state|count(?:y|ie))s? (?:is |are |has |have )?"
    r"(?:gr[eo]w\w*|shr[aiu]nk\w*) (?:the )?(?:fastest|most)\b"
)
# Not a move between states: "Did more people move to the US than leave it?"
CROSSED_THE_BORDER = (
    rf"(?:{MOVED}|\b(?:came|come|coming|(?:im|e)migrat\w+))"
    rf"{NOT_IN}(?: (?:to|into|from|out of))? {US}"
    r"|\binternational migration\b"
)
BORN_ABROAD = (
    r"\b(?:people|persons|residents|immigrants|americans|workers|population|those|who)"
    rf"(?: \w+){{0,2}} born (?:in (?:{COUNTRIES}|(?:an)?other countr\w+)\b|abroad\b"
    rf"|outside (?:of )?{US})"
    r"|\bforeign[- ]born\b"
)
LEFT_A_STATE = (
    rf"{MOVED}{NOT_IN}(?: (?:to|from|for|into|out of))? "
    rf"(?:{STATES}|(?:the|their) state)\b"
)
TAXPAYERS_WHO_MOVED = rf"\btaxpayers?(?: \w+)? (?:{MOVED})"
HOW_LONG_WE_LIVE = (
    rf"\bhow (?:long|old|many years)\b{NEAR}\b(?:liv(?:e|es|ing)|get to be)\b|\blife ?spans?\b"
    r"|\blongevity\b"
)
KILLED = r"\b(?:kill(?:s|ed|ers?)?|leading causes?)\b"
_CRASH = (
    r"(?:traffic|car|road|highway|vehicle|motor vehicle|truck|auto|motorcycle|"
    r"pedestrian)"
)
TRAFFIC_DEATHS = (
    rf"\b{_CRASH} (?:death|fatalit|crash|accident|collision)\w*"
    rf"|\b(?:die[sd]?|dying|deaths?|killed)\b{NEAR}\b(?:on the roads?|in traffic|driving)\b"
)
# What a question about traffic deaths leaves for the causes of death: nothing.
DIED_IN_TRAFFIC = (
    rf"\b(?:die[sd]?|dying|deaths?|killed|kill)\b{NEAR}(?:{TRAFFIC_DEATHS})"
    rf"|{TRAFFIC_DEATHS}"
)
NEW_CITIZENS = (
    r"\b(?:bec[ao]m(?:e|ing)|made|sworn in as)(?: \w+)?"
    r"(?: us| u\.s\.| american| united states)? citizens?\b"
)

# Money
LABOR_COSTS = (
    r"\blabou?r costs?\b|\bcosts? of (?:labou?r|employing)\b|\bemployment costs?\b"
)
BANKS_EARNED = (
    r"\bbanks? (?:\w+ ){0,3}?(?:ma[dk]e|making|earn\w*|profit\w*|los(?:e|t|ing))\b"
    r"|\b(?:profits?|earnings|net income|losses) (?:of|at|for|by) (?:\w+ ){0,2}banks?\b"
)
TARIFFS_COLLECTED = (
    rf"\b(?:collect\w*|rais\w+|bring|brought|earn\w*|revenues?|money|income|ma[dk]e"
    rf"|take|took|get|got)\b{NEAR}\b(?:in|from|on|through) (?:\w+ )?tariffs?\b"
    rf"|\btariffs?\b{NEAR}\b(?:br(?:ing|ought)|collect\w*|revenues?|generat\w*)\b"
    r"|\bcustoms dut(?:y|ies)\b"
)
TAXES_FILED = (
    rf"\b(?:report|declar|fil(?:e|ed|ing)\b)\w*{NEAR}\btax(?:es)?\b"
    r"|\btax(?:es)? (?:\w+ )?filed\b"
)
CONTRACTS_AWARDED = (
    rf"\b(?:award\w*|spen[dt]\w*|giv\w+|gave|pa(?:y|id))\b{NEAR}\bcontracts?\b"
    rf"|\bcontracts?\b{NEAR}\baward\w*"
)
INTEREST_THE_US_PAYS = (
    rf"(?:\bgovernment\b|\btreasury\b|{US}){NEAR}\bpa(?:y|ys|id)\b{NEAR}\binterest\b"
)
# Someone other than an employer pays: the Treasury, taxpayers, FEMA or a bank.
NOT_WAGES = (
    rf"\bpa(?:y|ys|id)\b{NEAR}\b(?:interest|tax(?:es)?|tariffs?|debt)\b"
    rf"|\bfema (?:pays?|paid)\b|{BANKS_EARNED}"
)
# These rates are not set by the Fed, and other topics have them.
NOT_A_FED_RATE = (
    r"\binterest rates? (?:on|for|of) (?:\S+ ){0,3}?(?:mortgages?|credit cards?|loans?|debt)"
    r"|\b(?:mortgage|credit card|loan)s? (?:\w+ )?interest rates?\b"
)
TREASURY_YIELDS = (
    rf"\btreasur(?:y|ies)\b{NEAR}\byields?\b|\byields?\b{NEAR}\btreasur(?:y|ies)\b"
    r"|\b(?:\d+|one|two|three|five|seven|ten|twenty|thirty)[- ]year (?:treasur(?:y|ies)|bonds?|notes?|yields?)\b"
    r"|\bbond yields?\b|\byield curve\b"
)
JOBLESS_CLAIMS = (
    r"\b(?:jobless|unemployment|initial|continuing)(?: insurance| benefits?)? claims?\b"
    r"|\bfil(?:e|es|ed|ing) (?:\w+ ){0,3}?(?:unemployment|jobless)\b(?: \w+)?"
    r"|\bunemployment (?:benefits?|checks?|compensation)\b"
)
THE_ECONOMY_GREW = (
    rf"\beconom(?:y|ic)\b{NEAR}\b(?:gr[eo]w\w*|shr[aiu]nk\w*|expand\w*|contracted)\b"
    rf"|\b(?:big|size|large)\b{NEAR}\beconomy\b"
)

# A payroll figure of an earlier report. "Published in November" may ask for one too.
REVISED_JOBS = (
    r"\brevis\w+|\bvintages?\b"
    r"|\b(?:first|initially|originally|previously) (?:\w+ )?"
    r"(?:report|publish|releas|estimat|announc|said|count)\w*"
    r"|\b(?:first|initial|original|advance|earlier|previous) "
    r"(?:estimate|figure|number|print|reading|report|release)s?\b"
    r"|\b(?:published|reported|released|announced) (?:in|on)\b"
    r"|\breal[- ]time data\b"
)

# Homes, food and weather
HOME_COSTS = (
    r"\b(?:homes?|houses?|housing)\b[^.?!]{0,25}?"
    r"\b(?:cheap\w*|expensive|costs?|affordab\w+|pric\w+|worth)\b"
    r"|\b(?:cost|buy|cheap\w*|expensive) (?:of )?(?:a |an |the )?(?:homes?|houses?|housing)\b"
)
CANNOT_AFFORD_FOOD = (
    rf"\bafford\w*\b{NEAR}\b(?:food|eat|meals?|groceries)\b"
    r"|\benough (?:food|to eat)\b|\bskip\w* meals?\b|\bfood on the table\b"
)
HOW_HOT = (
    r"\bhow (?:hot|cold|warm|cool|wet|dry|rainy)\b"
    r"|\b(?:hott|cold|warm|wett|dri)er\b"
)

VACANT_HOMES = r"\b(?:rental|homeowner|housing|home|apartment) vacanc(?:y|ies)\b"
RICHER_PLACE = r"\b(?:rich|poor)(?:er|est) (?:us )?(?:states?|count(?:y|ies)|than)\b"
OWN_A_HOME = (
    r"\bhome ?owner(?:s|ship)?\b"
    r"|\bown(?:s|ed)? (?:a |an |the |their )?(?:own )?(?:homes?|houses?)\b"
)
UNINSURED = (
    rf"\b(?:no|without|lack\w*)\b{NEAR}\b(?:medical |health )(?:insurance|coverage)\b"
    r"|\buninsured\b"
)
UNINSURED_DEPOSITS = (
    rf"\buninsured (?:\w+ )?deposits?\b|\bdeposits?\b{NEAR}\buninsured\b"
)

# Facts that only the ACS has, and the words Census uses for each. The first that fits.
ACS_WORDS = (
    (
        r"\bhigh school (?:diploma|degree|graduate|educat)\w*",
        "educational attainment high school diploma",
    ),
    (r"\bmaster'?s?(?: degree)", "educational attainment master's degree"),
    (r"\b(?:doctora\w+|ph\.?d)\b", "educational attainment doctorate degree"),
    (
        (
            r"\b(?:college|university|bachelor'?s?) (?:degree|graduate|educat|diploma)\w*"
            r"|\b(?:have|has|hold|with|get) (?:a )?degrees?\b|\bcollege[- ]educated\b"
            r"|\beducational attainment\b"
        ),
        "educational attainment bachelor's degree",
    ),
    (r"\brents?\b|\brenters?\b", "median gross rent"),
)
ACS_FACTS = "|".join(pattern for pattern, _ in ACS_WORDS)


def acs_words(text: str) -> str:
    """What to search the ACS for, or nothing if the question is about something else."""
    return next((words for pattern, words in ACS_WORDS if re.search(pattern, text)), "")
