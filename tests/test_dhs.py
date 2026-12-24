"""Offline tests on small copies of the DHS and CBP layouts."""

import asyncio
import csv
import os
import shutil
import subprocess
import sys
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlsplit

import pytest
from dhs_files import CLOSED, FILES, HEADER, PAGES, RESIDENTS, row

from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.core.http import Download
from unitedstats.dhs import countries, encounters, tools, yearbook
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}


@pytest.fixture(autouse=True)
def asked(monkeypatch):
    cache.clear()
    urls = []

    async def get(url):
        urls.append(url)
        return Download(PAGES[url], datetime(2026, 12, 24, tzinfo=UTC))

    monkeypatch.setattr(yearbook, "get_page", get)
    monkeypatch.setattr(encounters, "get_page", get)
    monkeypatch.setattr(encounters, "get_file", get)
    return urls


def run(tool, *args, **arguments):
    return asyncio.run(getattr(tools, tool)(*args, **arguments))


def border(*names, **arguments):
    return run("dhs_get_border_encounters", list(names) or None, **arguments)


def test_green_cards_by_country():
    result = run(
        "dhs_get_immigration", "permanent_residents", ["ecuador", "south korea"]
    )
    assert [c.country for c in result.countries] == ["Ecuador", "Korea, South"]
    newest = result.countries[0].values[0]
    assert (newest.fiscal_year, newest.persons) == (2024, 13_800)
    assert len(result.countries[0].values) == 10
    assert "Table 3" in result.citation and "nearest 10" in result.note
    assert not result.provenance.cached


def test_without_countries_gives_the_total_and_the_largest():
    result = run("dhs_get_immigration", "naturalizations", start_year=2024)
    names = [c.country for c in result.countries]
    # Regions and Unknown are not countries.
    assert names[:4] == ["Total", "Korea, South", "Ecuador", "Korea, North"]
    assert "Africa" not in names and "Unknown" not in names


def test_regions_and_missing_values():
    result = run(
        "dhs_get_immigration", "permanent_residents", ["Africa", "Cote d'Ivoire"]
    )
    africa, ivory = result.countries
    assert africa.values[0].persons == 121_360
    assert [v.persons for v in ivory.values[:2]] == [10, None]


def test_classes():
    result = run("dhs_get_green_card_classes", ["Ecuador"])
    persons = result.countries[0].persons
    assert persons["Immediate relatives of U.S. citizens"] == 9_730
    assert sum(persons.values()) == 2 * persons["Total"] - 10  # rounding


def test_country_names():
    names = ["Korea, North", "Korea, South", "MYANMAR (BURMA)", "Niger", "Nigeria"]
    assert countries.find("Burma", names) == "MYANMAR (BURMA)"
    assert countries.find("niger", names) == "Niger"
    with pytest.raises(InvalidInput, match="Korea, North or Korea, South"):
        countries.find("Korea", names)
    with pytest.raises(NotFound, match="Nigeria"):
        countries.find("Nigerria", names)


def test_wrong_requests():
    with pytest.raises(InvalidInput, match="2015 to 2024"):
        run("dhs_get_immigration", "naturalizations", start_year=2025)
    with pytest.raises(InvalidInput):
        run("dhs_get_immigration", "naturalizations", [" "])
    with pytest.raises(InvalidInput, match="2024 to 2027"):
        border(start_fiscal_year=2020)
    with pytest.raises(NotFound, match="CBP names only these"):
        border("Kenya")


def test_incomplete_year_is_marked_and_compared():
    result = border("Ecuador")
    newest, complete = result.citizenships[0].observations
    assert (newest.period, newest.encounters) == ("FY2027", 62)
    assert newest.months == "2026-10 to 2026-11"
    assert newest.same_months_year_earlier == 42
    assert (complete.encounters, complete.months) == (252, None)
    assert (complete.apprehensions, complete.inadmissibles) == (240, 12)
    assert result.latest_month == "2026-11"


def test_newest_file_wins_and_closed_folder_is_not_read(asked):
    result = border("Ecuador", start_fiscal_year=2024)
    found = {o.period: o.encounters for o in result.citizenships[0].observations}
    assert found == {"FY2027": 62, "FY2026": 252, "FY2025": 612, "FY2024": 1221}
    assert result.citizenships[0].observations[-1].expulsions == 9
    assert len(result.files) == 2
    assert not any(CLOSED in url or "oct-aor" in url for url in asked)
    assert border("Ecuador").provenance.cached


def test_months_and_borders():
    result = border("China", border="northern", frequency="month")
    months = {o.period: o.encounters for o in result.citizenships[0].observations}
    # A month with none is 0, not missing.
    assert len(months) == 14 and months["2026-03"] == 7 and months["2026-11"] == 0
    everyone = border(border="southwest").citizenships
    # OTHER is not a country, so it is not ranked.
    assert [c.citizenship for c in everyone[:2]] == ["Total", "ECUADOR"]
    assert "OTHER" not in [c.citizenship for c in everyone]
    assert everyone[0].observations[0].encounters == 2 * (30 + 2 + 5000)


def test_changed_layouts_are_errors():
    for page in (b"<html>Access denied</html>", RESIDENTS.replace(b"Country of", b"")):
        with pytest.raises(UpstreamError):
            yearbook.parse(page)
    southwest = "Southwest Land Border"
    for text in (
        "a,b\n1,2\n",
        HEADER,
        HEADER + row(2026, "OCT", southwest, "PERU", "Something new", 1),
        HEADER + row(2026, "OCT", "Moon", "PERU", "Apprehensions", 1),
        HEADER + row(2026, "XXX", southwest, "PERU", "Apprehensions", 1),
    ):
        with pytest.raises(UpstreamError):
            encounters.parse(text.encode())
    with pytest.raises(UpstreamError):
        encounters.links(f'<a href="{CLOSED}">')


CASES = [
    ("dhs_get_immigration", {"measure": "permanent_residents", "start_year": 2023}),
    ("dhs_get_green_card_classes", {}),
    ("dhs_get_border_encounters", {}),
    (
        "dhs_get_border_encounters",
        {"border": "southwest", "frequency": "month", "start_fiscal_year": 2025},
    ),
]


@pytest.fixture(scope="module")
def server():
    pages = {urlsplit(url).path: content for url, content in PAGES.items()}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(pages[self.path])

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def flat(result):
    """The tool's rows in the shape of the scripts', by (name, period or column)."""
    if hasattr(result, "citizenships"):
        return {
            (c.citizenship, o.period): [
                o.encounters,
                o.apprehensions,
                o.inadmissibles,
                o.expulsions,
            ]
            for c in result.citizenships
            for o in c.observations
            if o.encounters
        }
    if hasattr(result, "measure"):
        return {
            (c.country, str(v.fiscal_year)): [v.persons]
            for c in result.countries
            for v in c.values
        }
    return {(c.country, k): [v] for c in result.countries for k, v in c.persons.items()}


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize("tool, arguments", CASES)
def test_scripts_match_the_tool(tool, arguments, language, server, tmp_path):
    rscript = shutil.which("Rscript")
    if language == "r" and not rscript:
        assert not os.environ.get("REQUIRE_R"), "Rscript is not installed"
        pytest.skip("Rscript is not installed")
    code = reproduce_code(tool, arguments, language).scripts[0].code
    for host in ("https://ohss.dhs.gov", "https://www.cbp.gov"):
        code = code.replace(host, server)
    path = tmp_path / "script"
    path.write_text(code + SAVE[language])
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
        rows = {
            (r[0], r[1]): [None if v == "NA" else int(v) for v in r[2:]]
            for r in list(csv.reader(file))[1:]
        }
    if tool == "dhs_get_border_encounters":
        names = {"ECUADOR", "OTHER", "MYANMAR (BURMA)", "CHINA, PEOPLES REPUBLIC OF"}
        arguments = arguments | {
            "citizenships": sorted(names & {name for name, _ in rows})
        }
    else:
        arguments = arguments | {"countries": sorted({name for name, _ in rows})}
    assert rows and rows == flat(run(tool, **arguments))


def test_files_are_in_the_page():
    page = PAGES[encounters.constants.ENCOUNTERS_PAGE].decode()
    assert len(encounters.links(page)) == len(FILES)
