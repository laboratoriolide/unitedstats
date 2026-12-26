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


def trade_with_a_country(text: str) -> str:
    """ "Do we buy more from China than Vietnam?"."""
    trade = r"\b(?:sells?|sold|buys?|bought|ships?|shipped)\b"
    us = rf"(?:\b(?:we|americans)\b|{US})"
    # In the order of a Spanish question too: "how much sells the US to Ecuador".
    match = re.search(
        rf"(?:{us}{NEAR}{trade}|{trade}{NEAR}{us}){NEAR}\b(?:to|from)\b", text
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
HOW_MANY_PEOPLE = (
    r"\bhow many people (?:are |live )?(?:there )?in "
    rf"(?:{STATES}|{US})(?: are there)?\s*(?:\?|$)"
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
TAXPAYERS_WHO_MOVED = (
    rf"\btaxpayers?(?: \w+)? (?:{MOVED})"
    r"|\b(?:los(?:e|es|t|ing)|gain\w*|attract\w*) (?:\w+ )?taxpayers?\b"
)
HOW_LONG_WE_LIVE = (
    rf"\bhow (?:long|old|many years)\b{NEAR}\b(?:liv(?:e|es|ing)|get to be)\b"
    rf"|\bhow old do\b{NEAR}\bget\b|\blife ?spans?\b|\boutliv\w+"
    r"|\bliv(?:e|es|ing) (?:the )?(?:long(?:er|est)?|short(?:er|est))\b(?! hours)"
    r"|\b(?:long|short)(?:er|est) (?:lives|life)\b"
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
    r"|\bdriving (?:deaths?|fatalit\w+)\b"
)
# What a question about traffic deaths leaves for the causes of death: nothing.
DIED_IN_TRAFFIC = (
    rf"\b(?:die[sd]?|dying|deaths?|killed|kill)\b{NEAR}(?:{TRAFFIC_DEATHS})"
    rf"|{TRAFFIC_DEATHS}"
)
DEATHS_PER_MILE = r"\b(?:rate|per (?:\w+ ){0,2}miles?|safer|deadlier|more dangerous)\b"
PEOPLE_FLY = (
    r"\bair (?:passengers?|travel(?:ers?)?|traffic(?! control\w*))\b"
    r"|\bairline (?:passengers?|travel(?:ers?)?|traffic)\b|\b(?:passengers|people) on flights\b"
    rf"|\b(?:people|passengers?|travell?ers?|americans)\b{NEAR}\b(?:fly|flies|flew|flying|flown)\b"
)
FLIGHTS_LATE = (
    rf"\b(?:flights?|airlines?|planes?)\b{NEAR}\b(?:late|delay(?:s|ed)?|on[- ]time|punctual\w*)\b"
    r"|\b(?:late|delayed|on[- ]time) (?:flights?|planes?)\b|\bflight delays?\b"
)
PEOPLE_DRIVE = (
    r"\bvehicle[- ]miles\b|\bmiles (?:driven|travell?ed)\b|\bvmt\b|\btraffic volumes?\b"
    rf"|\b(?:how much|how far|how many miles)\b{NEAR}\b(?:drives?|drove|driven|driving)\b"
    r"|\b(?:driving|drives?|drove|driven) (?:more|less|fewer)\b"
    r"(?! (?:deadly|dangerous|safe|expensive))"
)
RIDE_TRANSIT = (
    r"\b(?:transit|subway|bus|metro|commuter rail|light rail) "
    r"(?:ridership|riders?|passengers?|trips?|rides?|use)\b"
    r"|\bridership\b|\bpublic trans(?:it|port|portation)\b"
    rf"|\b(?:ride|rode|riding|take|took|use)\b{NEAR}\b(?:subways?|bus(?:es)?|transit)\b"
)
# The American Community Survey has how people get to work.
RIDE_TO_WORK = (
    rf"(?:{RIDE_TRANSIT}){NEAR}\b(?:to (?:get to )?work|commut\w+)\b"
    rf"|\bcommut\w+\b{NEAR}(?:{RIDE_TRANSIT})"
)
FREIGHT_MOVES = (
    r"\bfreight (?:index|activity|shipments?|volumes?|transportation|traffic)\b"
    r"|\btransportation services index\b|\bhow much freight\b"
)
_FUEL = r"(?:gas(?:oline)?|diesel|petrol|(?:motor )?fuel)"
FUEL_PRICES = (
    rf"(?<!natural )\b{_FUEL} (?:prices?|costs?)\b|\bprices? at the pump\b"
    rf"|\b(?:prices?|costs?) (?:of|for) (?:a gallon of |regular )?(?!natural ){_FUEL}\b"
    rf"|\bgallon of (?:regular )?{_FUEL}\b"
    rf"|\bhow (?:much|expensive) (?:is|was|does|did) {_FUEL}\b"
)
# With the word before it, so that it is not read as an origin in the population.
STOPPED_AT_THE_BORDER = (
    r"(?:\b\w+ )?(?:(?:were|was|are|been|have|has) ){0,2}\b(?:encounter(?:ed)?|caught"
    r"|stopped|arrested|apprehended|detained|cross(?:ed|ing)?|arriv\w+|reach\w*|came"
    r"|show(?:ed)? up)\b"
    rf"{NEAR}\bborders?\b"
)
# With the people too, so that they are not read as an origin in the population.
SENT_OUT = (
    r"(?:\b\w+ )?(?:(?:were|was|are|been|be|being|have|has|get|got) ){0,2}"
    r"\b(?:deported|deportations?|deportees?|repatriated"
    r"|removed from the (?:us|u\.s\.|united states|country))\b"
    r"(?: (?:of|to) \w+)?"
)
GIVEN_REFUGE = (
    r"(?:\b\w+ )?(?:(?:were|was|are|been|have|has) ){0,2}"
    r"(?:(?:granted|given|received|got|won) asylum|(?:admitted|arrived|came|come) as "
    r"refugees|asylees?|refugees?)\b(?: from \w+)?"
)
# With the people before it: "Colombians became Americans" is not about an origin.
NEW_CITIZENS = (
    r"(?:\b\w+ )?(?:\b(?:have|has|had) )?"
    r"\b(?:bec[ao]m(?:e|ing)|made|sworn in as)(?: \w+)?"
    r"(?:(?: us| u\.s\.| american| united states)? citizens?| americans)\b"
)

# Jobs
_COUNTY = r"\b(?:county|counties|parish(?:es)?)\b"
WORK_IN_A_COUNTY = (
    rf"\b(?:people|persons|employees) work\w*{NEAR}{_COUNTY}"
    rf"|\b(?:businesses|establishments|employers|employees|employs?|workers)\b{NEAR}{_COUNTY}"
    rf"|{_COUNTY}{NEAR}\b(?:businesses|establishments|employers|employs?)\b"
)
PAY_IN_A_COUNTY = rf"\b(?:workers?|people|jobs?) (?:make|makes|made)\b{NEAR}{_COUNTY}"

# Money
LABOR_COSTS = (
    r"\blabou?r costs?\b|\bcosts? of (?:labou?r|employing)\b|\bemployment costs?\b"
)
BANKS_EARNED = (
    r"\bbanks? (?:\w+ ){0,3}?(?:ma[dk]e|making|earn\w*|profit\w*|los(?:e|t|ing))\b"
    r"|\b(?:profits?|earnings|net income|losses) (?:of|at|for|by) (?:\w+ ){0,2}banks?\b"
)
BANKS_FAILED = (
    rf"\bbanks?\b{NEAR}\b(?:fail(?:s|ed|ing|ures?)?|collaps\w+|go under|went under"
    r"|gone under|go bust|went bust|shut down|(?:been|were|was|got) closed)\b"
    rf"|\b(?:fail(?:ed|ing|ures?)|collapse[sd]?) (?:of |among |in )?(?:\w+ ){{0,2}}banks?\b"
)
# The large banks whose name a question may give alone, and "Bank of ..." or "... Bank".
NAMED_BANK = (
    r"\bbank of (?:america|hawaii|oklahoma|the west|new york mellon|new york)\b"
    r"|\b(?:jpmorgan(?: chase)?|wells fargo|citibank|capital one"
    r"|goldman sachs|morgan stanley|truist|chase bank|(?:u\.s\.|us|pnc|td|ally|regions"
    r"|m&t|santander|hsbc|bmo|citizens|key|fifth third|huntington|frost|zions|comerica"
    r"|american express|discover|charles schwab|popular|flagstar|valley national"
    r"|first citizens|east west|usaa federal savings|synchrony) bank)\b"
)
# The large credit unions whose name a question may give alone.
NAMED_CREDIT_UNION = (
    r"\b(?:navy federal|penfed|pentagon federal|becu|schoolsfirst|golden ?1|vystar|rbfcu"
    r"|randolph-brooks|mountain america|(?:state employees'?|boeing employees'?|alliant"
    r"|america first|suncoast|first tech|security service|digital federal)"
    r"(?: federal)? credit union)\b"
)
# Who holds the deposits of a place: "Which banks dominate in Dallas County?"
BANKS_OF_A_PLACE = (
    rf"\bbanks?\b{NEAR}\b(?:dominat\w+|lead\w*|market shares?)\b"
    rf"|\b(?:market shares?|dominant)\b{NEAR}\bbanks?\b"
    rf"|\bbanks?\b(?!{NEAR}\b(?:fail|collaps)){NEAR}{_COUNTY}"
)
BRANCHES_CLOSED = rf"\bbanks?\b{NEAR}\b(?:close|closed|closing|open|opened|opening)\b{NEAR}\bbranch(?:es)?\b"
# "Did house prices rise?" names what the prices are of, and has its own topic.
PRICES_ROSE = (
    r"(?:^|\b(?:did|do|are|have|has|how (?:much|fast)(?: did| have| are)?|why (?:did|are|do)"
    r"|when did) )(?:the )?(?:overall |consumer )?prices (?:\w+ )?"
    r"(?:r[io]s\w*|gone up|go(?:ing)? up|went up|fall\w*|fell|climb\w*|increas\w*"
    r"|drop\w*|chang\w*)\b"
)
WE_OWE = (
    rf"\bhow much (?:money )?(?:do|does|did) (?:we|{US}|the (?:us |federal )?government)"
    r" owe\b(?! (?:on|in) (?:\w+ )?(?:cards?|loans?|mortgages?|tax(?:es)?)\b)"
)
FACTORIES_MADE = (
    r"\b(?:factor(?:y|ies)|manufacturers?|mines|utilities)\b(?: (?!workers?\b)\w+){0,2}? "
    r"(?:produc\w+|output|mak(?:e|ing)|made)\b"
)
SHOPPERS_SPENT = (
    r"\b(?:shoppers?|consumers?)\b(?: \w+){0,2}? (?:spen[dt]\w*|bought|buy(?:ing)?)\b"
    rf"|\b(?:spen[dt]\w*|sales)\b{NEAR}\b(?:restaurants?|bars|stores?|shops?)\b"
    r"|\b(?:stores?|retailers?)\b(?: \w+){0,2}? (?:sell(?:ing)?|sold)\b"
)
HOMES_STARTED = (
    r"\b(?:build(?:ers?|ing)?|built|start(?:s|ed|ing)?|construct\w*)"
    r"(?: \w+){0,2} (?:homes|houses|apartments|housing)\b"
    r"|\b(?:homes|houses|apartments) (?:\w+ ){0,3}?(?:built|started|constructed)\b"
)
# "In poor health" is not about income.
_POOR = r"poor\b(?! (?:health|quality|air|service|diets?|at|in (?:health|quality))\b)"
WHO_IS_POOR = (
    r"\b(?:people|children|americans|families|seniors|citizens|households|residents|who)\b"
    rf"(?: \w+)? (?:is |are |were |was )?{_POOR}|\bpoor (?:people|children|families)\b"
    rf"|\b(?:people|children|families|seniors|households|residents)\b{NEAR}"
    rf"\b(?:is|are|were|was|be|live|living) {_POOR}"
    rf"|\bhow poor (?:is|are|was|were)\b(?!{NEAR}\b(?:quality|health|service)\b)"
)
IMPORT_DUTIES = r"\b(?:import|customs) (?:dut(?:y|ies)|tax(?:es)?|tariffs?)\b"
_TARIFFS = rf"(?:\btariffs?\b|{IMPORT_DUTIES})"
TARIFFS_COLLECTED = (
    rf"\b(?:collect\w*|rais\w+|bring|brought|earn\w*|revenues?|money|income|ma[dk]e"
    rf"|take|took|get|got)\b{NEAR}\b(?:in|from|on|through) (?:\w+ )?{_TARIFFS}"
    rf"|{_TARIFFS}{NEAR}\b(?:br(?:ing|ought)|collect\w*|revenues?|generat\w*)\b"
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
    rf"|\b(?:fema|snap|food stamps) (?:pays?|paid)\b|{BANKS_EARNED}"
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
    r"\b(?:grew|shrank|grow|shrink) (?:the |our )?economy\b|"
    rf"\beconom(?:y|ic)\b{NEAR}\b(?:gr[eo]w\w*|shr[aiu]nk\w*|expand\w*|contracted)\b"
    rf"|\b(?:big|size|large)\b{NEAR}\beconomy\b"
)

MORTGAGES = r"\b(?:mortgages?|home (?:equity )?loans?|house loans?)\b(?! (?:interest )?rates?\b)"
LENDING = (
    r"\b(?:deni\w+|deny\w*|reject\w*|turned down|refused|approv\w+|appl(?:y|ied|ying)"
    r"|applica\w+|originat\w+|get|got|getting|(?:take|taken|taking|took) out|lend\w*"
    r"|lent|made|issued|granted)\b"
)
# Loans people ask for and get, not the interest on them.
HOME_LOANS = (
    rf"{LENDING}{NEAR}{MORTGAGES}|{MORTGAGES}{NEAR}{LENDING}"
    rf"|\b(?:how many|number of) (?:\w+ )?{MORTGAGES}|\bhow many\b{NEAR}\brefinanced\b"
    r"(?: (?:their|a|the) (?:mortgages?|homes?))?|\brefinancing\b(?! rates?\b)"
    r"|\b(?:fha|va) (?:home )?(?:loans?|mortgages?)\b"
)
# A question that also says "interest" is about both.
NOT_MORTGAGE_RATES = (
    rf"(?s)^(?!.*\binterest\b).*(?:{HOME_LOANS}|\bhome mortgage disclosure act\b"
    r"|\bmortgage (?:lend\w+|borrowers?|applica\w+|denials?|approvals?|originations?)\b)"
)

COMPANIES_HIRE = (
    r"\b(?:compan(?:y|ies)|business(?:es)?|employers?|firms?) (?:\w+ )?hir(?:e|ing)\b"
)
# "When was it first published?" asks about the past.
NEXT_RELEASE = (
    r"\b(?:when|(?:what|which) (?:day|date|time))\b (?:will|do|does|is|are)\b"
    rf"{NEAR}\b(?:published?|released?|announced?|come out)\b"
)

# A figure of an earlier report. "Published in November" may ask for one too.
REVISED = (
    r"\brevis\w+|\bvintages?\b|\bchanged (?:later|afterwards?)\b"
    r"|\b(?:first|initially|originally|previously) (?:\w+ )?"
    r"(?:report|publish|releas|estimat|announc|sa(?:y|id)\b|count|t(?:ell|old)\b)\w*"
    r"|\b(?:reported|published|released|estimated|announced|said) "
    r"(?:at first|first|initially|originally)\b"
    r"|\b(?:first|initial|original|advance|earlier|previous) "
    r"(?:(?!quarter|half|month|week|year|time|day)\w+ )?"
    r"(?:estimate|figure|number|print|reading|report|release)s?\b"
    r"|\b(?:second|third|advance|preliminary) (?:\w+ ){0,2}?(?:estimate|release)s?\b"
    r"|\b(?:published|reported|released|announced) (?:in|on)\b"
    r"|\breal[- ]time data\b"
)

# Homes, food and weather
HOME_COSTS = (
    r"\b(?:homes?|houses?|housing)\b[^.?!]{0,25}?"
    r"\b(?:cheap\w*|expensive|costs?|affordab\w+|pric\w+|worth)\b"
    r"|\b(?:cost|buy|cheap\w*|expensive) (?:of )?(?:a |an |the )?(?:homes?|houses?|housing)\b"
)
FOOD_STAMPS = r"\b(?:snap|food stamps?|ebt)\b"
# The program's own figures answer this, and the whole budget does not.
SPENT_ON_FOOD_STAMPS = (
    rf"\b(?:federal|government) spen\w+{NEAR}{FOOD_STAMPS}"
    rf"|{FOOD_STAMPS}{NEAR}\b(?:federal|government) spen\w+"
)
_PROGRAM = r"\b(?:medicare|medicaid|medi-cal)\b"
_PROGRAMS = rf"{_PROGRAM}(?:,? (?:and|or) {_PROGRAM})?"
_HEALTH_MONEY = (
    r"\b(?:spen[dt]\w*|costs?|outlays?|budgets?|pays?|paid|payments?|tax\w*|revenues?"
    r"|premiums?|deductibles?|copay\w*|trust fund|contracts?|contractors?|fraud"
    r"|money|dollars)\b"
)
_COVERED = r"\b(?:cover(?:s|ed|age)?|insur(?:ed|ance)(?! program))\b"
# "How many are on Medicare, and how much does it cost?" asks for both.
_SAME_PART = r"(?:(?!\bhow\b)[^.?!]){0,40}?"
# CMS counts people here. What the programs spend is in the budget, and the survey that
# asks people what covers them is Census's.
NOT_ENROLLED = (
    rf"{_HEALTH_MONEY}{_SAME_PART}{_PROGRAMS}|{_PROGRAMS}{_SAME_PART}{_HEALTH_MONEY}"
    rf"|{_COVERED}{_SAME_PART}{_PROGRAMS}|{_PROGRAMS} {_COVERED}"
)
_JOINED = rf"(?:{_PROGRAM}|\bchip\b|\bhealth insurance program\b)"
ENROLLED = rf"{_JOINED}{NEAR}\benroll\w*|\benroll\w*{NEAR}{_JOINED}"
DUALLY_ENROLLED = (
    r"\bdual(?:ly)?[- ]eligib\w+|\bdually[- ]enrolled"
    r"|\bboth medicare and medicaid\b|\bboth medicaid and medicare\b"
)
# "Chips" are something else.
CHIP = (
    r"\b(?:on|in|have|has|had|get|gets|through) chip\b"
    r"|\bchip (?:enroll\w*|program|beneficiar\w*)|\bmedicaid (?:and|or) chip\b"
)
NOT_FOOD_STAMPS = r"\b(?:cold|oh) snaps?\b|\bsnap (?:elections?|decisions?)\b"

# Schools
_PUPILS = r"\b(?:students?|pupils?|kids?|children|(?:\w+[- ])?graders?|schools?)\b"
_SCHOOLWORK = (
    r"\b(?:math|mathematics|reading|test scores?|proficien\w+|academic\w*"
    r"|(?:can|cannot|can't|to) read|read (?:well|better|worse))\b"
)
# "How well do kids read?", "Are students doing worse?" and "the best schools".
HOW_STUDENTS_DO = (
    rf"{_PUPILS}{NEAR}{_SCHOOLWORK}|{_SCHOOLWORK}{NEAR}{_PUPILS}"
    r"|\b(?:students?|schools?|graders?)\b (?:are )?(?:doing|do|perform\w*|learning)\b"
    r"|\b(?:best|worst|better|worse) (?:public )?schools?\b"
)
# Other tests, and scores that are no test at all.
OTHER_SCORES = r"\b(?:sat|act|pisa) (?:math |reading |test )*scores?\b"
HOW_MANY_STUDENTS = (
    r"\bhow many (?:\w+ ){0,2}(?:students|pupils)\b"
    r"(?!.*\b(?:proficien\w+|basic|read|reading|math|scores?)\b)"
)
FOURTH_GRADE = r"\b(?:fourth|4th)[- ]grade\w*|\bgrade 4\b|\belementary school"
EIGHTH_GRADE = r"\b(?:eighth|8th)[- ]grade\w*|\bgrade 8\b|\bmiddle school"
TWELFTH_GRADE = r"\b(?:twelfth|12th)[- ]grade\w*|\bgrade 12\b|\bhigh school"
PANDEMIC = r"\b(?:pandemic|covid\w*|learning loss)\b"
SETS_AGAINST = (
    r"\b(?:compar\w+|than|versus|vs|above|below|average|better|worse|higher|lower)\b"
)
CANNOT_AFFORD_FOOD = (
    rf"\bafford\w*\b{NEAR}\b(?:food|eat|meals?|groceries)\b"
    r"|\benough (?:food|to eat)\b|\bskip\w* meals?\b|\bfood on the table\b"
)
HOW_HOT = (
    r"\bhow (?:hot|cold|warm|cool|wet|dry|rainy)\b"
    rf"|\b(?:winter|spring|summer|autumn)\b{NEAR}\b(?:hot|cold|warm|cool|wet|dry|rainy)\b"
    r"|\b(?:hot|cold|warm|cool|wet|dry|rainy) (?:winter|spring|summer|autumn|fall)\b"
    r"|\b(?:hott|cold|warm|wett|dri)er\b"
)

RENTS_ROSE = (
    r"\b(?:rose|fell|changed) (?:the )?rents?\b|"
    rf"\brents?\b{NEAR}\b(?:r[io]s(?:e|es|en|ing)|gone up|go(?:ing)? up|went up|fall\w*|fell|climb\w*"
    r"|increas\w*|drop\w*|chang\w*)\b"
    r"|\b(?:increase|rise|change|drop|fall|growth|inflation) (?:in|of|for) (?:the )?rents?\b"
    r"|\brent (?:inflation|increases?|growth|index)\b"
)
VACANT_HOMES = r"\b(?:rental|homeowner|housing|home|apartment) vacanc(?:y|ies)\b"
HOW_RICH = r"\bhow (?:rich|wealthy) (?:is|are|was|were)\b"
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
    rf"\buninsured (?:\w+ )?deposit(?:or)?s?\b|\bdeposit(?:or)?s?\b{NEAR}\buninsured\b"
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
    (
        r"\b(?:speak\w*|spoken|languages?)\b",
        "language spoken at home",
    ),
    (r"\bveterans?\b", "veteran status"),
    (
        r"\bwork(?:s|ed|ing)? (?:from|at) home\b|\bremote(?:ly)?\b|\btelework\w*",
        "means of transportation to work, worked from home",
    ),
    (r"\bdisabilit(?:y|ies)\b|\bdisabled\b", "disability status"),
    (r"\b(?:married|divorced|widowed|never married|marital)\b", "marital status"),
    (
        r"\b(?:broadband|internet (?:access|at home|subscription))\b",
        "internet subscription",
    ),
    (r"\bcommut\w+\b|\b(?:travel|trip) to work\b", "travel time to work"),
    (
        r"\b(?:median|average) age\b|\bhow old is (?:the|an) (?:average|typical|median)\b",
        "median age",
    ),
)
ACS_FACTS = "|".join(pattern for pattern, _ in ACS_WORDS)


def acs_words(text: str) -> str:
    """What to search the ACS for, or nothing if the question is about something else."""
    return next((words for pattern, words in ACS_WORDS if re.search(pattern, text)), "")


# Crime
STOLEN = r"\b(?:stolen|robbed|mugged|burglari[sz]ed|burglars?|vandali[sz]ed|raped)\b"
# Other surveys or agencies count these.
OTHER_CRIMES = (
    r"\b(?:hate|war|cyber|white[- ]collar|financial|organized) ?crimes?\b"
    r"|\b(?:identity|wage|retail) theft\b"
)
CRIME = r"\b(?:crimes?|robber(?:y|ies)|burglar(?:y|ies)|assaults?|thefts?|rapes?)\b"


def crime_in_a_place(text: str) -> str:
    """The survey is national, so a crime in a state, county or city is not in it."""
    match = re.search(CRIME, text)
    local = (
        questions.states(text)
        or questions.cities(text)
        or questions.counties(text)
        or questions.names_level(text, "state")
        or questions.names_level(text, "county")
        or re.search(r"\b(?:which|what|my|each|by) (?:\w+ )?cit(?:y|ies)\b", text)
    )
    return match[0] if match and local else ""


_CHILD = r"(?:child\w*|kids?|teen\w*|adolescents?|youths?|students?|boys|girls)"
_ILL = r"(?:obes\w+|overweight|vap(?:e|es|ing)|smok(?:e|es|ing)|diabetes|depress(?:ed|ion)|asthma)"
CHILD_HEALTH = rf"\b{_CHILD}\b{NEAR}\b{_ILL}\b|\b{_ILL}\b{NEAR}\b{_CHILD}\b"
ECONOMIC_DEPRESSION = (
    rf"\beconom\w*\b{NEAR}\bdepression\b|\bdepression\b{NEAR}\beconom\w*"
)
_HAVE = r"\b(?:have|has|had|having|with|living|suffer\w*|diagnos\w+)\b"
# How a question names the health of adults, and the measure of the CDC tools.
HEALTH_WORDS = (
    (r"\bobes\w+|\boverweight\b|\bfattest\b", "obesity"),
    (r"\bvap(?:e|es|ing)\b|\be-?cig\w*", "vaping"),
    (
        (
            r"\bsmok(?:ers?|ing)\b(?! guns?\b)|\btobacco use\b"
            r"|(?<!wildfire )(?<!of )\bsmokes?\b(?! (?:detector|alarm))"
        ),
        "smoking",
    ),
    (r"\bdiabet\w+", "diabetes"),
    (r"\bhigh blood pressure\b|\bhypertension\b", "high_blood_pressure"),
    (r"\bcholesterol\b", "high_cholesterol"),
    # Not the Depression of the 1930s.
    (
        (
            r"(?<!great )(?<!economic )(?<!the )\bdepression\b(?!-era)|\bdepression rate"
            r"|\b(?:clinically )?depressed (?:people|adults|americans)\b"
            r"|\b(?:people|adults|americans|women|men) (?:are |feel )?depressed\b"
        ),
        "depression",
    ),
    (r"\basthma\w*", "asthma"),
    (r"\bcopd\b|\bemphysema\b|\bchronic bronchitis\b", "copd"),
    (r"\barthritis\b", "arthritis"),
    (
        rf"{_HAVE}{NEAR}\b(?:coronary )?heart disease\b|\bcoronary\b",
        "coronary_heart_disease",
    ),
    (rf"{_HAVE}{NEAR}\bstrokes?\b", "stroke"),
    (rf"{_HAVE}{NEAR}\bcancer\b", "cancer"),
    (
        (
            r"\b(?:binge|heavy|excessive) drink\w*|\bdrink(?:s|ing)? (?:too much|alcohol"
            r"|heavily|the most)\b|\balcohol (?:use|consumption)\b"
        ),
        "binge_drinking",
    ),
    (
        (
            r"\bphysical(?:ly)? (?:in)?activ\w+|\bsedentary\b"
            r"|\bexercises? (?:the )?(?:least|less|most|more|enough|regularly)\b"
            r"|\b(?:n't|not|no|never|without|get|enough) exercise\b"
        ),
        "no_exercise",
    ),
    (
        r"\b(?:enough|short) sleep\b|\bsleep[- ]deprived\b|\bsleeps? (?:the )?(?:less|least)\b",
        "short_sleep",
    ),
    (
        r"\bmental distress\b|\b(?:poor|bad|worst|worse) mental health\b",
        "frequent_mental_distress",
    ),
    (
        (
            r"\b(?:poor|bad|ill|fair) health\b"
            r"|\b(?:un)?health(?:ier|iest)\b(?! (?:econom|bank|job|labor|business|finance))"
            r"|\b(?:most|least) (?:un)?healthy\b"
        ),
        "poor_health",
    ),
)
_DEATHS = r"\b(?:die|dies|died|dying|deaths?|dead\w*|mortality|kill\w*|fatal\w*)\b"


def adult_health(text: str) -> str:
    """The health of living adults a question asks about, in its own words."""
    if re.search(_DEATHS, text):
        return ""
    for pattern, _ in HEALTH_WORDS:
        if match := re.search(pattern, text):
            return match[0].strip()
    return ""


def health_measures(text: str) -> list[str]:
    """As the CDC tools name them, in the order of HEALTH_WORDS."""
    return [name for pattern, name in HEALTH_WORDS if re.search(pattern, text)]
