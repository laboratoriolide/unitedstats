"""Excel files, and the limit on the size of an answer."""

import asyncio
import json
from datetime import datetime
from io import BytesIO

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError
from openpyxl import load_workbook

from tests.test_hosting import post, serve
from unitedstats.core.messages import ClearErrorsMiddleware
from unitedstats.core.search import ToolSearch
from unitedstats.core.size import SizeLimitMiddleware
from unitedstats.export import files, workbook
from unitedstats.export.tools import export_excel
from unitedstats.hosting.settings import Settings, read

PROVENANCE = {"source": "BLS", "url": "https://x.example", "notice": "BLS says so."}
SERIES = {
    "units": "percent",
    "series": [
        {
            "series_id": "A",
            "title": "=1+1",
            "citation": "BLS, A.",
            "observations": [
                {"period": "2026-11", "value": 4.5, "footnotes": ["p", "r"]},
                {"period": "2026-10", "value": None, "footnotes": []},
            ],
        },
        {"series_id": "B", "title": "B", "citation": "BLS, B.", "observations": []},
    ],
    "warnings": ["Careful."],
    "provenance": PROVENANCE,
}


def sheets(content):
    book = load_workbook(BytesIO(content))
    return {
        s.title: [[c.value for c in row] for row in s.iter_rows()] for s in book
    }, book


def test_one_row_for_each_figure():
    found, book = sheets(workbook.build(SERIES, "bls_get_series", {"a": 1}))
    assert found["series"] == [
        ["series_id", "title", "period", "value", "footnotes"],
        ["A", "=1+1", "2026-11", 4.5, "p; r"],
        ["A", "=1+1", "2026-10", None, None],
        ["B", "B", None, None, None],
    ]
    # Text, not a formula.
    assert book["series"]["B2"].data_type == "s"


def test_the_source_sheet_keeps_what_a_citation_needs():
    found, _ = sheets(workbook.build(SERIES, "bls_get_series", {"a": 1}))
    about = [tuple(row) for row in found["Source"]]
    for pair in [
        ("units", "percent"),
        ("warnings", "Careful."),
        ("citation", "BLS, A."),
        ("citation", "BLS, B."),
        ("notice", "BLS says so."),
        ("tool", "bls_get_series"),
        ("arguments", '{"a": 1}'),
    ]:
        assert pair in about


def test_report_columns_nested_records_and_repeated_names():
    data = {
        "columns": ["2024", "2025"],
        "rows": [{"label": "All", "values": [1, 2], "note": "a\x00b"}],
        "best": {"date": "2026-12-24", "range": {"low": 1}},
        "places": [{"name": "x", "available": [{"name": "y"}]}],
        "provenance": [PROVENANCE, PROVENANCE],
    }
    found, _ = sheets(workbook.build(data, "t", {}))
    assert found["rows"] == [["label", "2024", "2025", "note"], ["All", 1, 2, "ab"]]
    assert found["best"] == [["date", "range_low"], [datetime(2026, 12, 24), 1]]
    assert found["places"] == [["name", "available_name"], ["x", "y"]]


def make_server(max_kb=10, can_export=True):
    server = FastMCP("test")
    runs = []

    def numbers(n: int) -> dict:
        runs.append(n)
        rows = [{"i": i} for i in range(n)]
        return {"rows": rows, "citation": "C.", "provenance": PROVENANCE}

    def nothing() -> dict:
        return {"text": "x"}

    for function in (numbers, nothing, export_excel):
        server.add_tool(function)
    server.add_middleware(ClearErrorsMiddleware(["numbers", "nothing", "export_excel"]))
    server.add_middleware(SizeLimitMiddleware(max_kb, can_export))
    server.add_transform(ToolSearch())
    return server, runs


def call(server, name, **arguments):
    async def run():
        async with Client(server) as session:
            return await session.call_tool(
                "call_tool", {"name": name, "arguments": arguments}
            )

    return asyncio.run(run())


def test_a_large_answer_is_refused_with_advice():
    server, _ = make_server()
    assert len(call(server, "numbers", n=10).structured_content["rows"]) == 10
    with pytest.raises(ToolError) as error:
        call(server, "numbers", n=5000)
    text = str(error.value)
    assert text.startswith("numbers returned ") and "limit is 10 KB" in text
    assert "rows, with 5000 entries" in text and "export_excel" in text
    server, _ = make_server(can_export=False)
    with pytest.raises(ToolError) as error:
        call(server, "numbers", n=5000)
    assert "export_excel" not in str(error.value)


def test_saves_all_rows_of_an_answer_too_large_to_show(tmp_path, monkeypatch):
    monkeypatch.setattr(files, "folder", tmp_path / "new")
    server, _ = make_server()
    result = call(server, "export_excel", tool_name="numbers", arguments={"n": 5000})
    answer = result.structured_content
    assert answer["sheets"] == [{"name": "rows", "rows": 5000}]
    assert answer["citations"] == ["C."] and answer["link"] is None
    (path,) = (tmp_path / "new").iterdir()
    assert answer["path"] == str(path)
    assert len(sheets(path.read_bytes())[0]["rows"]) == 5001


def test_without_a_folder_nothing_is_fetched(monkeypatch):
    monkeypatch.setattr(files, "folder", None)
    server, runs = make_server()
    with pytest.raises(ToolError, match="UNITEDSTATS_EXPORT_DIR"):
        call(server, "export_excel", tool_name="numbers", arguments={"n": 1})
    assert runs == []


def test_errors_of_the_exported_tool_are_clear(tmp_path, monkeypatch):
    monkeypatch.setattr(files, "folder", tmp_path)
    server, _ = make_server()
    for name, arguments, expected in [
        ("nothing", {}, "no table to export"),
        ("numbrs", {}, "Did you mean numbers"),
        ("numbers", {"m": 1}, "there is no argument m"),
    ]:
        with pytest.raises(ToolError, match=expected):
            call(server, "export_excel", tool_name=name, arguments=arguments)
    assert list(tmp_path.iterdir()) == []


def test_file_names_cannot_leave_the_folder():
    assert files.file_name("../../etc/x").startswith("_etc_x-")


def test_a_web_server_gives_a_link(monkeypatch):
    server, _ = make_server()
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": "export_excel",
            "arguments": {"tool_name": "numbers", "arguments": {"n": 3}},
        },
    }
    settings = Settings(auth_token="secret")
    ask = post(json=body, headers={"Authorization": "Bearer secret"})

    def answer():
        (reply,) = serve(settings, [ask], server)
        return json.loads(reply.text)["result"]["structuredContent"]

    first = answer()
    assert first["path"] is None and first["expires"]
    base, path = first["link"].split("stats.example", 1)
    assert base == "http://"
    # The link alone opens the file: a browser does not send the server's token.
    good, bad = serve(settings, [("GET", path, {}), ("GET", "/exports/x/y.xlsx", {})])
    assert good.status_code == 200 and good.headers["content-type"] == files.XLSX
    assert sheets(good.content)[0]["rows"] == [["i"], [0], [1], [2]]
    assert bad.status_code == 404

    monkeypatch.setattr(files, "public_url", "https://stats.example.org")
    assert answer()["link"].startswith("https://stats.example.org/exports/")


def test_settings():
    chosen = read({"UNITEDSTATS_EXPORT_DIR": "~/x", "UNITEDSTATS_MAX_ANSWER_KB": "50"})
    assert chosen.export_dir and chosen.export_dir.is_absolute()
    assert chosen.max_answer_kb == 50
    for wrong in (
        {"UNITEDSTATS_TRANSPORT": "http", "UNITEDSTATS_EXPORT_DIR": "/x"},
        {"UNITEDSTATS_PUBLIC_URL": "stats.example.org"},
    ):
        with pytest.raises(ValueError, match=list(wrong)[-1]):
            read(wrong)
