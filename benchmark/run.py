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
from benchmark.wide import Figure, Row, WideQuestion, rows
from unitedstats.bls import client as bls_client
from unitedstats.census import files as census_files
from unitedstats.core import cache
from unitedstats.core.errors import NotFound
from unitedstats.core.http import Download
from unitedstats.phillyfed import client as phillyfed_client
from unitedstats.phillyfed import gdp as phillyfed_gdp
from unitedstats.server import mcp

REPLIES = Path(__file__).parent / "replies"
BLS_REPLIES = REPLIES / "bls.json"
CENSUS_REPLIES = REPLIES / "census"
PHILLYFED_REPLIES = REPLIES / "phillyfed"
PAYROLL_REPLY = PHILLYFED_REPLIES / "employMvMd.xlsx"

PLAN_LABEL = "Names the right tool"
PLAN_CHECKS = (PLAN_LABEL, "Warns about the usual mistake", "Says it has no data")
FROM_PLAN = ", from the plan"
DIRECT = ", calling the tool directly"

Status = Literal["PASS", "FAIL", "REVISED", "PENDING"]


@dataclass(frozen=True)
class Outcome:
    question: Question | WideQuestion
    label: str
    status: Status
    detail: str


@contextmanager
def saved_replies() -> Iterator[None]:
    """Answer from the saved replies, as the agencies did on the day of saving."""
    rows = json.loads(BLS_REPLIES.read_text(encoding="utf-8"))["series"]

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

    with _replaced_post(post), _saved_census_files(), _saved_phillyfed():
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

    async def get_lines(url: str, past_end: Any) -> Download:
        return await get_file(url)

    original = census_files.get_file, census_files.get_lines
    cache.clear()
    census_files.get_file, census_files.get_lines = get_file, get_lines
    try:
        yield
    finally:
        census_files.get_file, census_files.get_lines = original
        cache.clear()


@contextmanager
def _saved_phillyfed() -> Iterator[None]:
    """The figures and vintages since 2024, cut from the files of 2026-12-25."""

    async def get_file(url: str) -> Download:
        return Download(
            (PHILLYFED_REPLIES / url.split("/")[-1]).read_bytes(),
            datetime(2026, 12, 25, tzinfo=UTC),
            None,
        )

    original = phillyfed_client.get_file
    phillyfed_client.get_file = phillyfed_gdp.get_file = get_file
    try:
        yield
    finally:
        phillyfed_client.get_file = phillyfed_gdp.get_file = original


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
    path.write_text(json.dumps(saved, indent=1) + "\n", encoding="utf-8")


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


def _may_be_revised(
    check: Check | Figure, got: Any, today: date | None, wrong: float | None = None
) -> bool:
    """Whether a revision by the agency can explain a figure that differs."""
    if not today or not check.revised_on or today < check.revised_on:
        return False
    if not isinstance(got, int | float) or not isinstance(check.expected, int | float):
        return False
    known_wrong = wrong is not None and math.isclose(got, wrong, abs_tol=1e-6)
    size = abs(got - check.expected)
    return size <= check.largest_revision + 1e-6 and not known_wrong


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
    if _may_be_revised(check, got, today, check.wrong):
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
                "arguments": {
                    **step["arguments"],
                    # They are years for BLS, which other tools do not take.
                    **(question.arguments if step["tool"].startswith("bls_") else {}),
                },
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


def judge(
    figure: Figure, found: list[Row], today: date | None
) -> tuple[Status, str] | None:
    """Status and detail of one figure, or None if the replies do not have it."""
    try:
        got = figure.find(found)
    except LookupError:
        return None
    if isinstance(got, str) or isinstance(figure.expected, str):
        same = got == figure.expected
    else:
        same = math.isclose(
            got, figure.expected, rel_tol=0, abs_tol=figure.tolerance + 1e-6
        )
    allowed = (
        f" (within {figure.tolerance:g}: {figure.why})" if figure.tolerance else ""
    )
    if same:
        return "PASS", f"{got}{allowed}"
    detail = f"got {got}, expected {figure.expected}{allowed}"
    if _may_be_revised(figure, got, today):
        return "REVISED", f"{detail}; the agency revised it on {figure.revised_on}"
    return "FAIL", detail


async def ask_wide(
    question: WideQuestion, session: Client, today: date | None, fetch: bool
) -> list[Outcome]:
    """Judge the plan, then each figure from the plan's own calls.

    A figure those calls do not return fails, and is asked for again with the call that
    does. That tells a plan that points the wrong way from a figure that is wrong.
    With `fetch` false only the plan is judged, which needs no network.
    """
    outcomes: list[Outcome] = []

    def add(label: str, status: Status, detail: str) -> None:
        outcomes.append(Outcome(question, label, status, detail))

    async def call(tool: str, arguments: dict[str, Any], origin: str) -> list[Row]:
        reply = await session.call_tool(
            "call_tool", {"name": tool, "arguments": arguments}, raise_on_error=False
        )
        if reply.is_error:
            add(f"Runs {tool}{origin}", "FAIL", reply.content[0].text)
            return []
        return rows(reply.structured_content)

    plan = (
        await session.call_tool("plan_query", {"question": question.text})
    ).structured_content
    gaps = [gap["agency"] for gap in plan["not_covered"]]
    steps = [step for topic in plan["topics"] for step in topic["steps"]]
    if not question.tool:
        add(
            "Says it has no data",
            "PASS" if question.agency in gaps else "FAIL",
            f"names {', '.join(gaps) or 'no agency'}",
        )
        return outcomes

    tools = list(dict.fromkeys(step["tool"] for step in steps))
    add(
        PLAN_LABEL,
        "PASS" if question.tool in tools else "FAIL",
        f"{question.tool}"
        if question.tool in tools
        else f"wants {question.tool}, names {', '.join(tools) or 'no tool'}",
    )
    if question.warning:
        caveats = " ".join(c for topic in plan["topics"] for c in topic["caveats"])
        given = question.warning in caveats
        add(
            "Warns about the usual mistake",
            "PASS" if given else "FAIL",
            f"{'' if given else 'missing: '}{question.warning}",
        )
    if not fetch:
        return outcomes

    found: list[Row] = []
    for step in steps:
        # BLS allows 25 calls a day, and the plan itself says to skip what is not needed.
        done = all(judge(figure, found, today) for figure in question.figures)
        if step["tool"].startswith("bls_") and done:
            continue
        found += await call(step["tool"], step["arguments"], FROM_PLAN)
    direct: list[Row] | None = None
    for figure in question.figures:
        result = judge(figure, found, today)
        if result is not None:
            add(figure.label, *result)
            continue
        add(f"{figure.label}{FROM_PLAN}", "FAIL", "the plan's calls do not return it")
        if direct is None:
            direct = await call(question.tool, question.arguments, DIRECT)
        result = judge(figure, direct, today)
        replaced = today and figure.replaced_on and today >= figure.replaced_on
        if result is None and replaced:
            result = "REVISED", f"replaced by a newer figure on {figure.replaced_on}"
        add(
            f"{figure.label}{DIRECT}",
            *(result or ("FAIL", f"{question.tool} did not return it")),
        )
    return outcomes


async def run_wide(
    questions: tuple[WideQuestion, ...], today: date | None = None, fetch: bool = True
) -> list[Outcome]:
    async with Client(mcp) as session:
        return [o for q in questions for o in await ask_wide(q, session, today, fetch)]


def is_plan_check(outcome: Outcome) -> bool:
    """Whether it judges the plan, not the figures the tools return."""
    label = outcome.label
    return label in PLAN_CHECKS or label.endswith(FROM_PLAN)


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
