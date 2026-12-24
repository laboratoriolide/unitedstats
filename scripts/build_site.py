"""Build the website into build/site: English at the root, Spanish under es/.

    uv run python -m scripts.build_site

site/index.html holds the text, with each phrase as {en}English{es}Spanish{/}. The
tools, the counts, the examples and the benchmark results come from the server itself,
run on the benchmark's saved replies, so the build needs no network.
"""

import asyncio
import importlib
import re
import shutil
import tomllib
from html import escape
from pathlib import Path
from typing import Any

from benchmark.questions import QUESTIONS, percent_change
from benchmark.run import question_status, run, saved_replies
from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import READERS, check_answer
from unitedstats.bls import client as bls
from unitedstats.calc.tools import calc_difference_test
from unitedstats.census.tools import census_get_acs
from unitedstats.reproduce.tools import BUILDERS
from unitedstats.server import mcp

ROOT = Path(__file__).parent.parent
SITE = ROOT / "site"
OUT = ROOT / "build" / "site"
REPO = "https://github.com/laboratoriolide/unitedstats-mcp"
LANGUAGES = ("en", "es")
AXIS = (1_000_000, 1_120_000)  # The hero chart, in people.
TICKS = (1_000_000, 1_100_000)


def notices(content: Any) -> list[str]:
    """The statement each publisher requires, where it has one."""
    found = []
    for source in content["sources"]:
        name = source["prefix"].rstrip("_")
        constants = importlib.import_module(f"unitedstats.{name}.constants")
        if notice := getattr(constants, "NOTICE", None):
            # Only the New York Fed's has a blank, for the rates in the result.
            found.append(notice.replace("{names}", "reference rate"))
    return found


async def facts() -> dict[str, Any]:
    """Everything the page takes from the server."""
    with saved_replies():
        acs = await census_get_acs(["B03001_021"], years=[2024, 2025])
        check = await check_answer(
            "How did consumer prices change in November 2026?",
            [
                CitedFigure(
                    value="-0.4",
                    period="2026-11",
                    series_id="CUUR0000SA0",
                    unit="percent",
                    measure="percent_change",
                    seasonally_adjusted=True,
                )
            ],
        )
        cpi = await bls.get_series(["CUSR0000SA0"], 2025, 2026)
    outcomes = await run_benchmark()
    before, after = sorted(acs.observations, key=lambda row: row.period)
    test = calc_difference_test(
        first_estimate=before.estimate,
        first_margin_of_error=before.margin_of_error,
        second_estimate=after.estimate,
        second_margin_of_error=after.margin_of_error,
    )
    # The page says in words that prices fell and that the survey shows no growth.
    change = percent_change("CUSR0000SA0", "2026-11", "2026-10")(
        QUESTIONS[2].read([cpi.model_dump()])
    )
    if test.significant or change is None or change >= 0 or not check.problems:
        raise SystemExit("An example no longer says what site/index.html says.")
    return {
        "acs": (before, after),
        "cpi_change": -change,
        "problems": check.problems,
        "benchmark": outcomes,
        "tools": {
            tool.name: (tool.description or "").split("\n")[0]
            for tool in await mcp._list_tools()
        },
    }


async def run_benchmark() -> list[tuple[Any, str]]:
    with saved_replies():
        outcomes = await run(QUESTIONS)
    return [
        (q, question_status([o for o in outcomes if o.question is q]))
        for q in QUESTIONS
    ]


def number(value: float, lang: str) -> str:
    text = f"{value:,}" if isinstance(value, int) else f"{value:,.1f}"
    return text.translate(str.maketrans(",.", ".,")) if lang == "es" else text


def position(value: float) -> str:
    return f"{(value - AXIS[0]) / (AXIS[-1] - AXIS[0]) * 100:.2f}%"


def range_row(row: Any, lang: str) -> str:
    low, high = row.estimate - row.margin_of_error, row.estimate + row.margin_of_error
    if low < AXIS[0] or high > AXIS[-1]:
        raise SystemExit("The hero chart's range no longer fits its axis.")
    width = (high - low) / (AXIS[-1] - AXIS[0]) * 100
    return (
        f'<div class="range"><span class="year">{row.period}</span>'
        f"<b>{number(int(row.estimate), lang)}</b> "
        f'<span class="moe">± {number(int(row.margin_of_error), lang)}</span>'
        f'<div class="track"><i style="left:{position(low)};width:{width:.2f}%"></i>'
        f'<em style="left:{position(row.estimate)}"></em></div></div>'
    )


def tool_list(tools: dict[str, str], label: str) -> str:
    rows = "".join(
        f"<dt><code>{name}</code></dt><dd>{escape(text)}</dd>"
        for name, text in tools.items()
    )
    return (
        f'<details><summary>{label} ({len(tools)})</summary><dl lang="en">{rows}</dl>'
        "</details>"
    )


def source_rows(content: Any, tools: dict[str, str], lang: str) -> str:
    label = {"en": "Tools", "es": "Herramientas"}[lang]
    rest = dict(tools)
    rows = []
    for source in content["sources"]:
        own = {n: rest.pop(n) for n in tools if n.startswith(source["prefix"])}
        rows.append((source["name"], source[lang], own))
    shared = {
        "en": ("For every source", "Planning, checks, past versions and scripts."),
        "es": (
            "Para todas las fuentes",
            "Planificación, verificación, versiones pasadas y código.",
        ),
    }[lang]
    rows.append((*shared, rest))
    return "\n".join(
        f'<div class="source"><h3>{escape(name)}</h3><div><p>{escape(text)}</p>'
        f"{tool_list(own, label)}</div></div>"
        for name, text, own in rows
    )


def benchmark_rows(content: Any, benchmark: list[tuple[Any, str]], lang: str) -> str:
    mistake, result = {
        "en": ("Usual mistake", "Result"),
        "es": ("Error común", "Resultado"),
    }[lang]
    words = {
        "en": {"PASS": "Pass", "FAIL": "Fail", "PENDING": "Data pending"},
        "es": {"PASS": "Aprobada", "FAIL": "Fallida", "PENDING": "Faltan datos"},
    }[lang]
    rows = []
    for question, status in benchmark:
        text, trap = question.text, question.trap
        if lang == "es":
            spanish = content["questions"][str(question.number)]
            text, trap = spanish["text"], spanish["trap"]
        rows.append(
            f'<tr><td>{escape(text)}</td><td data-label="{mistake}">{escape(trap)}</td>'
            f'<td data-label="{result}" class="{status.lower()}">{words[status]}</td>'
            "</tr>"
        )
    return "\n".join(rows)


def render(template: str, lang: str, values: dict[str, str]) -> str:
    keep = LANGUAGES.index(lang) + 1
    page = re.sub(
        r"\{en\}(.*?)\{es\}(.*?)\{/\}", lambda m: m[keep], template, flags=re.DOTALL
    )
    page = re.sub(r"\{\{(\w+)\}\}", lambda m: values[m[1]], page)
    return page.replace("EE. UU.", "EE.\N{NO-BREAK SPACE}UU.")


def page_values(found: dict[str, Any], content: Any, lang: str) -> dict[str, str]:
    before, after = found["acs"]
    names = {s["prefix"].rstrip("_"): s["name"] for s in content["sources"]}
    checked = [names[reader] for reader in READERS]
    millions = {"en": "million", "es": "millones"}[lang]
    licence = {"en": "MIT licence", "es": "Licencia MIT"}[lang]
    return {
        "lang": lang,
        "alt_lang": "es" if lang == "en" else "en",
        "root": "" if lang == "en" else "../",
        "alt_href": "es/index.html" if lang == "en" else "../index.html",
        "repo": REPO,
        "source_count": str(len(content["sources"])),
        "tool_count": str(len(found["tools"])),
        "script_count": str(len(BUILDERS)),
        "range_rows": range_row(before, lang) + range_row(after, lang),
        "range_axis": "".join(
            f'<span style="left:{position(tick)}">{number(tick / 1e6, lang)} {millions}'
            "</span>"
            for tick in TICKS
        ),
        "diff": number(int(after.estimate - before.estimate), lang),
        "checked_sources": ", ".join(checked),
        "cpi_change": number(found["cpi_change"], lang),
        "problems": "".join(
            f"<dt>{escape(p.problem)}</dt><dd>{escape(p.fix)}</dd>"
            for p in found["problems"]
        ),
        "source_rows": source_rows(content, found["tools"], lang),
        "benchmark_rows": benchmark_rows(content, found["benchmark"], lang),
        "passed": str(sum(s == "PASS" for _, s in found["benchmark"])),
        "asked": str(len(found["benchmark"])),
        "notices": "\n".join(
            f"<li>{escape(notice)}</li>" for notice in notices(content)
        ),
        "licence": f'<a href="{REPO}/blob/main/LICENSE">{licence}</a> · '
        if (ROOT / "LICENSE").exists()
        else "",
    }


def build(out: Path = OUT) -> None:
    content = tomllib.loads((SITE / "content.toml").read_text())
    template = (SITE / "index.html").read_text()
    found = asyncio.run(facts())
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(SITE / "assets", out / "assets")
    for lang in LANGUAGES:
        page = out / ("index.html" if lang == "en" else "es/index.html")
        page.parent.mkdir(exist_ok=True)
        page.write_text(render(template, lang, page_values(found, content, lang)))


if __name__ == "__main__":
    build()
    print(f"Built {OUT}")
