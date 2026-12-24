"""Run the ten benchmark questions."""

import argparse
import asyncio
import sys
from datetime import UTC, datetime
from pathlib import Path

from benchmark.questions import QUESTIONS
from benchmark.run import recording, report, run, saved_replies

parser = argparse.ArgumentParser(prog="python -m benchmark", description=__doc__)
parser.add_argument(
    "--live",
    type=Path,
    metavar="FILE",
    help="call the agencies now, and save their replies in FILE",
)
live = parser.parse_args().live

if live:
    with recording(live):
        outcomes = asyncio.run(run(QUESTIONS, datetime.now(UTC).date()))
else:
    with saved_replies():
        outcomes = asyncio.run(run(QUESTIONS))
print(report(outcomes))
sys.exit(any(o.status == "FAIL" for o in outcomes))
