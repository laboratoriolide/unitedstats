"""The scripts are run for real, against a local server that answers like BLS."""

import csv
import json
import os
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from unitedstats.bls import constants
from unitedstats.core.errors import InvalidInput
from unitedstats.reproduce.tools import reproduce_code

IDS = ["LNS14000000", "CUSR0000SA0"]
SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}


@pytest.fixture
def fake_bls():
    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            received.append(body)
            year = body["endyear"]
            rows = [
                {
                    "year": year,
                    "period": "M11",
                    "value": "4.0",
                    "footnotes": [{"code": "P", "text": "preliminary"}],
                },
                {"year": year, "period": "M10", "value": "-", "footnotes": [{}]},
            ]
            series = [{"seriesID": s, "data": rows} for s in body["seriesid"]]
            reply = json.dumps(
                {
                    "status": "REQUEST_SUCCEEDED",
                    "message": [],
                    "Results": {"series": series},
                }
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(reply)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/", received
    server.shutdown()


def run_script(result, language, url, folder, real_url=constants.V1.url):
    rscript = shutil.which("Rscript")
    if language == "r" and not rscript:
        # CI sets REQUIRE_R, so a missing R cannot pass unnoticed there.
        assert not os.environ.get("REQUIRE_R"), "Rscript is not installed"
        pytest.skip("Rscript is not installed")
    code = next(s.code for s in result.scripts if s.language == language)
    path = folder / "script"
    path.write_text(code.replace(real_url, url) + SAVE[language])
    command = [sys.executable if language == "python" else rscript, str(path)]
    env = {**os.environ, "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"}
    done = subprocess.run(
        command,
        check=False,
        cwd=folder,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    with open(folder / "out.csv") as file:
        return list(csv.DictReader(file))


@pytest.mark.parametrize("language", ["python", "r"])
def test_series_script_runs(language, fake_bls, tmp_path):
    url, received = fake_bls
    # 12 years is more than v1 gives per call, so the script asks twice.
    arguments = {"series_ids": IDS, "start_year": 2015, "end_year": 2026}
    result = reproduce_code("bls_get_series", arguments, language)
    rows = run_script(result, language, url, tmp_path)
    assert [(b["startyear"], b["endyear"]) for b in received] == [
        ("2015", "2024"),
        ("2025", "2026"),
    ]
    assert received[0]["seriesid"] == IDS
    assert [r["series_id"] for r in rows] == sorted(IDS * 4)
    assert [(r["year"], r["period"], float(r["value"])) for r in rows[:1]] == [
        ("2026", "M11", 4.0)
    ]
    assert rows[0]["preliminary"].lower() == "true"
    assert (rows[1]["value"], rows[1]["preliminary"].lower()) == ("NA", "false")
    assert (tmp_path / "data/raw/bls_2.json").exists()


@pytest.mark.parametrize("language", ["python", "r"])
def test_latest_script_keeps_one_row(language, fake_bls, tmp_path):
    url, received = fake_bls
    result = reproduce_code("bls_get_latest", {"series_ids": IDS[:1]}, language)
    rows = run_script(result, language, url, tmp_path)
    assert received[0]["seriesid"] == IDS[:1]
    assert [r["period"] for r in rows] == ["M11"]


def test_bad_requests():
    for tool, arguments in [
        ("plan_query", {}),
        ("bls_get_series", {}),
        ("bls_get_series", {"series_ids": IDS, "latest": True}),
        ("bls_get_series", {"series_ids": ['X"); import os #']}),
    ]:
        with pytest.raises(InvalidInput):
            reproduce_code(tool, arguments)
