from fastmcp.tools import tool

from unitedstats.nces import scores
from unitedstats.nces.constants import Grade, Measure, Subject
from unitedstats.nces.schemas import ScoresResult, StatesResult

READ_ONLY = {"readOnlyHint": True}


@tool(annotations=READ_ONLY)
async def nces_get_test_scores(
    subject: Subject,
    grade: Grade,
    places: list[str] | None = None,
    measure: Measure = "average_score",
    start_year: int | None = None,
    end_year: int | None = None,
    compare_year: int | None = None,
) -> ScoresResult:
    """Get school test scores in reading or mathematics over the years, from NAEP.

    NAEP, "the Nation's Report Card", tests samples of students in grades 4, 8 and 12
    since the 1990s. `places` takes up to 5 states, "United States" (the default) or
    "National public"; grade 12 has the nation only. `measure` is the average score or
    the percent of students below Basic, at or above Basic, at or above Proficient, or
    at Advanced. `changes` says if the last year differs significantly from
    `compare_year`, by default the test before it.
    Keywords: test scores, student achievement, math scores, reading scores, learning
    loss, how well students read, schools, education, NCES, proficiency.
    """
    return await scores.get_scores(
        subject, grade, places, measure, start_year, end_year, compare_year
    )


@tool(annotations=READ_ONLY)
async def nces_compare_states(
    subject: Subject,
    grade: Grade,
    measure: Measure = "average_score",
    year: int | None = None,
    compare_with: str | None = None,
    change_since: int | None = None,
) -> StatesResult:
    """Compare the school test scores of all states in one year, from NAEP.

    Reading or mathematics in grade 4 or 8, by average score or percent of students at
    an achievement level; the newest test by default. Each state is tested against the
    nation's public schools, or against the state in `compare_with`: higher, lower or
    not significantly different. `change_since`, such as 2019, adds which states rose or
    fell since then.
    Keywords: best schools by state, states with the highest test scores, state ranking,
    Nation's Report Card, student achievement by state, math, reading.
    """
    return await scores.compare_states(
        subject, grade, measure, year, compare_with, change_since
    )
