"""Offline tests. The rows are real replies of the API, read on 2026-12-23."""

import asyncio
import csv
import json
import os
import shutil
import subprocess
import sys
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.nyfed import client, constants
from unitedstats.reproduce.tools import reproduce_code


def effr(day, rate, low, high=None, **more):
    row = {"effectiveDate": day, "type": "EFFR", "percentRate": rate}
    row |= {"targetRateFrom": low, "revisionIndicator": ""} | more
    return row if high is None else row | {"targetRateTo": high}


EFFR = effr(
    "2026-12-22",
    4.14,
    4.00,
    4.25,
    percentPercentile1=4.11,
    percentPercentile25=4.13,
    percentPercentile75=4.15,
    percentPercentile99=4.20,
    volumeInBillions=86,
)
# A day whose percentiles were not published.
SOFR = {
    "effectiveDate": "2021-08-05",
    "type": "SOFR",
    "percentRate": 0.05,
    "percentPercentile1": "NA",
    "percentPercentile25": "NA",
    "percentPercentile75": "NA",
    "percentPercentile99": "NA",
    "volumeInBillions": 901,
    "revisionIndicator": "",
    "footnoteId": 2,
}
AVERAGES = {
    "effectiveDate": "2026-12-23",
    "type": "SOFRAI",
    "average30day": 4.04772,
    "average90day": 3.96756,
    "average180day": 3.83423,
    "index": 1.27253723,
    "revisionIndicator": "",
}
OLD = effr("2000-07-10", 6.51, 6.50, revisionIndicator="r")


@pytest.fixture
def fake(monkeypatch):
    cache.clear()
    calls = []

    def install(replies):
        async def get(url, params):
            calls.append((url.removeprefix(constants.API), params))
            path = "/".join(url.removeprefix(constants.API).split("/")[:2])
            return {"refRates": replies.get(path, [])}

        monkeypatch.setattr(client, "get_json", get)
        return calls

    return install


def get(*args):
    return asyncio.run(client.get_rates(*args))


def test_newest_value_with_target_notice_and_cache(fake):
    calls = fake({"unsecured/effr": [EFFR]})
    result = get(["EFFR"])
    day = result.rates[0].observations[0]
    assert (day.date, day.value) == ("2026-12-22", 4.14)
    assert (day.target_low, day.target_high, day.volume_billions) == (4.0, 4.25, 86)
    assert day.percentiles.p99 == 4.20 and not day.revised
    assert calls == [("unsecured/effr/last/1.json", {})]
    assert get(["EFFR"]).provenance.cached and len(calls) == 1
    # The terms of use require both texts.
    assert "The EFFR data is subject to the Terms of Use" in result.provenance.notice
    assert "© 20" in result.rates[0].citation


@pytest.mark.parametrize(
    "rate, path, title",
    # The titles of newyorkfed.org/markets/reference-rates/bgcr and .../tgcr.
    [
        ("BGCR", "secured/bgcr", "Broad General Collateral Rate"),
        ("TGCR", "secured/tgcr", "Tri-Party General Collateral Rate"),
    ],
)
def test_each_repo_rate_asks_for_its_own(fake, rate, path, title):
    row = {"effectiveDate": "2026-12-23", "type": rate, "percentRate": 4.17}
    calls = fake({path: [row]})
    (series,) = get([rate]).rates
    assert (series.title, series.observations[0].value) == (title, 4.17)
    assert calls == [(f"{path}/last/1.json", {})]


def test_averages_and_index_share_one_call(fake):
    calls = fake({"secured/sofrai": [AVERAGES]})
    result = get(["SOFR30", "SOFR90", "SOFR180", "SOFRINDEX"])
    values = {r.rate: (r.observations[0].value, r.units) for r in result.rates}
    assert values == {
        "SOFR30": (4.04772, "Percent"),
        "SOFR90": (3.96756, "Percent"),
        "SOFR180": (3.83423, "Percent"),
        "SOFRINDEX": (1.27253723, "Index 2018-04-02=1"),
    }
    assert len(calls) == 1


def test_gaps_in_old_rows(fake):
    calls = fake({"unsecured/effr": [OLD], "secured/sofr": [SOFR]})
    result = get(["EFFR", "SOFR"], date(2000, 7, 1), date(2000, 7, 10))
    old, sofr = (r.observations[0] for r in result.rates)
    assert (old.target_low, old.target_high, old.revised) == (6.5, None, True)
    assert old.percentiles is None and old.volume_billions is None
    assert (sofr.percentiles, sofr.footnote) == (None, 2)
    assert calls[0][1] == {"startDate": "2000-07-01", "endDate": "2000-07-10"}
    assert "The API holds SOFR from 2018-04-02 only." in result.warnings


def test_the_change_of_method_of_2016_is_said(fake):
    fake({"unsecured/effr": [EFFR], "unsecured/obfr": [EFFR | {"type": "OBFR"}]})

    def said(name, start, end):
        return any("weighted median" in w for w in get([name], start, end).warnings)

    assert said("EFFR", date(2016, 2, 1), date(2016, 4, 1))
    assert not said("EFFR", date(2016, 3, 1), date(2016, 4, 1))
    assert not said("EFFR", date(2016, 1, 4), date(2016, 2, 29))
    assert not said("OBFR", date(2016, 2, 1), date(2016, 4, 1))


def test_rate_with_no_data_is_a_warning(fake):
    fake({"unsecured/effr": [EFFR]})
    assert get(["EFFR", "OBFR"]).warnings == ["No OBFR for those dates."]


def test_errors(fake, monkeypatch):
    fake({})
    day = date(2026, 11, 26)
    with pytest.raises(NotFound, match="weekends and holidays"):
        get(["EFFR"], day, day)
    for arguments in [
        ([],),
        (["EFFR"], None, day),
        (["EFFR"], day, date(2026, 1, 1)),
        (["EFFR"], date(2020, 1, 1), day),
        (["EFFR", "SOFR"], date(2025, 6, 1), day),
    ]:
        with pytest.raises(InvalidInput):
            get(*arguments)
    fake({"unsecured/effr": [{"type": "EFFR", "percentRate": 4.14}]})
    with pytest.raises(UpstreamError):
        get(["EFFR"])

    async def error(url, params):
        return {"message": "down"}

    monkeypatch.setattr(client, "get_json", error)
    with pytest.raises(UpstreamError):
        get(["OBFR"])


def test_target_changes(fake):
    calls = fake(
        {
            "unsecured/effr": [
                effr("2008-12-17", 0.12, 0.0, 0.25),
                effr("2008-12-16", 0.17, 0.0, 0.25),
                effr("2008-12-15", 0.18, 1.0),
                effr("2008-10-30", 0.35, 1.0),
                effr("2008-10-29", 0.67, 1.0),
                effr("2008-10-28", 0.82, 1.5),
            ]
        }
    )
    # The change on the first day asked for counts, so earlier days are fetched.
    result = asyncio.run(
        client.get_target_changes(date(2008, 10, 29), date(2008, 12, 17))
    )
    assert calls[0][1]["startDate"] == "2008-10-19"
    newest, oldest = result.changes
    assert (newest.date, newest.direction) == ("2008-12-16", "lowered")
    assert (newest.low, newest.high) == (0.0, 0.25)
    assert (newest.previous_low, newest.previous_high) == (1.0, None)
    assert (oldest.date, oldest.previous_low, oldest.low) == ("2008-10-29", 1.5, 1.0)
    assert (result.current_low, result.current_high) == (0.0, 0.25)
    # A decision takes two days to show here, so the answer says how old the target is.
    assert "still the old target" in result.note and result.covers_to == "2008-12-17"
    # A change before the first day asked for does not count.
    later = asyncio.run(
        client.get_target_changes(date(2008, 10, 30), date(2008, 12, 17))
    )
    assert [c.date for c in later.changes] == ["2008-12-16"]


@pytest.fixture
def fake_server():
    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            received.append(self.path)
            rows = [AVERAGES] if "sofrai" in self.path else [EFFR, OLD]
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"refRates": rows}).encode())

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/", received
    server.shutdown()


@pytest.mark.parametrize("language", ["python", "r"])
def test_script_runs(language, fake_server, tmp_path):
    url, received = fake_server
    runner = sys.executable if language == "python" else shutil.which("Rscript")
    if not runner:
        assert not os.environ.get("REQUIRE_R"), "Rscript is not installed"
        pytest.skip("Rscript is not installed")
    arguments = {
        "rates": ["EFFR", "SOFR30"],
        "start_date": "2026-12-01",
        "end_date": "2026-12-23",
    }
    code = reproduce_code("nyfed_get_rates", arguments, language).scripts[0].code
    save = {
        "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
        "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
    }
    path = tmp_path / "script"
    path.write_text(code.replace(constants.API, url) + save[language])
    env = {**os.environ, "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"}
    done = subprocess.run(
        [runner, str(path)],
        check=False,
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    query = "/search.json?startDate=2026-12-01&endDate=2026-12-23"
    assert received == [f"/unsecured/effr{query}", f"/secured/sofrai{query}"]
    with open(tmp_path / "out.csv") as file:
        rows = list(csv.DictReader(file))
    assert [(r["rate"], r["date"], float(r["value"])) for r in rows] == [
        ("EFFR", "2026-12-22", 4.14),
        ("EFFR", "2000-07-10", 6.51),
        ("SOFR30", "2026-12-23", 4.04772),
    ]
    assert (rows[1]["target_low"], rows[1]["target_high"]) == ("6.5", "NA")


def test_script_rejects_what_is_not_a_rate():
    with pytest.raises(InvalidInput):
        reproduce_code("nyfed_get_rates", {"rates": ['X"); import os #']})
