"""Ask the server each question the way a client would, and compare the answers.

plan_query gets the question, its steps run through call_tool, and each figure is
computed from what comes back. No AI model takes part, so this tests the server's data
and warnings, not what a model writes with them.
"""

import json
import math
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Literal

from fastmcp import Client
from fastmcp.exceptions import ToolError

from benchmark.questions import Check, Question
from unitedstats.bls import client as bls_client
from unitedstats.census import files as census_files
from unitedstats.core import cache
from unitedstats.core.errors import NotFound
from unitedstats.core.http import Download
from unitedstats.server import mcp

REPLIES = Path(__file__).parent / "replies"
BLS_REPLIES = REPLIES / "bls.json"
CENSUS_REPLIES = REPLIES / "census"

Status = Literal["PASS", "FAIL", "REVISED", "PENDING"]


@dataclass(frozen=True)
class Outcome:
    question: Question
    label: str
    status: Status
    detail: str


@contextmanager
def saved_replies() -> Iterator[None]:
    """Answer from the saved replies, as the agencies did on the day of saving."""
    rows = json.loads(BLS_REPLIES.read_text())["series"]

    async def post(url: str, body: dict[str, Any]) -> dict[str, Any]:
        years = range(int(body["startyear"]), int(body["endyear"]) + 1)
        series = [
            {
                "seriesID": s,
                "data": [r for r in rows.get(s, []) if int(r["year"]) in years],
            }
            for s in body["seriesid"]
        ]
        return {
            "status": "REQUEST_SUCCEEDED",
            "message": [],
            "Results": {"series": series},
        }

    with _replaced_post(post), _saved_census_files():
        yield


@contextmanager
def _saved_census_files() -> Iterator[None]:
    def content(url: str) -> bytes:
        path = CENSUS_REPLIES / url.split("/")[-1]
        if not path.exists():
            raise NotFound(f"No saved copy of {url}.")
        return path.read_bytes()

    async def get_file(url: str) -> Download:
        return Download(content(url), datetime(2026, 12, 23, tzinfo=UTC), None)

    async def first_lines(url: str, past_end: Any) -> bytes:
        return content(url)

    original = census_files.get_file, census_files._first_lines
    census_files.clear()
    census_files.get_file, census_files._first_lines = get_file, first_lines
    try:
        yield
    finally:
        census_files.get_file, census_files._first_lines = original
        census_files.clear()


@contextmanager
def recording(path: Path) -> Iterator[None]:
    """Call BLS for real and save what it answers."""
    original = bls_client.post_json
    rows: dict[str, list[dict[str, Any]]] = {}

    async def post(url: str, body: dict[str, Any]) -> dict[str, Any]:
        payload = await original(url, body)
        if payload.get("status") == "REQUEST_SUCCEEDED":
            rows.update(
                {s["seriesID"]: s["data"] for s in payload["Results"]["series"]}
            )
        return payload

    with _replaced_post(post):
        yield
    saved = {"saved_on": f"{datetime.now(UTC):%Y-%m-%d}", "series": rows}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(saved, indent=1) + "\n")


@contextmanager
def _replaced_post(post: Any) -> Iterator[None]:
    original = bls_client.post_json
    cache.clear()
    bls_client.post_json = post
    try:
        yield
    finally:
        bls_client.post_json = original
        cache.clear()


def compare(check: Check, values: dict[Any, Any], today: date | None) -> tuple:
    """Status and detail of one check. `today` is None when replies are saved ones."""
    assert check.compute is not None
    try:
        got = check.compute(values)
    except (KeyError, AssertionError) as exc:
        return "FAIL", f"the server did not return it: {exc}"
    if isinstance(got, float) and isinstance(check.expected, int | float):
        same = math.isclose(got, check.expected, abs_tol=1e-6)
    else:
        same = got == check.expected
    shown = "not published" if got is None else got
    if same:
        return "PASS", f"{shown}"
    wanted = "not published" if check.expected is None else check.expected
    detail = f"got {shown}, expected {wanted}"
    if today and check.revised_on and today >= check.revised_on:
        return "REVISED", f"{detail}; the agency revised it on {check.revised_on}"
    return "FAIL", detail


async def ask(question: Question, session: Client, today: date | None) -> list[Outcome]:
    def outcome(label: str, status: Status, detail: str) -> Outcome:
        return Outcome(question, label, status, detail)

    plan = (
        await session.call_tool("plan_query", {"question": question.text})
    ).structured_content
    pending = [
        outcome(c.label, "PENDING", f"needs {c.waiting_for}")
        for c in question.checks
        if c.compute is None
    ]
    if len(pending) == len(question.checks):
        # Until the source arrives, the right answer is to say the server lacks it.
        if any(gap["agency"] == question.agency for gap in plan["not_covered"]):
            return pending
        if plan["topics"]:
            note = "plan_query now covers this question: write its checks"
            return [outcome(o.label, "PENDING", note) for o in pending]
        return [
            *pending,
            outcome("Says it has no data", "FAIL", f"{question.agency} is not named"),
        ]

    outcomes = []
    if question.warning:
        caveats = " ".join(c for topic in plan["topics"] for c in topic["caveats"])
        found = question.warning in caveats
        outcomes.append(
            outcome(
                "Warns about the usual mistake",
                "PASS" if found else "FAIL",
                f"{'' if found else 'missing: '}{question.warning}",
            )
        )
    results = []
    for step in [step for topic in plan["topics"] for step in topic["steps"]]:
        reply = await session.call_tool(
            "call_tool",
            {
                "name": step["tool"],
                "arguments": {**step["arguments"], **question.arguments},
            },
            raise_on_error=False,
        )
        if reply.is_error:
            outcomes.append(outcome(step["tool"], "FAIL", reply.content[0].text))
        else:
            results.append(reply.structured_content)
    values = question.read(results)
    if question.follow_up is not None:
        tool, arguments = question.follow_up
        try:
            reply = await session.call_tool(
                "call_tool", {"name": tool, "arguments": arguments(values)}
            )
        except (KeyError, ToolError) as exc:
            outcomes.append(outcome(tool, "FAIL", f"could not run: {exc}"))
        else:
            values |= {(tool, k): v for k, v in reply.structured_content.items()}
    for check in question.checks:
        if check.compute is not None:
            outcomes.append(outcome(check.label, *compare(check, values, today)))
    return outcomes + pending


async def run(
    questions: tuple[Question, ...], today: date | None = None
) -> list[Outcome]:
    async with Client(mcp) as session:
        return [o for q in questions for o in await ask(q, session, today)]


def question_status(outcomes: list[Outcome]) -> Status:
    found = {o.status for o in outcomes}
    order: tuple[Status, ...] = ("FAIL", "REVISED", "PENDING", "PASS")
    return next(status for status in order if status in found)


def report(outcomes: list[Outcome]) -> str:
    """A Markdown table, readable in a terminal and on a GitHub run page."""
    lines = ["| # | Check | Result | Detail |", "|---|---|---|---|"]
    lines += [
        f"| {o.question.number} | {o.label} | {o.status} | {o.detail} |"
        for o in outcomes
    ]
    numbers = list(dict.fromkeys(o.question.number for o in outcomes))
    totals: dict[Status, list[int]] = {}
    for n in numbers:
        status = question_status([o for o in outcomes if o.question.number == n])
        totals.setdefault(status, []).append(n)
    summary = [
        f"{status}: {len(found)} of {len(numbers)} questions "
        f"({', '.join(map(str, found))})"
        for status, found in totals.items()
    ]
    return "\n".join([*lines, "", *(f"- {line}" for line in summary)])
