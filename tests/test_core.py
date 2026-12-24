"""The cache and the HTTP calls every agency shares."""

import asyncio
import gzip
import tracemalloc
from typing import NamedTuple

import httpx
import pytest

from unitedstats.core import cache, http
from unitedstats.core.errors import NotFound, UpstreamError, UpstreamUnavailable

URL = "https://agency.example/file.csv"
MB = 1024**2


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    cache.clear()
    http._hosts.clear()
    monkeypatch.setattr(cache, "_max_bytes", 10 * MB)
    monkeypatch.setattr(http.asyncio, "sleep", no_wait(asyncio.sleep))
    yield
    cache.clear()
    http._hosts.clear()


def no_wait(sleep):
    return lambda _: sleep(0)


@pytest.fixture
def site(monkeypatch):
    """A site whose answer each test sets. Records every request it gets."""

    class Site:
        answer = staticmethod(lambda request: httpx.Response(200, content=b"data"))

    site = Site()
    site.requests = []

    async def handle(request):
        site.requests.append(request)
        await asyncio.sleep(0)
        return site.answer(request)

    client = httpx.AsyncClient
    monkeypatch.setattr(
        http.httpx,
        "AsyncClient",
        lambda **kw: client(transport=httpx.MockTransport(handle), **kw),
    )
    return site


def fetch(times=1, url=URL):
    async def run():
        calls = [http.get_file(url) for _ in range(times)]
        return await asyncio.gather(*calls, return_exceptions=True)

    return asyncio.run(run())


def test_cache_drops_the_least_recently_used():
    for name in "abc":
        cache.put(name, bytes(3 * MB), 60)
    assert cache.get("a")
    cache.put("d", bytes(3 * MB), 60)
    assert cache.get("b") is None
    assert all(cache.get(name) for name in "acd")


def test_cache_does_not_keep_what_does_not_fit():
    cache.put("small", 1, 60)
    cache.put("huge", bytes(11 * MB), 60)
    assert cache.get("huge") is None and cache.get("small") == 1


def test_cache_drops_old_entries_before_good_ones(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(cache.time, "monotonic", lambda: now[0])
    cache.put("good", bytes(4 * MB), 100)
    cache.put("old", bytes(4 * MB), 10)
    now[0] = 50
    cache.put("new", bytes(4 * MB), 100)
    assert cache.get("good") and cache.get("new") and cache.get("old") is None
    now[0] = 200
    assert cache.get("good") is None


def test_replacing_an_entry_counts_it_once():
    for _ in range(10):
        cache.put("same", bytes(4 * MB), 60)
    assert cache._total < 5 * MB
    cache.put("other", bytes(4 * MB), 60)
    assert cache.get("same")


class Row(NamedTuple):
    period: str
    value: float


def test_size_of_a_parsed_file_is_about_right():
    tracemalloc.start()
    data = {
        f"place {p}": {
            f"{y}-{p}": Row(f"{y} {p}", y * 1.5 + p) for y in range(100 + p % 50)
        }
        for p in range(300)
    }
    real = tracemalloc.get_traced_memory()[0]
    tracemalloc.stop()
    assert 0.6 * real < cache.approximate_size(data) < 1.6 * real


def test_equal_requests_at_once_are_sent_once(site):
    results = fetch(5)
    assert [r.content for r in results] == [b"data"] * 5
    assert len(site.requests) == 1
    fetch()
    assert len(site.requests) == 2


def test_different_requests_are_all_sent(site):
    async def run():
        site.answer = lambda request: httpx.Response(200, content=request.content)
        return await asyncio.gather(
            http.post_json(URL, {"id": 1}), http.post_json(URL, {"id": 2})
        )

    assert asyncio.run(run()) == [{"id": 1}, {"id": 2}]


def test_one_caller_leaving_does_not_stop_the_others(site):
    async def run():
        first = asyncio.create_task(http.get_file(URL))
        second = asyncio.create_task(http.get_file(URL))
        await asyncio.sleep(0)
        first.cancel()
        result = await second
        # With nobody left, the request itself is dropped.
        alone = asyncio.create_task(http.get_file(URL))
        await asyncio.sleep(0)
        alone.cancel()
        await asyncio.gather(first, alone, return_exceptions=True)
        return result.content, http._running

    assert asyncio.run(run()) == (b"data", {})


def test_shared_failures_reach_every_caller(site):
    site.answer = lambda request: httpx.Response(404)
    assert [type(r) for r in fetch(3)] == [NotFound] * 3


def test_a_site_that_keeps_failing_is_paused(site, monkeypatch):
    now = [0.0]
    monkeypatch.setattr(http.time, "monotonic", lambda: now[0])
    site.answer = lambda request: httpx.Response(503)
    for _ in range(http.FAILURES_TO_PAUSE):
        assert "answered HTTP 503" in str(fetch()[0])
    sent = len(site.requests)
    assert sent == http.FAILURES_TO_PAUSE * http.ATTEMPTS
    error = fetch()[0]
    assert isinstance(error, UpstreamUnavailable) and "in 60 seconds" in str(error)
    assert len(site.requests) == sent
    # Other sites still answer, and this one is tried again after the pause.
    site.answer = lambda request: httpx.Response(200, content=b"data")
    assert fetch(url="https://other.example/")[0].content == b"data"
    now[0] = 61
    assert fetch()[0].content == b"data"
    assert http._hosts["agency.example"].failures == 0


def test_a_wrong_address_or_a_spent_allowance_does_not_pause(site):
    for status in (404, 429, 403) * 3:
        site.answer = lambda request, status=status: httpx.Response(status)
        assert f"HTTP {status}" in str(fetch()[0])
    assert http._hosts["agency.example"].failures == 0


def test_a_file_that_is_too_large_is_refused(site, monkeypatch):
    monkeypatch.setattr(http, "MAX_BYTES", MB)
    # Small on the way, large once unpacked.
    packed = gzip.compress(bytes(2 * MB))
    site.answer = lambda request: httpx.Response(
        200, headers={"content-encoding": "gzip"}, content=packed
    )
    error = fetch()[0]
    assert isinstance(error, UpstreamError) and "over 1 MB" in str(error)


def test_packed_answers_and_dates_are_read(site):
    site.answer = lambda request: httpx.Response(
        200,
        headers={
            "content-encoding": "gzip",
            "last-modified": "Tue, 22 Dec 2026 13:30:00 GMT",
        },
        content=gzip.compress(b"a,b\n1,2\n"),
    )
    download = fetch()[0]
    assert download.content == b"a,b\n1,2\n"
    assert f"{download.last_modified:%Y-%m-%d %H:%M}" == "2026-12-22 13:30"
