"""The dates a question asks about, as arguments that a source can answer."""

import re
from datetime import UTC, date, datetime
from typing import Any, NamedTuple

from unitedstats.census import questions
from unitedstats.census.questions import Unit

# To say how much something changed, the two ends are enough.
CHANGE = re.compile(r"\b(?:chang\w*|gr[eo]w\w*|growth)\b")


def _write(years: list[int]) -> str:
    if len(years) > 2 and years[-1] - years[0] == len(years) - 1:
        return f"{years[0]} to {years[-1]}"
    return ", ".join(map(str, years))


def write(day: date | None, unit: Unit) -> str:
    """The month, quarter or year that a day is in: '2026-06', '2026-Q2', '2026'."""
    assert day is not None
    return {
        "day": f"{day}",
        "month": f"{day:%Y-%m}",
        "quarter": f"{day.year}-Q{(day.month + 2) // 3}",
        "year": f"{day.year}",
    }[unit]


class Source(NamedTuple):
    # How a note names it: one tool, or "The FEMA tools".
    name: str
    first: int
    # The newest year when this was written. Only for tools that need every year named.
    known: int | None = None

    def _asked(self, question: str, newest: int | None) -> tuple[list[int], str]:
        """Each year asked for that the source has, and a note about the others."""
        asked = questions.period(question)
        if asked is None:
            return [], ""
        newest = self.known or newest or datetime.now(UTC).year
        if asked.listed:
            years = list(asked.listed)
        else:
            # With no start, everything the source has. With no end, up to now.
            first = self.first if asked.first is None else asked.first
            last = max(newest, first) if asked.last is None else asked.last
            years = list(range(min(first, last), last + 1))
        inside = [year for year in years if self.first <= year <= newest]
        early = [year for year in years if year < self.first]
        late = [year for year in years if year > newest]
        notes = []
        if early:
            notes.append(
                f"{self.name} starts in {self.first}, so it has nothing for "
                f"{_write(early)}: say so."
            )
        if late:
            notes.append(
                f"{self.name} may have nothing yet for {_write(late)}: the newest year "
                f"known to this plan is {newest}."
            )
        if notes and not inside:
            notes.append(
                "Without a year the call gives the newest figures. Do not give them as "
                "those of the year in the question."
            )
        return inside, " ".join(notes)

    def years(self, question: str) -> tuple[dict[str, Any], str]:
        """For a tool that takes a list of years."""
        years, note = self._asked(question, None)
        asked = questions.period(question)
        if asked and not asked.listed and CHANGE.search(question.lower()):
            years = sorted({*years[:1], *years[-1:]})
        return ({"years": years} if years else {}), note

    def span(
        self, question: str, newest: int | None = None
    ) -> tuple[dict[str, Any], str]:
        """For a tool that takes a first and a last year."""
        years, note = self._asked(question, newest)
        if not years:
            return {}, note
        when = {"start_year": years[0], "end_year": years[-1]}
        asked = questions.period(question)
        if asked and asked.last is None:
            del when["end_year"]
        return when, note

    def dates(self, question: str, unit: Unit) -> tuple[dict[str, Any], str]:
        """For a tool that takes `start` and `end` as text, such as '2025-01'.

        A question about a year gives its first and last month or quarter.
        """
        when, note = self.span(question)
        asked = questions.dates(question)
        ends: dict[str, Any] = {}
        if asked and "start_year" in when:
            year = when["start_year"]
            same = asked.first and asked.first.year == year
            ends["start"] = write(asked.first if same else date(year, 1, 1), unit)
        if asked and "end_year" in when:
            year = when["end_year"]
            same = asked.last and asked.last.year == year
            ends["end"] = write(asked.last if same else date(year, 12, 31), unit)
        return ends, note

    def one_year(
        self, question: str, newest: int | None = None
    ) -> tuple[dict[str, Any], str]:
        """For a ranking, which covers one year."""
        years, note = self._asked(question, newest)
        asked = questions.period(question)
        if len(years) > 1:
            note += (
                f" {self.name} ranks one year at a time, and the question asks about "
                f"{_write(years)}. Repeat the call for each year you need, and do not "
                "give one year as the whole period."
            )
        if not years or (asked and asked.last is None):
            return {}, note.strip()
        return {"years": years[-1:]}, note.strip()
