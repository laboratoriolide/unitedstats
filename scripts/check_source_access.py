"""Check which agency services answer an automated client from this machine.

Prints a Markdown table. Each address is requested once, with the server's own
User-Agent, and only if the host's robots.txt allows it. A page counts as read only
if a pattern from the real document is found in it, because block pages can also
answer HTTP 200. Zip and Excel files are unpacked first. A block is reported, never
worked around.

Set CENSUS_API_KEY or BEA_API_KEY to also test data queries that need a key, and
CONTACT_EMAIL to add a contact address to the User-Agent, because BLS says it may
block robots that carry none. None of these values is printed.
"""

import html
import io
import os
import re
import time
import zipfile
from typing import NamedTuple
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from unitedstats.core.http import USER_AGENT


class Check(NamedTuple):
    name: str
    url: str
    expected: str  # pattern, any case, that only the real document matches
    api: bool = False  # an API offered to programs, so robots.txt is not consulted


CENSUS = "https://api.census.gov/data"
ACS = f"{CENSUS}/2023/acs/acs5"
ACS_QUERY = f"{ACS}?get=NAME,B19013_001E&for=state:06"
LABSTAT = "https://download.bls.gov/pub/time.series"
ACS_FILES = "https://www2.census.gov/programs-surveys/acs/summary_file"
BEA_API = "https://apps.bea.gov/api/data"
BEA_HANDBOOK = "https://www.bea.gov/resources/methodologies/nipa-handbook/pdf"

CHECKS = [
    Check("Census: ACS value, no key", ACS_QUERY, '"B19013_001E"'),
    Check("Census: dataset catalogue", f"{CENSUS}.json", '"dataset"'),
    Check("Census: ACS variables.json", f"{ACS}/variables.json", "B19013_001E"),
    Check("Census: ACS groups.json", f"{ACS}/groups.json", "B19013"),
    Check("Census: ACS geography.json", f"{ACS}/geography.json", '"fips"'),
    Check(
        "Census: release calendar",
        "https://www.census.gov/economic-indicators/calendar-listview.html",
        "housing starts",
    ),
    Check(
        "BLS: data API v1",
        "https://api.bls.gov/publicAPI/v1/timeseries/data/CUUR0000SA0",
        "REQUEST_SUCCEEDED",
        api=True,
    ),
    Check(
        "BLS: Handbook of Methods index",
        "https://www.bls.gov/opub/hom/",
        "handbook of methods",
    ),
    Check(
        "BLS: Handbook, CPI chapter",
        "https://www.bls.gov/opub/hom/cpi/home.htm",
        "consumer price index",
    ),
    Check("BLS: LABSTAT CPI items", f"{LABSTAT}/cu/cu.item", "item_code"),
    Check("BLS: LABSTAT CPI series", f"{LABSTAT}/cu/cu.series", "CUUR0000SA0"),
    Check(
        "BLS: release calendar",
        "https://www.bls.gov/schedule/news_release/bls.ics",
        "BEGIN:VEVENT",
    ),
    Check(
        "BEA: release calendar",
        "https://www.bea.gov/news/schedule/ics/online-calendar-subscription.ics",
        "BEGIN:VEVENT",
    ),
    Check("BEA: NIPA Handbook", f"{BEA_HANDBOOK}/all-chapters.pdf", "%PDF-"),
    Check(
        "Census file: ACS 2025 1-year, B19013",
        f"{ACS_FILES}/2025/table-based-SF/data/1YRData/acsdt1y2025-b19013.dat",
        r"0100000US\|84780\|215",
    ),
    Check(
        "Census file: ACS 2025 1-year, B03001",
        f"{ACS_FILES}/2025/table-based-SF/data/1YRData/acsdt1y2025-b03001.dat",
        r"\b1068919\|39874\b",
    ),
    Check(
        "Census file: ACS 2024 1-year, B03001",
        f"{ACS_FILES}/2024/table-based-SF/data/1YRData/acsdt1y2024-b03001.dat",
        r"\b1044023\|36540\b",
    ),
    Check(
        "Census file: ACS 2024 5-year, B19013",
        f"{ACS_FILES}/2024/table-based-SF/data/5YRData/acsdt5y2024-b19013.dat",
        r"0100000US\|\d+\|\d+",
    ),
    Check(
        "Census file: ACS 2025 1-year, places",
        f"{ACS_FILES}/2025/table-based-SF/documentation/Geos20251YR.txt",
        r"0100000US",
    ),
    Check(
        "Census file: ACS 2025 1-year, table shells",
        f"{ACS_FILES}/2025/table-based-SF/documentation/ACS20251YR_Table_Shells.txt",
        r"B19013_E?001",
    ),
    Check(
        "Census file: goods trade, country.xlsx",
        "https://www.census.gov/foreign-trade/balance/country.xlsx",
        r"\bEcuador\b",
    ),
    Check(
        "Census file: income report, table1.xlsx",
        "https://www2.census.gov/programs-surveys/demo/tables/p60/289/table1.xlsx",
        r"\b87,?460\b",
    ),
    Check(
        "BEA file: past GDP estimates, gdp-gdi-vintage-history.xlsx",
        "https://www.bea.gov/sites/default/files/2026-11/gdp-gdi-vintage-history.xlsx",
        r"\bvintage\b",
    ),
]


def bea_api_checks(key: str) -> list[Check]:
    query = f"{BEA_API}?UserID={key}&method=GetData&ResultFormat=JSON"
    return [
        Check(
            "BEA API: real GDP growth, with key",
            f"{query}&datasetname=NIPA&TableName=T10101&Frequency=Q&Year=2026",
            r'"A191RL"[^}]*2026Q3[^}]*',
            api=True,
        ),
        Check(
            "BEA API: state price levels, with key",
            f"{query}&datasetname=Regional&TableName=SARPP&LineCode=1"
            "&GeoFips=STATE&Year=2025",
            r'"California"[^}]*111\.3[^}]*',
            api=True,
        ),
    ]


def where_am_i() -> str:
    """The Azure region, from the metadata service every Azure machine has."""
    try:
        response = httpx.get(
            "http://169.254.169.254/metadata/instance/compute/location",
            params={"api-version": "2021-02-01", "format": "text"},
            headers={"Metadata": "true"},
            timeout=5,
            trust_env=False,
        )
    except httpx.HTTPError:
        return "not an Azure machine (no Azure metadata service)"
    if response.status_code != 200:
        return "not confirmed as Azure"
    return f"Azure, region {response.text.strip()}"


def readable(content: bytes) -> str:
    """The body as text; for a zip or Excel file, the text of what is inside."""
    if not content.startswith(b"PK"):
        return content.decode("utf-8", "replace")
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        members = [archive.read(name) for name in archive.namelist()]
    return "\n".join(member.decode("utf-8", "replace") for member in members)


def robots_rules(client: httpx.Client, url: str) -> RobotFileParser:
    """The host's robots.txt. With no such file, everything is allowed."""
    parts = urlsplit(url)
    rules = RobotFileParser()
    try:
        response = client.get(f"{parts.scheme}://{parts.netloc}/robots.txt")
        found = response.status_code == 200
    except httpx.HTTPError:
        found = False
    rules.parse(response.text.splitlines() if found else [])
    return rules


def visible_text(page: str) -> str:
    """The words a reader would see on a refusal page, on one line."""
    page = re.sub(r"(?is)<(script|style|head)\b.*?</\1>|<[^>]+>", " ", page)
    return " ".join(html.unescape(page).split())


def run(client: httpx.Client, check: Check) -> str:
    start = time.monotonic()
    try:
        response = client.get(check.url)
    except httpx.HTTPError as exc:
        return f"| {check.name} | NO | {type(exc).__name__} | | | |"
    seconds = time.monotonic() - start
    text = readable(response.content)
    found = re.search(check.expected, text, re.IGNORECASE)
    ok = "yes" if response.status_code == 200 and found else "NO"
    # Host and path only: a query string can hold the key.
    final = f"{response.url.host}{response.url.path}"
    changed = response.headers.get("last-modified", "not stated")
    note = f"file date: {changed}; "
    note += f"server: {response.headers.get('server', '?')}; read at {final}"
    if response.headers.get("cf-mitigated"):
        note += "; Cloudflare challenge"
    if found:
        note += f"; found: {found[0][:150].replace('|', ' / ')}"
    if ok == "NO":
        text = visible_text(text[:20_000])[:500].replace("|", "/")
        note += f"; page says: {text}"
    return (
        f"| {check.name} | {ok} | HTTP {response.status_code} "
        f"| {len(response.content):,} | {seconds:.1f} | {note} |"
    )


def main() -> None:
    checks = list(CHECKS)
    if key := os.environ.get("CENSUS_API_KEY"):
        url = f"{ACS_QUERY}&key={key}"
        checks.insert(1, Check("Census: ACS value, with key", url, '"B19013_001E"'))
    if key := os.environ.get("BEA_API_KEY"):
        checks += bea_api_checks(key)
    user_agent = USER_AGENT
    if email := os.environ.get("CONTACT_EMAIL"):
        user_agent += f" {email}"
    print(f"Machine: {where_am_i()}")
    print(f"Contact address in the User-Agent: {'yes' if email else 'no'}\n")
    print("| Source | Read | Answer | Bytes | Seconds | Detail |")
    print("| --- | --- | --- | --- | --- | --- |")
    with httpx.Client(
        headers={"User-Agent": user_agent}, timeout=60, follow_redirects=True
    ) as client:
        rules: dict[str, RobotFileParser] = {}
        for check in checks:
            host = urlsplit(check.url).netloc
            if host not in rules:
                rules[host] = robots_rules(client, check.url)
            if not check.api and not rules[host].can_fetch(USER_AGENT, check.url):
                print(f"| {check.name} | NO | robots.txt disallows it | | | |")
                continue
            print(run(client, check), flush=True)
            time.sleep(1)


if __name__ == "__main__":
    main()
