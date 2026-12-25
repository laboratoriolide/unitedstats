"""The scripts of the calculations, run for real against small copies of the sources.

Every script must give what the tool gives from the same copies.
"""

import asyncio
import csv
import json
import os
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlsplit

import census_files
import pytest
import treasury_api
from test_answer_check_sources import (
    agencies,  # noqa: F401  serves the copies to the tools
)
from test_fhfa import CONTENT
from test_population import COUNTIES_2025, STATES_2025, STATES_2026

from unitedstats.answer_check.schemas import Calculation, CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.bls import client as bls
from unitedstats.bls.constants import V1
from unitedstats.calc.adjust import calc_per_person, calc_real_values
from unitedstats.calc.scripts import windows
from unitedstats.calc.survey import calc_acs_total
from unitedstats.census import population
from unitedstats.core.errors import InvalidInput
from unitedstats.fhfa.constants import FILE
from unitedstats.reproduce.tools import reproduce_code
from unitedstats.treasury.constants import BASE

TOOLS = {
    "calc_real_values": calc_real_values,
    "calc_per_person": calc_per_person,
    "calc_acs_total": calc_acs_total,
}
SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}


def bls_reply(body):
    """Made-up months that rise by one, without October 2025, up to November 2026."""
    found = []
    for series_id in body["seriesid"]:
        rows = []
        for year in range(int(body["startyear"]), int(body["endyear"]) + 1):
            for month in range(1, 13):
                if (year, month) > (2026, 11):
                    continue
                gap = series_id.startswith("CU") and (year, month) == (2025, 10)
                value = 100 * len(series_id) + (year - 2000) * 12 + month
                rows.append(
                    {
                        "year": str(year),
                        "period": f"M{month:02d}",
                        "value": "-" if gap else str(value),
                        "footnotes": [{}],
                    }
                )
        found.append({"seriesID": series_id, "data": rows[::-1]})
    return {
        "status": "REQUEST_SUCCEEDED",
        "message": [],
        "Results": {"series": found},
    }


@pytest.fixture(autouse=True)
def bls_api(monkeypatch):
    async def post(url, body):
        return bls_reply(body)

    monkeypatch.setattr(bls, "post_json", post)


STATES = [
    "0100000US|341784859|-555555555|1068919|39874",
    "0400000US06|39000000|-555555555|0|25",
    "0400000US48|31000000|-555555555|0|19",
    "0500000US06037|9000000|-555555555|150000|9000",
    "0500000US35013|220000|-222222222|900|400",
]


@pytest.fixture(scope="module", autouse=True)
def more_places():
    with pytest.MonkeyPatch.context() as patch:
        patch.setitem(census_files.TABLES, (2025, 1, "b03001"), STATES)
        yield


@pytest.fixture(scope="module")
def server(more_places):
    files = {f"/census{path}": body for path, body in census_files.files().items()}
    files |= {
        population.url(2026, False): STATES_2026.encode(),
        population.url(2025, False): STATES_2025.encode(),
        population.url(2025, True): COUNTIES_2025.encode(),
    }
    files["/fhfa.csv"] = CONTENT

    class Handler(BaseHTTPRequestHandler):
        def reply(self, body):
            self.send_response(200 if body else 404)
            self.send_header("Content-Length", str(len(body or b"")))
            self.end_headers()
            self.wfile.write(body or b"")

        def do_GET(self):
            url = urlsplit(self.path)
            if url.path.startswith("/treasury/"):
                query = dict(parse_qsl(url.query))
                found = treasury_api.answer(url.path.removeprefix("/treasury/"), query)
                return self.reply(json.dumps(found).encode())
            for name, body in files.items():
                if url.path == urlsplit(name).path:
                    return self.reply(body)
            return self.reply(None)

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.reply(json.dumps(bls_reply(body)).encode())

        def log_message(self, *args):
            pass

    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=http.serve_forever, args=(0.01,), daemon=True).start()
    yield f"http://127.0.0.1:{http.server_port}"
    http.shutdown()


def run_script(tool, arguments, language, url, folder):
    rscript = shutil.which("Rscript")
    if language == "r" and not rscript:
        assert not os.environ.get("REQUIRE_R"), "Rscript is not installed"
        pytest.skip("Rscript is not installed")
    code = reproduce_code(tool, arguments, language).scripts[0].code
    for real, local in {
        V1.url: f"{url}/bls",
        BASE: f"{url}/treasury/",
        FILE: f"{url}/fhfa.csv",
        '"/acs': f'"{url}/census/acs',
        '"/country.xlsx': f'"{url}/census/country.xlsx',
        "https://www2.census.gov": url,
    }.items():
        code = code.replace(real, local)
    path = folder / "script"
    path.write_text(code + SAVE[language], encoding="utf-8")
    done = subprocess.run(
        [sys.executable if language == "python" else rscript, str(path)],
        check=False,
        cwd=folder,
        env={**os.environ, "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, f"{done.stderr}\n{code}"
    with open(folder / "out.csv", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def near(value):
    return None if value is None else pytest.approx(value, rel=1e-9)


def number(row, column):
    return None if row.get(column, "NA") in ("NA", "") else float(row[column])


DEBT = {"source": "treasury", "series_id": "debt/total"}
ADJUSTED = [
    (
        "calc_real_values",
        {
            "source": "bls",
            "series_id": "CES0500000003",
            "periods": ["2026-11", "2025-11", "2019", "2025"],
        },
    ),
    (
        "calc_real_values",
        {
            "source": "treasury",
            "series_id": "budget/deficit",
            "periods": ["FY2026", "2026-10"],
            "dollars_of": "2025",
        },
    ),
    ("calc_real_values", DEBT | {"periods": ["2005-03", "FY2026"]}),
    (
        "calc_real_values",
        {
            "source": "census",
            "series_id": "acs1/B19013_001/United States",
            "periods": ["2024", "2025"],
            "price_index": "C-CPI-U",
        },
    ),
    (
        "calc_real_values",
        {
            "source": "census",
            "series_id": "trade/balance/Ecuador",
            "periods": ["2025", "2026-10"],
        },
    ),
    (
        "calc_real_values",
        {
            "source": "fhfa",
            "series_id": "purchase-only/TX",
            "periods": ["2025-Q3", "2026-Q3"],
        },
    ),
    ("calc_per_person", DEBT | {"periods": ["FY2026"], "vintage": 2026}),
    (
        "calc_per_person",
        DEBT | {"periods": ["FY2026"], "dollars_of": "latest", "vintage": 2026},
    ),
    (
        "calc_per_person",
        {
            "source": "census",
            "series_id": "population/births/Texas",
            "periods": ["2026"],
            "people": 1000,
            "vintage": 2026,
        },
    ),
]


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize("tool, arguments", ADJUSTED)
def test_scripts_match_the_tools(tool, arguments, language, server, tmp_path):
    rows = run_script(tool, arguments, language, server, tmp_path)
    given = {k: v for k, v in arguments.items() if k != "vintage"}
    result = asyncio.run(TOOLS[tool](**given))
    assert [r["period"] for r in rows] == [f.period for f in result.figures]
    for row, figure in zip(rows, result.figures, strict=True):
        for name in (
            "published",
            "price_index",
            "real",
            "margin_of_error",
            "real_margin_of_error",
            "population",
            "per_person",
        ):
            assert number(row, name) == near(getattr(figure, name)), name
    if result.change:
        names = {"published": "published", "real": "real", "per_person": "per_person"}
        for column, name in names.items():
            change = getattr(result.change, f"{name}_percent")
            assert number(rows[-1], f"{column}_change") == near(change), column


COUNTIES = ["Los Angeles County, California", "Doña Ana County, New Mexico"]
ORIGIN = {"variables": ["B03001_021"], "year": 2025, "of_variables": ["B03001_001"]}
SUMS = [
    ORIGIN | {"geographies": COUNTIES[:1]},
    ORIGIN | {"geographies": ["all states"]},  # two estimates of zero
    ORIGIN | {"geographies": COUNTIES},  # one has no margin
    ORIGIN | {"geographies": COUNTIES[:1], "of_geographies": ["United States"]},
    ORIGIN | {"geographies": COUNTIES[:1], "is_share": False},
    # The root would be of a negative number.
    {
        "variables": ["B03001_021"],
        "geographies": COUNTIES[1:],
        "year": 2025,
        "of_variables": ["B03001_021"],
    },
]


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize("arguments", SUMS)
def test_sum_scripts_match_the_tool(arguments, language, server, tmp_path):
    rows = run_script("calc_acs_total", arguments, language, server, tmp_path)
    result = asyncio.run(calc_acs_total(**arguments))
    for row in rows:
        found = getattr(result, row["result"])
        assert number(row, "estimate") == near(found.estimate)
        assert number(row, "margin_of_error") == near(found.margin_of_error)
    assert len(rows) == 3


@pytest.mark.parametrize(
    "tool, arguments, words",
    [
        ("calc_real_values", DEBT | {"periods": ["latest"]}, "not 'latest'"),
        ("calc_per_person", DEBT | {"periods": ["FY2026"]}, "population_vintage"),
        (
            "calc_real_values",
            {
                "source": "irs",
                "series_id": "income/wages/amount/TX",
                "periods": ["2023"],
            },
            "no script for a calculation with 'irs'",
        ),
        (
            "calc_real_values",
            {"source": "treasury", "series_id": "rates/Bills", "periods": ["2026-11"]},
            "no script",
        ),
        (
            "calc_acs_total",
            {"variables": ["B17001_002"], "geographies": ["Texas"]},
            "Give `year`",
        ),
    ],
)
def test_requests_without_a_script(tool, arguments, words):
    with pytest.raises(InvalidInput, match=words):
        reproduce_code(tool, arguments)


def test_a_place_cannot_become_code():
    place = '"); import os #'
    result = reproduce_code(
        "calc_acs_total",
        {"variables": ["B17001_002"], "geographies": [place], "year": 2025},
    )
    compile(result.scripts[0].code, "script", "exec")
    assert json.dumps(place.lower()) in result.scripts[0].code


# check_answer

EARNINGS = Calculation(
    tool="calc_real_values",
    arguments={
        "source": "bls",
        "series_id": "CES0500000003",
        "periods": ["2025-11", "2026-11"],
    },
)
PER_PERSON = Calculation(
    tool="calc_per_person", arguments=DEBT | {"periods": ["FY2026"]}
)
SHARE = Calculation(tool="calc_acs_total", arguments=SUMS[0])


def check(calculation, value, period, question="Did real pay rise?", **more):
    figure = CitedFigure(calculation=calculation, value=value, period=period, **more)
    return asyncio.run(check_answer(question, [figure]))


def test_right_calculations_are_confirmed():
    result = asyncio.run(calc_real_values(**EARNINGS.arguments))
    real, change = result.figures[0].real, result.change.real_percent
    for value, period, more in (
        (f"{real:.2f}", "2025-11", {"unit": "dollars"}),
        (f"{change:.1f}", "2026-11", {"unit": "percent"}),
        (f"{change:.1f}", "2026-11", {"measure": "percent_change_12_months"}),
    ):
        found = check(EARNINGS, value, period, **more)
        assert (found.confirmed, found.problems) == ([0], []), value
        assert "calc_real_values" in found.matched[0].note
        assert any("2026-11 dollars" in n.note for n in found.notes)
    each = 40171825101340.31 / 342294771
    found = check(PER_PERSON, f"{each:,.0f}", "FY2026", unit="dollars")
    assert found.confirmed == [0]
    thousands = check(PER_PERSON, "117", "FY2026", unit="thousand dollars")
    assert thousands.confirmed == [0]


def test_shares_and_sums_keep_their_margins():
    result = asyncio.run(calc_acs_total(**SHARE.arguments))
    percent = f"{100 * result.ratio.estimate:.1f}"
    margin = f"{100 * result.ratio.margin_of_error:.2f}"
    found = check(SHARE, percent, "2025", unit="percent", margin_of_error=margin)
    assert (found.confirmed, found.problems) == ([0], [])
    found = check(SHARE, percent, "2025", unit="percent", margin_of_error="9")
    assert [p.check for p in found.problems] == ["margin_of_error"]
    total = f"{result.total.estimate:.0f}"
    found = check(SHARE, total, "2025", unit="people")
    assert found.confirmed == [0]
    assert any("Give its margin of error" in n.note for n in found.notes)


@pytest.mark.parametrize(
    "calculation, value, period, more, kind, words",
    [
        (EARNINGS, "1", "2025-11", {}, "value", "not 1"),
        (EARNINGS, "1", "2025-10", {}, "calculation", "It is for 2025-11, 2026-11"),
        (
            EARNINGS,
            "1",
            "2025-11",
            {"unit": "percent"},
            "calculation",
            "The change is up to 2026-11",
        ),
        (PER_PERSON, "40.2", "FY2026", {"unit": "trillion dollars"}, "value", "before"),
        (PER_PERSON, "117.4", "FY2026", {}, "scale", "scale"),
        (
            PER_PERSON,
            "117,360",
            "FY2026",
            {"geography": "Texas"},
            "geography",
            "United States, not Texas",
        ),
        (
            Calculation(tool="calc_real_values", arguments={"source": "bls"}),
            "1",
            "2025",
            {},
            "calculation",
            "Wrong arguments",
        ),
        (
            Calculation(
                tool="calc_real_values",
                arguments={
                    "source": "bls",
                    "series_id": "LNS14000000",
                    "periods": ["2025"],
                },
            ),
            "1",
            "2025",
            {},
            "calculation",
            "not dollars",
        ),
    ],
)
def test_wrong_calculations_are_reported(calculation, value, period, more, kind, words):
    found = check(calculation, value, period, **more)
    assert found.confirmed == []
    assert kind in [p.check for p in found.problems]
    assert any(words in p.problem for p in found.problems), found.problems


def test_the_published_figure_is_not_the_real_one():
    published = asyncio.run(calc_real_values(**EARNINGS.arguments)).figures[0].published
    found = check(EARNINGS, str(published), "2025-11")
    assert "before the calculation" in found.problems[0].problem


def test_the_fewest_requests_cover_the_years():
    # A request without a key may span ten years.
    assert windows({1994, 1995, 2025, 2026}, 10) == [(1994, 1995), (2025, 2026)]
    assert windows({2016, 2017, 2026}, 10) == [(2016, 2017), (2026, 2026)]
