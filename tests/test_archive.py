"""Offline tests: made-up downloads go through the real job, store and tool."""

import asyncio
import json
from datetime import UTC, datetime

import pytest

from unitedstats.archive import collect, store, tools
from unitedstats.archive.model import ArchivedFile, Reading
from unitedstats.bls import archive as bls
from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.core.http import Download


def day(number, hour=16):
    return datetime(2026, 11, number, hour, tzinfo=UTC)


def read(content, series_id):
    values = json.loads(content).get(series_id)
    return (
        Reading("Jobs", "thousands", values, frozenset(["2026-10"])) if values else None
    )


@pytest.fixture
def archive(monkeypatch, tmp_path):
    """Returns a function that runs the job with a given content, on a given day."""
    cache.clear()
    monkeypatch.setenv("UNITEDSTATS_ARCHIVE_DIR", str(tmp_path))
    downloads = []

    async def fetch():
        return downloads[-1]

    file = ArchivedFile(
        "jobs", "BLS", "Jobs", "https://x", read, "A", "Any.", None, fetch
    )
    monkeypatch.setattr(tools, "BY_ID", {"jobs": file})
    monkeypatch.setattr(tools, "FILES", (file,))

    def run(values, retrieved, modified=None):
        content = values if isinstance(values, bytes) else json.dumps(values).encode()
        downloads.append(Download(content, retrieved, modified))
        return asyncio.run(collect.collect(tmp_path, [file]))

    run.folder = tmp_path
    return run


def vintage(**arguments):
    call = {"file_id": "jobs", "series_id": "A", "periods": ["2026-09"], **arguments}
    return asyncio.run(tools.us_get_vintage(**call))


def test_figure_on_a_date_and_its_revision(archive):
    archive({"A": {"2026-09": 60}}, day(5))
    archive({"A": {"2026-09": 60}}, day(6))
    archive({"A": {"2026-09": 3}}, day(7))
    assert vintage(as_of="2026-11-05").values[0].value == 60
    assert vintage(as_of="2026-11-06").values[0].value == 60
    assert vintage(as_of="2026-11-07").values[0].value == 3
    history = vintage()
    assert [v.value for v in history.values] == [60, 3]
    assert history.values[0].last_seen_at == day(6)
    # An unchanged file is checked, not stored again.
    assert len(list(archive.folder.glob("archive-2026/*.gz"))) == 2


def test_before_the_first_copy_there_is_no_answer(archive):
    archive({"A": {"2026-09": 60}}, day(5), modified=day(3))
    assert vintage(as_of="2026-11-03").values[0].value == 60
    with pytest.raises(NotFound, match="first copy of this file dates from 2026-11-03"):
        vintage(as_of="2026-11-02")


def test_gap_between_checks_is_reported(archive):
    archive({"A": {"2026-09": 60}}, day(5))
    archive({"A": {"2026-09": 3}}, day(9))
    assert "changed between" in vintage(as_of="2026-11-07").warnings[0]
    assert not vintage(as_of="2026-11-05").warnings
    assert "last checked on 2026-11-09" in vintage(as_of="2026-11-12").warnings[0]


def test_publisher_date_settles_the_gap(archive):
    archive({"A": {"2026-09": 60}}, day(5))
    archive({"A": {"2026-09": 3}}, day(9), modified=day(8))
    result = vintage(as_of="2026-11-07")
    assert result.values[0].value == 60 and not result.warnings
    assert vintage(as_of="2026-11-08").values[0].value == 3


def test_older_publisher_date_does_not_rewrite_the_past(archive):
    archive({"A": {"2026-09": 60}}, day(5))
    archive({"A": {"2026-09": 3}}, day(9), modified=day(1))
    # On day 5 we saw 60, so the file dated day 1 cannot have been up then.
    first, second = vintage().values
    assert (first.value, second.value) == (60, 3)
    assert second.published_by == day(5)


def test_wrong_requests(archive):
    archive({"A": {"2026-09": 60}}, day(5))
    with pytest.raises(NotFound, match="not in jobs"):
        vintage(series_id="Z")
    with pytest.raises(NotFound, match="no figure for 2030-01"):
        vintage(periods=["2030-01"])
    assert (
        "No figure for 2030-01" in vintage(periods=["2026-09", "2030-01"]).warnings[0]
    )
    for bad in ({"as_of": "nov"}, {"as_of": "2999-01-01"}, {"periods": []}):
        with pytest.raises(InvalidInput):
            vintage(**bad)
    with pytest.raises(InvalidInput, match="Files: jobs"):
        vintage(file_id="nope")


def test_unreadable_file_is_kept_and_reported(archive):
    assert archive(b"new layout", day(5)) == ["jobs"]
    assert len(store.load_index(archive.folder).copies) == 1


def test_damaged_copy_is_refused(archive):
    archive({"A": {"2026-09": 60}}, day(5))
    index = store.load_index(archive.folder)
    index.copies[0].sha256 = "0" * 64
    store.save_index(archive.folder, index)
    with pytest.raises(UpstreamError, match="checksum"):
        vintage()


def test_bls_copy_ignores_what_changes_on_every_call(monkeypatch):
    times = iter([10, 20])
    row = {"year": "2026", "period": "M11", "value": "1", "footnotes": [{"code": "P"}]}

    async def post(url, body):
        assert len(body["seriesid"]) <= 25
        series = [{"seriesID": "CES0000000001", "data": [row]}]
        return {
            "status": "REQUEST_SUCCEEDED",
            "responseTime": next(times),
            "Results": {"series": series},
        }

    monkeypatch.setattr(bls, "post_json", post)
    file = bls.ARCHIVED[0]
    first, second = (asyncio.run(file.download()).content for _ in range(2))
    assert first == second
    reading = file.read(first, "CES0000000001")
    assert reading.values == {"2026-11": 1.0} and reading.preliminary == {"2026-11"}
    assert file.read(first, "NOPE") is None
