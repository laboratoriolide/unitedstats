"""Offline tests on small files in the layout of the IRS's own."""

import asyncio
import csv
import math
import os
import shutil
import subprocess
import sys
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.core.http import Download
from unitedstats.irs import constants, files, scripts, tools
from unitedstats.irs.constants import FIPS_TO_POSTAL, ITEMS, STATES
from unitedstats.planner.tools import plan_query
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
FIPS = {postal: code for code, postal in FIPS_TO_POSTAL.items()}
# Written out, not read from ITEMS, so that a wrong code there fails. For tax year 2023
# the nation's amount in each A column is the one the IRS prints under the label at the
# right in its Excel table, irs.gov/pub/irs-soi/23in54us.xlsx.
COLUMNS = {
    "agi": "A00100",  # Adjusted gross income (AGI)
    "total_income": "A02650",  # Total income
    "wages": "A00200",  # Salaries and wages in AGI
    "interest": "A00300",  # Taxable interest
    "dividends": "A00600",  # Ordinary dividends
    "business_income": "A00900",  # Business or profession net income (less loss)
    "capital_gains": "A01000",  # Net capital gain (less loss)
    "ira_distributions": "A01400",  # Taxable individual retirement arrangements ...
    "pensions": "A01700",  # Taxable pensions and annuities
    "social_security": "A02500",  # Taxable social security benefits
    "unemployment": "A02300",  # Unemployment compensation
    "partnership_income": "A26270",  # Partnership/S-corp net income (less loss)
    "itemized_deductions": "A04470",  # Total itemized deductions
    "state_local_income_tax": "A18425",  # State and local income taxes
    "real_estate_tax": "A18500",  # Real estate taxes
    "mortgage_interest": "A19300",  # Home mortgage interest paid
    "charitable_contributions": "A19700",  # Total charitable contributions
    "taxable_income": "A04800",  # Taxable income
    "income_tax": "A06500",  # Income tax after credits
    "total_tax": "A10300",  # Total tax liability
    "earned_income_credit": "A59660",  # Earned income credit
    "additional_child_tax_credit": "A11070",  # Additional child tax credit
    "refunds": "A11902",  # Overpayments refunded
}
ITEM_COLUMNS = ["A00100"] + [
    letter + column[1:]
    for column in COLUMNS.values()
    if column != "A00100"
    for letter in "NA"
]


def income_file(year):
    """Amounts grow with the state's place in the list, and with the year."""
    skipped = {"N01400", "A01400", "N01700", "A01700"} if year == 2018 else set()
    columns = [c for c in ITEM_COLUMNS if c not in skipped]
    heading = ["STATE", "AGI_STUB", "N1", "N2", "MARS1", *columns]
    lines = [",".join(heading)]
    for place, state in enumerate(["US", *STATES, "OA", *(["PR"] * (year >= 2018))]):
        for stub in range(11):
            cells = [state, str(stub), f'"{1000 * (stub + 1):,}"', '"2,500"', "7"]
            for column in columns:
                value = (place + 1) * (stub + 1) * 100 + year
                if column == "A00100":
                    value = value * 50 * (-1 if stub == 1 else 1)
                if stub == 10 and column.endswith("59660"):
                    value = 0  # merged into another class
                cells.append(f'"{value:,}"')
            lines.append(",".join(cells))
    return "\n".join(lines).encode()


def flow_value(year, origin, destination):
    """People who moved. More go to Texas, and more leave California."""
    return (
        20
        + int(origin) % 7
        + (year - 2000)
        + (500 if destination == "48" else 0)
        + (300 if origin == "06" else 0)
    )


def migration_file(year, inflow):
    first, second = ("y2", "y1") if inflow else ("y1", "y2")
    dash = "-" if year >= 2014 else " "
    agi = "agi" if year == 2024 else "AGI"
    other = f"{second}_statefips,{second}_state,{second}_state_name"
    lines = [f"{first}_statefips,{other},n1,n2,{agi}"]
    for state, code in FIPS.items():
        flows = {}
        for other, other_code in FIPS.items():
            if other != state:
                pair = (other_code, code) if inflow else (code, other_code)
                flows[other_code] = flow_value(year, *pair)
        total = sum(flows.values())

        def line(other, short, name, people, code=code):
            return f"{code},{other},{short},{name},{people // 2},{people},{people * 60}"

        label = f"{state} Total Migration{dash}"
        lines += [
            line("96", state, f"{label}US and Foreign", total + 80),
            line("97", state, f"{label}US", total),
            line("98", state, f"{label}Foreign", 80 if inflow else 60),
        ]
        if year == 2012 and inflow and state == "MA":
            lines.append(line("72", "MA", "72", 11))  # the IRS file has this row
        if year >= 2014:
            lines.append(line("97", state, f"{label}Same State", 5000))
        lines.append(line(code, state, f"{state} Non-migrants", 90000))
        for other_code, people in flows.items():
            other = FIPS_TO_POSTAL[other_code]
            origin = other_code if inflow else code
            destination = code if inflow else other_code
            if (origin, destination) == ("10", "56"):
                # Withheld: marked with -1 until 2022, then left out.
                if year < 2023:
                    lines.append(f"{code},{other_code},{other},x,-1,-1,-1")
                continue
            if (origin, destination) == ("56", "09"):
                # A true negative income, not a mark.
                lines.append(f"{code},{other_code},{other},x,51,86,-1")
                continue
            lines.append(line(other_code, other, STATES[other], people))
        lines.append(line("57", "FR", "Foreign", 80 if inflow else 60))
    return "\n".join(lines).encode()


FILES = {
    constants.income_url(year): income_file(year) for year in (2014, 2018, 2022, 2023)
} | {
    constants.migration_url(year, inflow): migration_file(year, inflow)
    for year in (2012, 2022, 2023, 2024)
    for inflow in (True, False)
}


@pytest.fixture(autouse=True)
def fake_files(monkeypatch):
    cache.clear()
    asked = []

    async def get_file(url):
        asked.append(url)
        if url not in FILES:
            raise NotFound(url)
        return Download(FILES[url], datetime(2026, 12, 24, tzinfo=UTC))

    monkeypatch.setattr(files, "get_file", get_file)
    return asked


def run(tool, **arguments):
    return asyncio.run(getattr(tools, tool)(**arguments))


def income(**arguments):
    return run("irs_get_state_income", **arguments)


def moves(**arguments):
    return run("irs_get_state_migration", **arguments)


def flows(state, **arguments):
    return run("irs_get_migration_flows", state=state, **arguments)


def test_addresses():
    # Read on the IRS pages. 2018 and the years before it are named differently.
    names = {y: constants.income_url(y).rsplit("/", 1)[1] for y in (2017, 2018, 2023)}
    assert names == {
        2017: "17in54cmcsv.csv",
        2018: "18in55cmagi.csv",
        2023: "23in55cmcsv.csv",
    }
    assert constants.migration_url(2024, True).endswith("/stateinflow2324.csv")
    assert constants.migration_url(2012, False).endswith("/stateoutflow1112.csv")


def test_each_item_reads_its_own_column():
    assert {name: item.amount for name, item in ITEMS.items()} == COLUMNS
    counts = {name: item.returns for name, item in ITEMS.items()}
    assert counts == {n: f"N{c[1:]}" for n, c in COLUMNS.items()} | {"agi": "N1"}


def test_default_is_the_nation_in_the_latest_year():
    result = income()
    assert [(r.state, r.year, r.item) for r in result.rows] == [
        ("US", 2023, "agi"),
        ("US", 2023, "income_tax"),
    ]
    agi, tax = result.rows
    assert agi.all_returns == agi.returns_with_item == 1000
    assert agi.amount == 50 * (100 + 2023)
    assert agi.average == agi.amount and agi.percent_of_agi == 100
    assert tax.percent_of_agi == 2
    assert "Historic Table 2, tax year 2023" in result.citations[0]
    assert income().provenance[0].cached


def test_a_new_year_is_found_by_its_address(monkeypatch, fake_files):
    monkeypatch.setitem(FILES, constants.income_url(2024), income_file(2024))
    assert income().rows[0].year == 2024
    tried = [url for url in fake_files if "/25in" in url]
    income()
    # The missing next year is not asked for again until the cache runs out.
    assert [url for url in fake_files if "/25in" in url] == tried and len(tried) == 1


def test_income_classes():
    rows = income(states=["Texas"], items=["agi"], by_income_class=True).rows
    assert len(rows) == 10 and rows[-1].income_class == "$1,000,000 or more"
    # Losses have no meaningful share.
    assert rows[0].amount < 0 and rows[0].percent_of_agi is None
    merged = income(items=["earned_income_credit"], by_income_class=True)
    assert merged.rows[-1].average is None and "adds them" in merged.warnings[0]


def test_income_ranking_leaves_out_what_is_not_a_state():
    result = income(states=["all states"], items=["agi"], rank_by="amount", top=2)
    assert result.total_states == 51
    assert [r.state for r in result.rows] == list(STATES)[:-3:-1]
    lowest = income(
        states=["all states"], items=["agi"], rank_by="amount", top=1, lowest=True
    )
    assert lowest.rows[0].state == "AL"


def test_child_credit_of_2021_is_not_like_the_others():
    item = "additional_child_tax_credit"
    for years, items, said in [
        ([2021], [item], True),
        ([2020], [item], False),
        ([2021], ["agi"], False),
    ]:
        warnings = constants.item_warnings(items, years)
        assert any("refundable" in w for w in warnings) is said
    arguments = {"years": [2021], "items": [item]}
    assert any(
        "several times" in note
        for note in reproduce_code("irs_get_state_income", arguments).notes
    )


def test_what_a_year_does_not_have_is_said():
    early = income(states=["PR", "OA"], years=[2014], items=["agi"])
    assert [r.state for r in early.rows] == ["OA"] and "Puerto Rico" in early.warnings[
        0
    ]
    pensions = income(years=[2018, 2023], items=["pensions"])
    assert [r.year for r in pensions.rows] == [2023]
    assert "one figure only" in pensions.warnings[0]


def test_state_totals():
    result = moves(states=["texas", "TX"])
    (row,) = result.rows
    assert (row.state, row.period) == ("TX", "2023-2024")
    assert row.net.people == row.arrived.people - row.left.people > 0
    # Two totals share code 97: other states, and the same state.
    assert row.moved_within_state.people == 5000 != row.arrived.people
    assert row.stayed.people == 90000
    assert row.arrived_from_abroad.people == 80 and row.left_abroad.people == 60
    assert not result.warnings and len(result.citations) == 2


def test_older_files():
    row = moves(states=["CA"], years=[2012]).rows[0]
    assert row.period == "2011-2012" and row.moved_within_state is None


def test_change_of_method_is_flagged():
    assert "5 percent more" in " ".join(
        moves(states=["TX"], years=[2022, 2024]).warnings
    )
    assert "5 percent" not in " ".join(
        moves(states=["TX"], years=[2023, 2024]).warnings
    )


def test_years_with_unreliable_counts_are_flagged():
    assert "DeWaard" in moves(states=["TX"], years=[2012]).warnings[0]
    assert "DeWaard" not in " ".join(moves(states=["TX"], years=[2022]).warnings)


def test_gains_and_losses():
    assert moves(rank_by="net_people", top=1).rows[0].state == "TX"
    assert moves(rank_by="net_people", top=1, lowest=True).rows[0].state == "CA"
    assert len(moves().rows) == 51


def test_flows_of_one_state():
    result = flows("Texas", top=3)
    assert result.rows[0].name == "California" and len(result.rows) == 3
    assert result.total_states == 50
    pair = flows("TX", other_states=["CA"], years=[2023, 2024])
    assert [r.period for r in pair.rows] == ["2023-2024", "2022-2023"]
    back = flows("CA", other_states=["TX"]).rows[0]
    assert (
        back.left == pair.rows[0].arrived
        and back.net.people == -pair.rows[0].net.people
    )


@pytest.mark.parametrize("year", [2022, 2024])
def test_withheld_flows_are_null_not_minus_one(year):
    result = flows("Wyoming", other_states=["Delaware"], years=[year])
    row = result.rows[0]
    assert row.arrived is None and row.net is None and row.left
    assert "withheld" in " ".join(result.warnings)
    ranked = flows("WY", years=[year], rank_by="net_people", top=50)
    assert "Delaware" in " ".join(ranked.warnings)
    assert "DE" not in [r.other_state for r in ranked.rows]
    # -1 thousand dollars is a real figure when there are returns behind it.
    assert flows("CT", other_states=["WY"], years=[year]).rows[0].arrived.agi == -1


@pytest.mark.parametrize(
    "tool, arguments",
    [
        ("irs_get_state_income", {"states": ["Harris County, Texas"]}),
        ("irs_get_state_income", {"years": [2013]}),
        ("irs_get_state_income", {"years": [2024]}),
        ("irs_get_state_income", {"rank_by": "amount"}),
        (
            "irs_get_state_income",
            {"rank_by": "amount", "items": ["agi"], "years": [2022, 2023]},
        ),
        ("irs_get_state_income", {"top": 0}),
        (
            "irs_get_state_income",
            {"states": ["all states"], "by_income_class": True},
        ),
        ("irs_get_state_migration", {"states": ["US"]}),
        ("irs_get_state_migration", {"years": [2011]}),
        ("irs_get_state_migration", {"years": [2023, 2024], "rank_by": "net_agi"}),
        ("irs_get_migration_flows", {"state": "all states"}),
        ("irs_get_migration_flows", {"state": "TX", "other_states": ["Texas"]}),
        ("irs_get_migration_flows", {"state": "TX", "years": [2023, 2024]}),
    ],
)
def test_wrong_requests(tool, arguments):
    with pytest.raises(InvalidInput):
        run(tool, **arguments)


def test_changed_layout_is_an_error(monkeypatch):
    income_name = constants.income_url(2023)
    flow_name = constants.migration_url(2024, True)
    good = FILES[flow_name].decode()
    for name, content, tool in (
        (income_name, b"a,b\n1,2\n", "irs_get_state_income"),
        (
            income_name,
            FILES[income_name].replace(b"A00100", b"A1"),
            "irs_get_state_income",
        ),
        (flow_name, b"\xff\xfe", "irs_get_state_migration"),
        (
            flow_name,
            good.replace("Same State", "Other").encode(),
            "irs_get_state_migration",
        ),
        (
            flow_name,
            "\n".join(good.splitlines()[:40]).encode(),
            "irs_get_state_migration",
        ),
    ):
        cache.clear()
        with monkeypatch.context() as patch:
            patch.setitem(FILES, name, content)
            with pytest.raises(UpstreamError):
                run(tool)


def test_planned_calls_run():
    for question in (
        "How many people moved from California to Texas in 2024?",
        "People moving to Texas",
        "Which states are people leaving?",
        "Migration in Puerto Rico",
        "Which state pays the most income tax?",
        "How many millionaires live in New York?",
        "Tax returns in Texas in 2022",
    ):
        planned = [
            step
            for topic in plan_query(question).topics
            for step in topic.steps
            if step.tool.startswith("irs_")
        ]
        assert planned, question
        for step in planned:
            assert run(step.tool, **step.arguments).rows


CASES = [
    ("irs_get_state_income", {"years": [2023]}),
    (
        "irs_get_state_income",
        {
            "states": ["Texas", "US", "PR"],
            "years": [2014, 2018, 2023],
            "items": ["pensions", "agi"],
        },
    ),
    (
        "irs_get_state_income",
        {
            "states": ["CA"],
            "years": [2022],
            "items": ["agi", "earned_income_credit"],
            "by_income_class": True,
        },
    ),
    (
        "irs_get_state_income",
        {
            "states": ["all states"],
            "years": [2023],
            "items": ["income_tax"],
            "rank_by": "percent_of_agi",
            "lowest": True,
        },
    ),
    ("irs_get_state_migration", {"years": [2012, 2024]}),
    ("irs_get_state_migration", {"years": [2024], "rank_by": "net_agi", "top": 5}),
    (
        "irs_get_migration_flows",
        {"state": "TX", "years": [2024], "rank_by": "net_people"},
    ),
    (
        "irs_get_migration_flows",
        {
            "state": "WY",
            "years": [2022],
            "rank_by": "people_in",
            "top": 60,
            "lowest": True,
        },
    ),
    (
        "irs_get_migration_flows",
        {"state": "WY", "other_states": ["DE", "TX"], "years": [2022, 2024]},
    ),
]


@pytest.fixture(scope="module")
def server():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(FILES[constants.FILES + self.path])

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def flat(result):
    """One dictionary per row, with the names the scripts use."""
    rows = []
    for row in result.rows:
        cells = {}
        for name, value in row.model_dump(exclude={"name"}).items():
            if isinstance(value, dict):
                cells |= {f"{name}_{measure}": v for measure, v in value.items()}
            elif value is not None or name in ("average", "percent_of_agi"):
                cells[name] = value
            else:
                cells |= {f"{name}_{m}": None for m in ("returns", "people", "agi")}
        rows.append(cells)
    return rows


def same(text, value):
    if value is None:
        return text == "NA"
    if isinstance(value, str):
        return text == value
    return text != "NA" and math.isclose(float(text), value, abs_tol=0.0051)


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize("tool, arguments", CASES)
def test_scripts_match_the_tool(tool, arguments, language, server, tmp_path):
    rscript = shutil.which("Rscript")
    if language == "r" and not rscript:
        assert not os.environ.get("REQUIRE_R"), "Rscript is not installed"
        pytest.skip("Rscript is not installed")
    code = reproduce_code(tool, arguments, language).scripts[0].code
    path = tmp_path / "script"
    path.write_text(code.replace(constants.FILES, server) + SAVE[language])
    done = subprocess.run(
        [sys.executable if language == "python" else rscript, str(path)],
        check=False,
        cwd=tmp_path,
        env={**os.environ, "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    with open(tmp_path / "out.csv", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    wanted = flat(run(tool, **arguments))
    assert len(rows) == len(wanted) > 0
    for row, expected in zip(rows, wanted, strict=True):
        assert row.keys() == expected.keys()
        for name, value in expected.items():
            assert same(row[name], value), (name, row, expected)


def test_scripts_ask_for_the_year():
    with pytest.raises(InvalidInput, match="Give `years`"):
        reproduce_code("irs_get_state_income", {})
    with pytest.raises(InvalidInput):
        scripts.flows_scripts('TX"); import os', years=[2024])
