"""Run the benchmark questions: the first ten, or the fifty-three that came later."""

import argparse
import asyncio
import sys
from datetime import UTC, datetime
from pathlib import Path

from benchmark.questions import BLS, QUESTIONS
from benchmark.run import (
    is_plan_check,
    recording,
    report,
    run,
    run_wide,
    saved_replies,
)
from benchmark.wide import QUESTIONS as WIDE

parser = argparse.ArgumentParser(prog="python -m benchmark", description=__doc__)
parser.add_argument(
    "--live",
    type=Path,
    metavar="FILE",
    help="ask the BLS questions of BLS now, and save its replies in FILE",
)
parser.add_argument(
    "--wide",
    choices=("plan", "live"),
    help="ask the later questions: only their plan, without network, or the figures "
    "too, of every agency now",
)
options = parser.parse_args()
live = options.live

if options.wide:
    today = datetime.now(UTC).date()
    outcomes = asyncio.run(run_wide(WIDE, today, fetch=options.wide == "live"))
    print(report(outcomes))
    # tests/test_benchmark.py keeps the list of plans known to fail. A wrong figure, or
    # a tool that does not answer, is what stops this run.
    sys.exit(any(o.status == "FAIL" and not is_plan_check(o) for o in outcomes))

if live:
    # scripts/live_check_census.py checks the Census answers in the published files.
    questions = tuple(q for q in QUESTIONS if q.agency == BLS)
    with recording(live):
        outcomes = asyncio.run(run(questions, datetime.now(UTC).date()))
else:
    with saved_replies():
        outcomes = asyncio.run(run(QUESTIONS))
print(report(outcomes))
sys.exit(any(o.status == "FAIL" for o in outcomes))
