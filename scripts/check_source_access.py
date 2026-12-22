"""Check which agency services answer an automated client from this machine.

Prints a Markdown table. Each address is requested once, with the server's own
User-Agent. A page counts as read only if it holds text the real document
contains, because block pages can also answer HTTP 200. A block is reported,
never worked around.

Set CENSUS_API_KEY to also test a Census data query with a key, and CONTACT_EMAIL
to add a contact address to the User-Agent, because BLS says it may block robots
that carry none. Neither value is printed.
"""

import html
import os
import re
import time
from typing import NamedTuple

import httpx

from unitedstats.core.http import USER_AGENT


class Check(NamedTuple):
    name: str
    url: str
    expected: str  # text, any case, that only the real document contains


CENSUS = "https://api.census.gov/data"
ACS = f"{CENSUS}/2023/acs/acs5"
ACS_QUERY = f"{ACS}?get=NAME,B19013_001E&for=state:06"
LABSTAT = "https://download.bls.gov/pub/time.series"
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
    found = check.expected.lower() in response.text.lower()
    ok = "yes" if response.status_code == 200 and found else "NO"
    # Host and path only: a query string can hold the key.
    final = f"{response.url.host}{response.url.path}"
    note = f"server: {response.headers.get('server', '?')}; read at {final}"
    if response.headers.get("cf-mitigated"):
        note += "; Cloudflare challenge"
    if ok == "NO":
        text = visible_text(response.text)[:500].replace("|", "/")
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
        for check in checks:
            print(run(client, check), flush=True)
            time.sleep(1)


if __name__ == "__main__":
    main()
