"""The charts of the website, drawn as HTML from the answers in site/examples/.

Each example returns its chart and the numbers its sentences in site/content.toml use.
A sentence that says more than the numbers, such as "every year", is checked here, so
a refreshed answer cannot leave it false.
"""

import json
from collections.abc import Callable, Sequence
from datetime import date
from html import escape
from pathlib import Path
from typing import Any, NamedTuple

ANSWERS = Path(__file__).parent.parent / "site" / "examples"


class Drawn(NamedTuple):
    chart: str
    numbers: dict[str, str]
    citations: list[str]


class Language(NamedTuple):
    code: str
    names: dict[str, str]  # Places in Spanish. Empty in English.

    def number(self, value: float, decimals: int = 0) -> str:
        text = f"{value:,.{decimals}f}".replace("-", "\N{MINUS SIGN}")
        if self.code == "es":
            text = text.translate(str.maketrans(",.", ".,"))
        return text

    def name(self, place: str) -> str:
        return self.names.get(place, place)

    def say(self, english: str, spanish: str) -> str:
        return spanish if self.code == "es" else english


def answer(name: str) -> Any:
    return json.loads((ANSWERS / f"{name}.json").read_text(encoding="utf-8"))


def hold(true: bool, claim: str) -> None:
    if not true:
        raise SystemExit(f"No longer true, so change site/content.toml: {claim}")


def _ticks(ticks: Sequence[tuple[float, str]]) -> str:
    return "".join(
        f'<span style="left:{at * 100:.2f}%">{escape(text)}</span>'
        for at, text in ticks
    )


def _grid(top: float, step: float, lang: Language, decimals: int, unit: str) -> str:
    lines = []
    level = step
    while level <= top * 1.0001:
        text = lang.number(level, decimals) + unit
        lines.append(f'<p style="bottom:{level / top * 100:.2f}%">{text}</p>')
        level += step
    return "".join(lines)


def _hover(notes: Sequence[str]) -> str:
    """One strip per point: pointing at it shows its note above the chart."""
    return "".join(f'<i data-note="{escape(note)}"></i>' for note in notes)


def bars(rows: Sequence[tuple[str, float, str]], strong: Sequence[str] = ()) -> str:
    """Horizontal bars, with the losses to the left of zero."""
    low = min(0.0, *(value for _, value, _ in rows))
    span = max(value for _, value, _ in rows) - low
    zero = -low / span * 100
    lines = []
    for name, value, text in rows:
        width = abs(value) / span * 100
        left = zero if value >= 0 else zero - width
        kind = " class=down" if value < 0 else ""
        mark = " class=mark" if name in strong else ""
        lines.append(
            f"<li{mark}><span>{escape(name)}</span><div><b{kind} "
            f'style="left:{left:.2f}%;width:{width:.2f}%"></b></div><em>{text}</em></li>'
        )
    return f'<ul class="bars">{"".join(lines)}</ul>'


def columns(
    points: Sequence[tuple[int, float]],
    top: float,
    step: float,
    every: int,
    note: Callable[[int, float], str],
    lang: Language,
) -> str:
    share = 1 / len(points)
    ticks = [
        ((i + 0.5) * share, str(year))
        for i, (year, _) in enumerate(points)
        if year % every == 0
    ]
    drawn = "".join(
        f'<i data-note="{escape(note(year, value))}">'
        f'<b style="height:{value / top * 100:.2f}%"></b></i>'
        for year, value in points
    )
    return (
        f'<div class="plot">{_grid(top, step, lang, 0, "")}'
        f'<div class="columns">{drawn}</div></div><div class="x">{_ticks(ticks)}</div>'
    )


def lines(
    series: Sequence[tuple[str, Sequence[tuple[float, float]]]],
    top: float,
    grid: str,
    ticks: Sequence[tuple[float, str]],
    notes: Sequence[str],
) -> str:
    """Lines over time. Each point is (share of the width, value)."""
    paths, labels = "", ""
    for i, (name, points) in enumerate(series):
        path = " ".join(f"{x * 1000:.1f},{(1 - y / top) * 1000:.1f}" for x, y in points)
        paths += f'<polyline class="line{i}" points="{path}"/>'
        labels += f'<span class="line{i}">{escape(name)}</span>'
    return (
        f'<div class="plot">{grid}<svg viewBox="0 0 1000 1000" '
        f'preserveAspectRatio="none" aria-hidden="true">{paths}</svg>'
        f'<div class="columns hover">{_hover(notes)}</div>'
        f'<div class="ends">{labels}</div></div><div class="x">{_ticks(ticks)}</div>'
    )


def partners(lang: Language) -> Drawn:
    """The 13 stripes of the hero."""
    found = answer("partners")["partners"]
    hold(all(p["observations"][0]["months"] is None for p in found), "2025 is complete")
    top = sorted(
        ((p["name"], p["observations"][0]["imports"] / 1000) for p in found),
        key=lambda row: -row[1],
    )[:13]
    names = {"Korea, South": "South Korea"}
    rows = [
        (lang.name(names.get(name, name)), value, lang.number(value))
        for name, value in top
    ]
    return Drawn(bars(rows), {}, [])


def trade(lang: Language) -> Drawn:
    found = answer("trade")["partners"][0]
    rows = sorted(found["observations"], key=lambda row: row["period"])
    hold(all(row["balance"] < 0 for row in rows), "a US deficit every year since 1985")
    first, last = int(rows[0]["period"]), int(rows[-1]["period"])
    width = last - first

    def line(flow: str) -> list[tuple[float, float]]:
        return [((int(r["period"]) - first) / width, r[flow] / 1000) for r in rows]

    billions = lang.say("billion", "mil millones")
    notes = [
        lang.say(
            f"{r['period']}: imports ${r['imports'] / 1000:.1f} billion, "
            f"exports ${r['exports'] / 1000:.1f} billion",
            f"{r['period']}: importaciones ${lang.number(r['imports'] / 1000, 1)} y "
            f"exportaciones ${lang.number(r['exports'] / 1000, 1)} mil millones",
        )
        for r in rows
    ]
    top = 12
    grid = _grid(top, 3, lang, 0, "").replace(
        f">{lang.number(top)}<", f">${lang.number(top)} {billions}<"
    )
    chart = lines(
        [
            (lang.say("US imports", "Importaciones"), line("imports")),
            (lang.say("US exports", "Exportaciones"), line("exports")),
        ],
        top,
        grid,
        [((y - first) / width, str(y)) for y in range(1985, last + 1, 10)],
        notes,
    )
    newest = rows[-1]
    return Drawn(
        chart,
        {
            "imports": lang.number(newest["imports"] / 1000, 1),
            "exports": lang.number(newest["exports"] / 1000, 1),
            "year": newest["period"],
            "first": rows[0]["period"],
        },
        [found["citation"]],
    )


def greencards(lang: Language) -> Drawn:
    found = answer("greencards")
    points = sorted(
        (v["fiscal_year"], v["persons"]) for v in found["countries"][0]["values"]
    )
    year, newest = points[-1]
    hold(newest == max(v for _, v in points), "the last year has the most green cards")
    people = lang.say("people", "personas")
    chart = columns(
        points, 15000, 5000, 1, lambda y, v: f"{y}: {lang.number(v)} {people}", lang
    )
    numbers = {"persons": lang.number(newest), "year": str(year)}
    return Drawn(chart, numbers | {"first": str(points[0][0])}, [found["citation"]])


def moves(lang: Language) -> Drawn:
    found = answer("moves")
    ranked = sorted(found["rows"], key=lambda row: -row["net"]["people"])
    rows = []
    for row in [*ranked[:5], *ranked[-5:]]:
        net = row["net"]["people"]
        sign = "+" if net > 0 else ""
        rows.append((lang.name(row["name"]), net, sign + lang.number(net)))
    best, worst = ranked[0], ranked[-1]
    return Drawn(
        bars(rows),
        {
            "best": lang.name(best["name"]),
            "gain": lang.number(best["net"]["people"]),
            "worst": lang.name(worst["name"]),
            "loss": lang.number(-worst["net"]["people"]),
        },
        found["citations"],
    )


def failures(lang: Language) -> Drawn:
    found = answer("failures")
    points = sorted((row["year"], row["count"]) for row in found["years"])
    counts = dict(points)
    peak = max(counts, key=lambda year: counts[year])
    hold(
        counts[2010] == max(v for y, v in points if y > 1993), "2010 is the later peak"
    )
    hold(counts[peak] > 3 * counts[2010], "more than three times as many as in 2010")
    assets = {row["year"]: row["assets"] / 1e6 for row in found["years"]}
    hold(counts[2023] == 5 and assets[2023] > assets[2010], "2023 against 2010")
    banks = lang.say("failures", "quiebras")
    chart = columns(
        points, 600, 200, 10, lambda y, v: f"{y}: {lang.number(v)} {banks}", lang
    )
    return Drawn(
        chart,
        {
            "peak": str(peak),
            "most": lang.number(counts[peak]),
            "later": lang.number(counts[2010]),
            "first": str(points[0][0]),
            "last": str(points[-1][0]),
            "newest": lang.number(points[-1][1]),
            "five": lang.number(assets[2023]),
        },
        [found["citation"]],
    )


def rates(lang: Language) -> Drawn:
    found = answer("rates")
    changes = sorted(found["changes"], key=lambda change: change["date"])
    start = date.fromisoformat(found["covers_from"])
    end = date.fromisoformat(found["covers_to"])

    def at(day: date) -> float:
        return (day - start).days / (end - start).days

    level = changes[0]["previous_high"] or changes[0]["previous_low"]
    points = [(0.0, level)]
    for change in changes:
        x = at(date.fromisoformat(change["date"]))
        points.append((x, level))
        level = change["high"] or change["low"]
        points.append((x, level))
    points.append((1.0, level))

    notes = []
    for year in range(start.year, end.year + 1):
        before = [c for c in changes if c["date"] <= f"{year}-12-31"]
        rate = (before[-1]["high"] or before[-1]["low"]) if before else points[0][1]
        when = lang.say(f"End of {year}", f"Fin de {year}")
        if year == end.year:
            when = lang.say("Now", "Ahora")
        notes.append(f"{when}: {lang.number(rate, 2)}%")
    last = changes[-1]
    raised = [c for c in changes if c["date"][:4] == last["date"][:4]]
    hold(
        len(raised) == 2 and all(c["direction"] == "raised" for c in raised),
        "the Fed raised its target twice in the last year with changes",
    )
    chart = lines(
        [("", points)],
        8,
        _grid(8, 2, lang, 0, "%"),
        [(at(date(y, 1, 1)), str(y)) for y in range(2005, end.year + 1, 5)],
        notes,
    )
    return Drawn(
        chart,
        {
            "low": lang.number(found["current_low"], 2),
            "high": lang.number(found["current_high"], 2),
            "year": last["date"][:4],
        },
        [found["citation"]],
    )


def houses(lang: Language) -> Drawn:
    found = answer("houses")
    ranked = found["rows"]
    country = found["united_states"]
    hold(
        ranked[-1]["change_five_years"] < 0 < ranked[-2]["change_five_years"],
        "prices fell only in the last place",
    )
    us = lang.say("United States", "Estados Unidos")
    rows = [
        (
            us if row is country else lang.name(row["name"]),
            row["change_five_years"],
            lang.number(row["change_five_years"], 1) + "%",
        )
        for row in [*ranked[:4], country, *ranked[-4:]]
    ]
    return Drawn(
        bars(rows, strong=[us]),
        {
            "best": lang.name(ranked[0]["name"]),
            "rise": lang.number(ranked[0]["change_five_years"], 1),
            "worst": lang.name(ranked[-1]["name"]),
            "fall": lang.number(-ranked[-1]["change_five_years"], 1),
            "country": lang.number(country["change_five_years"], 1),
        },
        [found["citation"]],
    )


# In the order shown. Each has its sentences under the same name in site/content.toml.
EXAMPLES: dict[str, Callable[[Language], Drawn]] = {
    "trade": trade,
    "moves": moves,
    "failures": failures,
    "greencards": greencards,
    "rates": rates,
    "houses": houses,
}
