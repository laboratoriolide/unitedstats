"""Search the document library just built from the agencies' real pages.

    UNITEDSTATS_DOCS_FILE=library.json.gz python scripts/live_check_docs.py

Each question must find, among its first three passages, a section with the right title
in the right document. Exits with an error if any does not.
"""

import asyncio
import sys

from unitedstats.docs import library
from unitedstats.docs.documents import DOCUMENTS
from unitedstats.docs.tools import us_search_docs

# Question, document, and words of the title of the section.
CASES = (
    ("What is gross rent?", "census-acs-definitions", "Gross Rent"),
    ("definition of household", "census-acs-definitions", "Household"),
    ("¿Qué es el alquiler bruto?", "census-acs-definitions", "Gross Rent"),
    ("poverty status", "census-acs-definitions", "Poverty"),
    ("How is a family defined in the CPS?", "census-cps-definitions", "Family"),
    ("unemployed in the CPS", "census-cps-definitions", "Unemployed"),
    ("margins of error", "census-acs-accuracy", "Margins of Error"),
    ("net international migration", "census-population-methods", "Net International"),
    ("general imports", "census-trade-definitions", "General Imports"),
    ("What is gross domestic product?", "bea-glossary", "Gross domestic product"),
    ("personal income", "bea-glossary", "Personal income"),
    ("change in private inventories", "bea-nipa-handbook", "PRIVATE INVENTORIES"),
    ("commodity-flow method", "bea-glossary", "Commodity flow method"),
    ("industrial production weighting", "frb-g17-methods", "Weighting"),
    ("capacity utilization methodology", "frb-g17-methods", "Capacity Utilization"),
    ("securitized loans", "frb-g19-about", "Securitized Loans"),
    ("Is the HPI adjusted for inflation?", "fhfa-hpi-faq", "adjusted for inflation"),
)


async def main() -> None:
    problems = []
    shelf, _ = await library.load()
    for document in DOCUMENTS:
        entries = [e for e in shelf.entries if e.document.doc_id == document.doc_id]
        print(f"\n{document.doc_id}: {len(entries)} sections")
        for entry in entries[:: max(1, len(entries) // 25)]:
            print(f"   {len(entry.section.text):5}  {entry.section.heading[:110]}")
        if not entries:
            problems.append(f"{document.doc_id} is empty")
    print()
    for question, doc_id, expected in CASES:
        found = (await us_search_docs(question, top=3)).passages
        good = any(
            p.section_id.startswith(f"{doc_id}:")
            and expected.lower() in p.heading.lower()
            for p in found
        )
        print("ok  " if good else "FAIL", question)
        for passage in found:
            print("      ", passage.section_id, passage.heading[:80])
        if not good:
            problems.append(question)
    if problems:
        sys.exit("FAILED: " + "; ".join(problems))
    print("OK")


asyncio.run(main())
