"""Read countries, origins, states and years out of a question, to fill in a plan."""

import re

from unitedstats.census.constants import STATE_FIPS

# Trading partners by their everyday name, longest first so that "South Korea" and
# "Guinea-Bissau" win over the shorter names inside them.
PARTNERS = tuple(
    sorted(
        """Afghanistan|Albania|Algeria|Angola|Argentina|Armenia|Aruba|Australia|Austria|
        Azerbaijan|Bahamas|Bahrain|Bangladesh|Barbados|Belarus|Belgium|Belize|Benin|
        Bermuda|Bolivia|Bosnia and Herzegovina|Botswana|Brazil|Brunei|Bulgaria|
        Burkina Faso|Burma|Cambodia|Cameroon|Canada|Cayman Islands|Chad|Chile|China|
        Colombia|Costa Rica|Croatia|Cuba|Cyprus|Czech Republic|
        Democratic Republic of Congo|Denmark|Dominican Republic|Ecuador|Egypt|
        El Salvador|Eritrea|Estonia|Ethiopia|European Union|Fiji|Finland|France|Gabon|
        Georgia|Germany|Ghana|Greece|Greenland|Guatemala|Guinea-Bissau|Guyana|Haiti|
        Honduras|Hong Kong|Hungary|Iceland|India|Indonesia|Iran|Iraq|Ireland|Israel|
        Italy|Ivory Coast|Jamaica|Japan|Jordan|Kazakhstan|Kenya|Kosovo|Kuwait|
        Kyrgyzstan|Laos|Latvia|Lebanon|Lesotho|Liberia|Libya|Lithuania|Luxembourg|
        Macau|Madagascar|Malawi|Malaysia|Mali|Malta|Mauritania|Mauritius|Mexico|
        Moldova|Mongolia|Montenegro|Morocco|Mozambique|Myanmar|Namibia|Nepal|
        Netherlands|New Zealand|Nicaragua|Nigeria|North Korea|Norway|Oman|Pakistan|
        Panama|Papua New Guinea|Paraguay|Peru|Philippines|Poland|Portugal|Qatar|
        Romania|Russia|Rwanda|Saudi Arabia|Senegal|Serbia|Sierra Leone|Singapore|
        Slovakia|Slovenia|Somalia|South Africa|South Korea|South Sudan|Spain|
        Sri Lanka|Suriname|Sweden|Switzerland|Syria|Taiwan|Tajikistan|Tanzania|
        Thailand|Togo|Trinidad and Tobago|Tunisia|Turkey|Turkmenistan|Uganda|Ukraine|
        United Arab Emirates|United Kingdom|Uruguay|Uzbekistan|Venezuela|Vietnam|
        Zambia|Zimbabwe""".replace("\n        ", "").split("|"),
        key=len,
        reverse=True,
    )
)

# Lines of ACS table B03001, Hispanic or Latino Origin by Specific Origin.
ORIGINS = {
    "mexican": "B03001_004", "puerto rican": "B03001_005", "cuban": "B03001_006",
    "dominican": "B03001_007", "costa rican": "B03001_009",
    "guatemalan": "B03001_010", "honduran": "B03001_011", "nicaraguan": "B03001_012",
    "panamanian": "B03001_013", "salvadoran": "B03001_014",
    "argentinean": "B03001_017", "bolivian": "B03001_018", "chilean": "B03001_019",
    "colombian": "B03001_020", "ecuadorian": "B03001_021", "paraguayan": "B03001_022",
    "peruvian": "B03001_023", "uruguayan": "B03001_024", "venezuelan": "B03001_025",
}  # fmt: skip
HISPANIC = "B03001_003"


def _find(names: tuple[str, ...], text: str) -> list[str]:
    found = []
    for name in names:
        pattern = rf"\b{re.escape(name.lower())}s?\b"
        if re.search(pattern, text):
            found.append(name)
            text = re.sub(pattern, " ", text)
    return found


def partners(question: str) -> list[str]:
    return _find(PARTNERS, question.lower().replace("new mexico", "")) or ["World"]


def origins(question: str) -> list[str]:
    text = question.lower().replace("dominican republic", "")
    lines = [ORIGINS[name] for name in _find(tuple(ORIGINS), text)]
    if not lines and re.search(r"\b(hispanic|latin[oa])s?\b", text):
        lines = [HISPANIC]
    return lines


def states(question: str) -> list[str]:
    names = tuple(sorted(STATE_FIPS, key=len, reverse=True))
    return _find(names, question.lower())


def years(question: str) -> list[int]:
    return sorted({int(y) for y in re.findall(r"\b(?:19|20)\d\d\b", question)})


def counties(question: str) -> list[str]:
    """Counties written with their state, as in "Harris County, Texas".

    Several can share it: "Harris and Dallas counties, Texas".
    """
    named = states(question)
    if not named:
        return []
    found = []
    # Text, state, text, state...
    parts = re.split(rf"\b({'|'.join(map(re.escape, named))})\b", question)
    for before, state in zip(parts[::2], parts[1::2], strict=False):
        text = re.sub(r",?\s*(in\s+)?$", "", before)
        last = re.search(r"\b(County|Parish|[Cc]ounties|[Pp]arishes)$", text)
        if not last:
            continue
        shared = last[1].lower() in {"counties", "parishes"}
        kind = "Parish" if last[1].lower().startswith("parish") else "County"
        # From the last one back, for as long as each one is a name.
        here: list[str] = []
        for item in reversed(re.split(r",? and |, ", text)):
            item = re.sub(r"\s*\b([Cc]ounties|[Pp]arishes)$", "", item)
            ends = re.search(r" (County|Parish)$", item)
            if not ends and not shared:
                break
            words = item.removesuffix(ends[0] if ends else "").split()
            name: list[str] = []
            while words and len(name) < 3 and re.match(r"[A-Z]", words[-1]):
                if words[-1] in {"Which", "What", "Compare", "Do", "Did", "Is", "Are"}:
                    break
                name.insert(0, words.pop())
            if not name:
                break
            here.insert(0, f"{' '.join(name)} {kind}, {state}")
            if words:  # the sentence before the first name
                break
        found += here
    return list(dict.fromkeys(found))


def ranking(question: str) -> dict[str, str | bool] | None:
    """What to order places by, if the question asks which state or county leads."""
    text = question.lower()
    if not re.search(
        r"\b(which|what|top|list|rank\w*)\b.*\b(states|count(y|ies))\b", text
    ):
        return None
    lowest = bool(
        re.search(r"\b(los\w+|lost|declin\w+|shr[aiu]nk\w*|smallest|fewest)\b", text)
    )
    if re.search(r"\b(fast\w*|percent|rate)\b", text):
        by = "percent_change"
    elif (
        lowest
        and not re.search(r"\b(smallest|fewest)\b", text)
        or re.search(r"\b(gr[eo]w\w*|gain\w*|add\w*)\b", text)
    ):
        by = "change"
    else:
        by = "population"
    return {"rank_by": by} | ({"lowest": True} if lowest else {})
