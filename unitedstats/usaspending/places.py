"""The names and codes the API filters by, and how a question or a caller writes them.

The API answers zero, not an error, for a name it does not know, so every name is
checked here first. The lists were read from its references/ endpoints on 2026-12-24;
scripts/live_check_usaspending.py says when they change.
"""

import re
from typing import NamedTuple

from unitedstats.census import questions
from unitedstats.core.errors import InvalidInput


class Named(NamedTuple):
    code: str
    name: str


def _table(text: str) -> dict[str, Named]:
    rows = (line.split("|") for line in text.strip().splitlines())
    return {code: Named(code, name) for code, name in rows}


AGENCIES = _table(
    """
AAHC|400 Years of African-American History Commission
USAB|Access Board
ACUS|Administrative Conference of the U.S.
ACHP|Advisory Council on Historic Preservation
USADF|African Development Foundation
USAID|Agency for International Development
ABMC|American Battle Monuments Commission
ARC|Appalachian Regional Commission
AFRH|Armed Forces Retirement Home
GOLDWATER|Barry Goldwater Scholarship and Excellence In Education Foundation
HERITAGEABROAD|Commission for the Preservation of America's Heritage Abroad
CFA|Commission of Fine Arts
USCCR|Commission on Civil Rights
ABILITYONE|Committee for Purchase from People Who Are Blind or Severely Disabled
CFTC|Commodity Futures Trading Commission
CFPB|Consumer Financial Protection Bureau
CPSC|Consumer Product Safety Commission
CNCS|Corporation for National and Community Service
USACE|Corps of Engineers - Civil Works
CIGIE|Council of the Inspectors General on Integrity and Efficiency
CSOSA|Court Services and Offender Supervision Agency
DNFSB|Defense Nuclear Facilities Safety Board
DRA|Delta Regional Authority
DENALI|Denali Commission
USDA|Department of Agriculture
DOC|Department of Commerce
DOD|Department of Defense
ED|Department of Education
DOE|Department of Energy
HHS|Department of Health and Human Services
DHS|Department of Homeland Security
HUD|Department of Housing and Urban Development
DOJ|Department of Justice
DOL|Department of Labor
DOS|Department of State
DOT|Department of Transportation
VA|Department of Veterans Affairs
DOI|Department of the Interior
TREAS|Department of the Treasury
DC COURTS|District of Columbia Courts
EAC|Election Assistance Commission
EPA|Environmental Protection Agency
EEOC|Equal Employment Opportunity Commission
EOP|Executive Office of the President
EXIM|Export-Import Bank of the United States
FCSIC|Farm Credit System Insurance Corporation
FCC|Federal Communications Commission
FDIC|Federal Deposit Insurance Corporation
FEC|Federal Election Commission
FFIEC|Federal Financial Institutions Examination Council
FLRA|Federal Labor Relations Authority
FMC|Federal Maritime Commission
FMCS|Federal Mediation and Conciliation Service
FMSHRC|Federal Mine Safety and Health Review Commission
FPISC|Federal Permitting Improvement Steering Council
FTC|Federal Trade Commission
GSA|General Services Administration
GAO|Government Accountability Office
GCERC|Gulf Coast Ecosystem Restoration Council
TRUMAN|Harry S Truman Scholarship Foundation
IMLS|Institute of Museum and Library Services
IAF|Inter-American Foundation
USITC|International Trade Commission
MADISON|James Madison Memorial Fellowship Foundation
JUSFC|Japan-United States Friendship Commission
KENNEDY CENTER|John F. Kennedy Center for the Performing Arts
MMC|Marine Mammal Commission
MSPB|Merit Systems Protection Board
MCC|Millennium Challenge Corporation
UDALL|Morris K. Udall and Stewart L. Udall Foundation
NASA|National Aeronautics and Space Administration
NARA|National Archives and Records Administration
NCPC|National Capital Planning Commission
NCD|National Council on Disability
NCUA|National Credit Union Administration
NEA|National Endowment for the Arts
NEH|National Endowment for the Humanities
NLRB|National Labor Relations Board
NMB|National Mediation Board
NSF|National Science Foundation
NTSB|National Transportation Safety Board
NBRC|Northern Border Regional Commission
NRC|Nuclear Regulatory Commission
NWTRB|Nuclear Waste Technical Review Board
OSHRC|Occupational Safety and Health Review Commission
OGE|Office of Government Ethics
ONHIR|Office of Navajo and Hopi Indian Relocation
OPM|Office of Personnel Management
OSC|Office of Special Counsel
OPIC|Overseas Private Investment Corporation
PCORTF|Patient-Centered Outcomes Research Trust Fund
PC|Peace Corps
PBGC|Pension Benefit Guaranty Corporation
PRESIDIO|Presidio Trust
PCLOB|Privacy and Civil Liberties Oversight Board
PBRB|Public Buildings Reform Board
RRB|Railroad Retirement Board
SEC|Securities and Exchange Commission
SSS|Selective Service System
SBA|Small Business Administration
SSA|Social Security Administration
SCRC|Southeast Crescent Regional Commission
SBRC|Southwest Border Regional Commission
STB|Surface Transportation Board
USAGM|U.S. Agency for Global Media
USICH|U.S. Interagency Council on Homelessness
DFC|U.S. International Development Finance Corporation
CSB|United States Chemical Safety Board
CAVC|United States Court of Appeals for Veterans Claims
USTDA|United States Trade and Development Agency
VEF|Vietnam Education Foundation
"""
)
STATES = _table(
    """
AK|Alaska
AL|Alabama
AR|Arkansas
AS|American Samoa
AZ|Arizona
CA|California
CO|Colorado
CT|Connecticut
DC|District of Columbia
DE|Delaware
FL|Florida
GA|Georgia
GU|Guam
HI|Hawaii
IA|Iowa
ID|Idaho
IL|Illinois
IN|Indiana
KS|Kansas
KY|Kentucky
LA|Louisiana
MA|Massachusetts
MD|Maryland
ME|Maine
MI|Michigan
MN|Minnesota
MO|Missouri
MP|Northern Mariana Islands
MS|Mississippi
MT|Montana
NC|North Carolina
ND|North Dakota
NE|Nebraska
NH|New Hampshire
NJ|New Jersey
NM|New Mexico
NV|Nevada
NY|New York
OH|Ohio
OK|Oklahoma
OR|Oregon
PA|Pennsylvania
PR|Puerto Rico
RI|Rhode Island
SC|South Carolina
SD|South Dakota
TN|Tennessee
TX|Texas
UT|Utah
VA|Virginia
VI|U.S. Virgin Islands
VT|Vermont
WA|Washington
WI|Wisconsin
WV|West Virginia
WY|Wyoming
"""
)
COUNTRIES = _table(
    """
ABW|Aruba
AFG|Afghanistan
AGO|Angola
AIA|Anguilla
ALB|Albania
AND|Andorra
ARE|United Arab Emirates
ARG|Argentina
ARM|Armenia
ATA|Antarctica
ATF|French Southern and Antarctic Lands
ATG|Antigua and Barbuda
AUS|Australia
AUT|Austria
AX2|Guantanamo Bay Naval Base
AZE|Azerbaijan
BDI|Burundi
BEL|Belgium
BEN|Benin
BES|Bonaire, Sint Eustatius, and Saba
BFA|Burkina Faso
BGD|Bangladesh
BGR|Bulgaria
BHR|Bahrain
BHS|Bahamas, The
BIH|Bosnia and Herzegovina
BLM|Saint Barthelemy
BLR|Belarus
BLZ|Belize
BMU|Bermuda
BOL|Bolivia
BRA|Brazil
BRB|Barbados
BRN|Brunei
BTN|Bhutan
BVT|Bouvet Island
BWA|Botswana
CAF|Central African Republic
CAN|Canada
CCK|Cocos (Keeling) Islands
CHE|Switzerland
CHL|Chile
CHN|China
CIV|Cote D'Ivoire
CMR|Cameroon
COD|Congo (Kinshasa)
COG|Congo (Brazzaville)
COK|Cook Islands
COL|Colombia
COM|Comoros
CPT|Clipperton Island
CPV|Cabo Verde
CRI|Costa Rica
CUB|Cuba
CUW|Curacao
CXR|Christmas Island
CYM|Cayman Islands
CYP|Cyprus
CZE|Czech Republic
DEU|Germany
DGA|Diego Garcia
DJI|Djibouti
DMA|Dominica
DNK|Denmark
DOM|Dominican Republic
DZA|Algeria
ECU|Ecuador
EGY|Egypt
ERI|Eritrea
ESH|Western Sahara
ESP|Spain
EST|Estonia
ETH|Ethiopia
FIN|Finland
FJI|Fiji
FLK|Falkland Islands (Islas Malvinas)
FRA|France
FRO|Faroe Islands
FSM|Micronesia, Federated States of
GAB|Gabon
GBR|United Kingdom
GEO|Georgia
GGY|Guernsey
GHA|Ghana
GIB|Gibraltar
GIN|Guinea
GLP|Guadeloupe
GMB|Gambia, The
GNB|Guinea-Bissau
GNQ|Equatorial Guinea
GRC|Greece
GRD|Grenada
GRL|Greenland
GTM|Guatemala
GUF|French Guiana
GUY|Guyana
HKG|Hong Kong
HMD|Heard Island and Mcdonald Islands
HND|Honduras
HRV|Croatia
HTI|Haiti
HUN|Hungary
IDN|Indonesia
IMN|Isle of Man
IND|India
IOT|British Indian Ocean Territory
IRL|Ireland
IRN|Iran
IRQ|Iraq
ISL|Iceland
ISR|Israel
ITA|Italy
JAM|Jamaica
JEY|Jersey
JOR|Jordan
JPN|Japan
KAZ|Kazakhstan
KEN|Kenya
KGZ|Kyrgyzstan
KHM|Cambodia
KIR|Kiribati
KNA|Saint Kitts and Nevis
KOR|Korea, South
KWT|Kuwait
LAO|Laos
LBN|Lebanon
LBR|Liberia
LBY|Libya
LCA|Saint Lucia
LIE|Liechtenstein
LKA|Sri Lanka
LSO|Lesotho
LTU|Lithuania
LUX|Luxembourg
LVA|Latvia
MAC|Macau
MAF|Saint Martin
MAR|Morocco
MCO|Monaco
MDA|Moldova
MDG|Madagascar
MDV|Maldives
MEX|Mexico
MHL|Marshall Islands
MKD|Macedonia
MLI|Mali
MLT|Malta
MMR|Burma
MNE|Montenegro
MNG|Mongolia
MOZ|Mozambique
MRT|Mauritania
MSR|Montserrat
MTQ|Martinique
MUS|Mauritius
MWI|Malawi
MYS|Malaysia
MYT|Mayotte
NAM|Namibia
NCL|New Caledonia
NER|Niger
NFK|Norfolk Island
NGA|Nigeria
NIC|Nicaragua
NIU|Niue
NLD|Netherlands
NOR|Norway
NPL|Nepal
NRU|Nauru
NZL|New Zealand
OMN|Oman
PAK|Pakistan
PAN|Panama
PCN|Pitcairn Islands
PER|Peru
PHL|Philippines
PLW|Palau
PNG|Papua New Guinea
POL|Poland
PRK|Korea, North
PRT|Portugal
PRY|Paraguay
PYF|French Polynesia
QAT|Qatar
REU|Reunion
ROU|Romania
RUS|Russia
RWA|Rwanda
SAU|Saudi Arabia
SDN|Sudan
SEN|Senegal
SGP|Singapore
SGS|South Georgia and South Sandwich Islands
SHN|Saint Helena, Ascension, and Tristan da Cunha
SLB|Solomon Islands
SLE|Sierra Leone
SLV|El Salvador
SMR|San Marino
SOM|Somalia
SPM|Saint Pierre and Miquelon
SRB|Serbia
SSD|South Sudan
STP|Sao Tome and Principe
SUR|Suriname
SVK|Slovakia
SVN|Slovenia
SWE|Sweden
SWZ|Swaziland
SXM|Sint Maarten
SYC|Seychelles
SYR|Syria
TCA|Turks and Caicos Islands
TCD|Chad
TGO|Togo
THA|Thailand
TJK|Tajikistan
TKL|Tokelau
TKM|Turkmenistan
TLS|Timor-Leste
TON|Tonga
TTO|Trinidad and Tobago
TUN|Tunisia
TUR|Turkey
TUV|Tuvalu
TWN|Taiwan
TZA|Tanzania
UGA|Uganda
UKR|Ukraine
UMI|United States Minor Outlying Islands
URY|Uruguay
USA|United States
UZB|Uzbekistan
VAT|Vatican City
VCT|Saint Vincent and the Grenadines
VEN|Venezuela
VGB|Virgin Islands, British
VNM|Vietnam
VUT|Vanuatu
WLF|Wallis and Futuna
WSM|Samoa
XAC|Ashmore and Cartier Islands
XBI|Bassas da India
XCS|Coral Sea Islands
XEU|Europa Island
XGL|Glorioso Islands
XGZ|Gaza Strip
XJM|Jan Mayen
XJN|Juan de Nova Island
XKS|Kosovo
XPR|Paracel Islands
XQZ|Akrotiri
XSP|Spratly Islands
XSV|Svalbard
XTR|Tromelin Island
XWB|West Bank
XXD|Dhekelia
YEM|Yemen
ZAF|South Africa
ZMB|Zambia
ZWE|Zimbabwe
"""
)
# Everyday names the API writes another way.
ALIASES = {
    "bahamas": "BHS",
    "cape verde": "CPV",
    "czechia": "CZE",
    "democratic republic of congo": "COD",
    "democratic republic of the congo": "COD",
    "eswatini": "SWZ",
    "gambia": "GMB",
    "ivory coast": "CIV",
    "myanmar": "MMR",
    "north macedonia": "MKD",
    "republic of the congo": "COG",
    "turkiye": "TUR",
    "türkiye": "TUR",
    "uk": "GBR",
    "us": "USA",
}
AGENCY_ALIASES = {
    "pentagon": "DOD",
    "defense department": "DOD",
    "army corps of engineers": "USACE",
    "u.s. agency for international development": "USAID",
    "united states agency for international development": "USAID",
}
# Names of a part or a programme of a department. The filter takes whole departments
# only, so these are refused: the department's figure is not an answer about them.
AGENCY_PARTS = {
    "nih": "HHS",
    "national institutes of health": "HHS",
    "medicare": "HHS",
}


def _key(text: str) -> str:
    """'Korea, South' and 'south korea' are the same place."""
    text = " ".join(text.lower().replace("&", "and").split())
    last, comma, first = text.partition(", ")
    return f"{first} {last}" if comma and ", " not in first else text


def _find(
    text: str, table: dict[str, Named], aliases: dict[str, str], kind: str
) -> Named:
    if text.strip().upper() in table:
        return table[text.strip().upper()]
    key = _key(text).removeprefix("the ")
    if key in aliases:
        return table[aliases[key]]
    names = {_key(row.name).removeprefix("the "): row for row in table.values()}
    if key in names:
        return names[key]
    near = [row for name, row in names.items() if key and key in name]
    hint = "; ".join(f"{row.name} ({row.code})" for row in near[:8])
    raise InvalidInput(
        f"USAspending has no {kind} called {text[:80]!r}."
        + (f" Did you mean: {hint}?" if hint else f" Write its {_HOW[kind]}.")
    )


_HOW = {
    "agency": "full name or abbreviation, such as 'Department of State' or 'NASA'",
    "state": "name or postal code, such as 'Texas' or 'TX'",
    "country": "name or three-letter code, such as 'Ecuador' or 'ECU'",
}


def agency(text: str) -> Named:
    whole = AGENCY_PARTS.get(_key(text).removeprefix("the "))
    if whole is not None:
        name = AGENCIES[whole].name
        raise InvalidInput(
            f"{text.strip()} is only a part of the {name}, and these tools have "
            f"figures for the whole department only. Pass agency={whole!r} for those, "
            f"and say that they cover all of the {name}."
        )
    return _find(text, AGENCIES, AGENCY_ALIASES, "agency")


def state(text: str) -> Named:
    return _find(text, STATES, {}, "state")


def country(text: str) -> Named:
    return _find(text, COUNTRIES, ALIASES, "country")


def agencies_in(question: str) -> list[str]:
    """Abbreviations of the agencies a question names, in full or as 'NASA'."""
    text = question.lower()
    found = []
    for code, row in AGENCIES.items():
        name = row.name.lower()
        short = name.removeprefix("department of ").removeprefix("the ")
        forms = [name, *(k for k, v in AGENCY_ALIASES.items() if v == code)]
        if short != name:
            forms.append(f"{short} department")
        named = any(re.search(rf"\b{re.escape(form)}\b", text) for form in forms)
        if named or re.search(rf"\b{re.escape(code)}\b", question):
            found.append(code)
    return found


def countries_in(question: str) -> list[str]:
    """Countries a question names. 'Georgia' alone is read as the state."""
    text = re.sub(r"\b(united states|new mexico)\b", "", question.lower())
    states = questions.states(question)
    return [
        name
        for name in questions.partners(text)
        if name not in ("World", "European Union", *states)
    ]
