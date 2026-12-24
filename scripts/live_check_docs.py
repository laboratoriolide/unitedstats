"""Search the document library just built from the agencies' real pages.

    UNITEDSTATS_DOCS_FILE=library.json.gz python scripts/live_check_docs.py

Each question must find, among its first passages, one from the right document that has
the words of the agency's definition. Exits with an error if any does not.
"""

import asyncio
import sys

from unitedstats.docs import library
from unitedstats.docs.documents import DOCUMENTS
from unitedstats.docs.tools import us_read_doc, us_search_docs

# Question, document, and words that its section must have.
CASES = (
    ("What is gross rent?", "census-acs-definitions", "utilities"),
    ("definition of household", "census-acs-definitions", "housing unit"),
    ("How is a family defined in the CPS?", "census-cps-definitions", "householder"),
    ("margin of error formula", "census-acs-accuracy", "margin of error"),
    ("net international migration", "census-population-methods", "migration"),
    ("general imports", "census-trade-definitions", "import"),
    ("What is gross domestic product?", "bea-glossary", "goods and services"),
    ("personal consumption expenditures", "bea-nipa-handbook", "households"),
    ("change in private inventories", "bea-nipa-handbook", "inventories"),
    ("capacity utilization", "frb-g17-methods", "capacity"),
    ("securitized loans consumer credit", "frb-g19-about", "securitized"),
    ("house price index repeat sales", "fhfa-hpi-faq", "sales"),
)


async def main() -> None:
    problems = []
    shelf, _ = await library.load()
    for document in DOCUMENTS:
        entries = [e for e in shelf.entries if e.document.doc_id == document.doc_id]
        print(f"\n{document.doc_id}: {len(entries)} sections")
        for entry in entries[:: max(1, len(entries) // 12)]:
            print(f"   {len(entry.section.text):5}  {entry.section.heading[:90]}")
        if not entries:
            problems.append(f"{document.doc_id} is empty")
    print()
    for question, doc_id, expected in CASES:
        found = (await us_search_docs(question)).passages
        texts = [
            (await us_read_doc(p.section_id)).sections[0].text.lower()
            for p in found
            if p.section_id.startswith(f"{doc_id}:")
        ]
        good = any(expected in " ".join(text.split()) for text in texts)
        print("ok  " if good else "FAIL", question)
        for passage in found[:3]:
            print("      ", passage.section_id, passage.heading[:80])
        if not good:
            problems.append(question)
    if problems:
        sys.exit("FAILED: " + "; ".join(problems))
    print("OK")


asyncio.run(main())
