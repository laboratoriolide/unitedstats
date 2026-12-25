"""The cache and the HTTP calls every agency shares."""

import asyncio
import gzip
import inspect
import tracemalloc
from datetime import UTC, datetime
from datetime import time as clock
from functools import partial
from typing import NamedTuple

import httpx
import pytest
from fastmcp import Client, Context, FastMCP

from unitedstats.core import cache, http, shared
from unitedstats.core.errors import (
    NotFound,
    NotPublic,
    UpstreamError,
    UpstreamUnavailable,
)
from unitedstats.core.timeouts import ToolTimeoutMiddleware
from unitedstats.hosting.settings import Settings
from unitedstats.usaspending import constants as usaspending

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
        answer = site.answer(request)
        return await answer if inspect.isawaitable(answer) else answer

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
        return result.content, shared._running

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


def hang(*_):
    raise httpx.ReadTimeout("")


def test_three_silent_attempts_end_before_the_tool_does(site):
    waits = sum(2**attempt for attempt in range(http.ATTEMPTS - 1))
    attempts = http.ATTEMPTS * (http.CONNECT_SECONDS + http.SILENCE_SECONDS)
    assert waits + attempts < Settings.tool_timeout
    fetch()
    limits = site.requests[0].extensions["timeout"]
    assert (limits["connect"], limits["read"]) == (10, 25)
    site.answer = hang
    for _ in range(http.FAILURES_TO_PAUSE):
        assert "ReadTimeout" in str(fetch()[0])
    assert "paused" in str(fetch()[0])


def test_a_site_with_real_slow_answers_gets_one_long_attempt(site):
    site.answer = hang
    with pytest.raises(UpstreamUnavailable):
        asyncio.run(http.post_json(URL, {}, usaspending.TIMEOUT))
    (request,) = site.requests
    assert request.extensions["timeout"]["read"] == usaspending.TIMEOUT
    assert usaspending.TIMEOUT < Settings.tool_timeout


@pytest.mark.parametrize("nested", [False, True])
def test_a_tool_that_runs_out_of_time_counts_against_the_site(site, nested):
    async def never(*_):
        if len(site.requests) % 2 == 0:
            # Both downloads have started: the time of the tool ends now.
            limits[-1].reschedule(0)
        await asyncio.Event().wait()

    limits = []
    site.answer = never
    server = FastMCP("slow", middleware=[ToolTimeoutMiddleware(60)])

    @server.tool
    async def read_two() -> None:
        limits.append(shared.tool_limit.get())

        # Two downloads of one call are one failure, however deep they wait.
        async def work():
            await asyncio.gather(http.get_file(URL), http.get_file(URL + "2"))

        await shared.once(("a parsed file",), work)

    @server.tool
    async def outer(ctx: Context) -> None:
        await ctx.fastmcp.call_tool("read_two", {})

    async def run():
        async with Client(server) as session:
            name = "outer" if nested else "read_two"
            return await session.call_tool(name, raise_on_error=False)

    for failures in (1, 2, 3):
        assert "did not finish" in asyncio.run(run()).content[0].text
        assert http._hosts["agency.example"].failures == failures
    assert "paused" in str(fetch()[0])


def test_a_caller_who_leaves_does_not_count_against_the_site(site):
    async def never(*_):
        await asyncio.Event().wait()

    site.answer = never

    async def run():
        call = asyncio.create_task(http.get_file(URL))
        await asyncio.sleep(0.01)
        call.cancel()
        await asyncio.gather(call, return_exceptions=True)
        await asyncio.sleep(0.01)

    asyncio.run(run())
    assert site.requests and http._hosts["agency.example"].failures == 0


def is_c(line):
    return line == b"c"


def test_the_first_lines_of_a_file_share_retries_and_pauses(site):
    site.answer = lambda request: httpx.Response(200, content=b"a\nb\nc\nd")

    async def run():
        return await asyncio.gather(*(http.get_lines(URL, is_c) for _ in range(5)))

    assert {d.content for d in asyncio.run(run())} == {b"a\nb"}
    assert len(site.requests) == 1
    # A reader of the whole file does not get the first lines of another's.
    assert fetch()[0].content == b"a\nb\nc\nd"
    site.answer = lambda request: httpx.Response(503)
    for _ in range(http.FAILURES_TO_PAUSE):
        with pytest.raises(UpstreamUnavailable, match="503"):
            asyncio.run(run())
    with pytest.raises(UpstreamUnavailable, match="paused"):
        asyncio.run(run())
    assert len(site.requests) == 2 + http.FAILURES_TO_PAUSE * http.ATTEMPTS


def test_the_first_lines_keep_to_the_limits(site, monkeypatch):
    site.answer = lambda request: httpx.Response(401)
    with pytest.raises(NotPublic):
        asyncio.run(http.get_lines(URL, is_c))
    monkeypatch.setattr(http, "MAX_BYTES", MB)
    site.answer = lambda request: httpx.Response(200, content=b"a\n" * MB)
    with pytest.raises(UpstreamError, match="over 1 MB"):
        asyncio.run(http.get_lines(URL, is_c))


def test_a_file_is_read_once_for_callers_who_overlap(site):
    async def run():
        parsed = []
        started, finish = asyncio.Event(), asyncio.Event()

        async def read():
            download = await http.get_file(URL)
            started.set()
            # Stands for parsing, which takes longer than the download.
            await finish.wait()
            parsed.append(download)
            return download.content

        first = asyncio.create_task(cache.load("file", read, 60))
        await started.wait()
        late = [asyncio.create_task(cache.load("file", read, 60)) for _ in range(3)]
        await asyncio.sleep(0)
        # The first caller leaving does not end it for the others.
        first.cancel()
        finish.set()
        results = await asyncio.gather(*late)
        return [*results, await cache.load("file", read, 60)], len(parsed)

    results, parsed = asyncio.run(run())
    assert results == [(b"data", False)] * 3 + [(b"data", True)]
    assert parsed == len(site.requests) == 1


def test_a_file_that_cannot_be_read_fails_for_all_and_is_not_kept():
    tries = []

    async def broken():
        tries.append(1)
        await asyncio.sleep(0)
        raise UpstreamError("a new layout")

    async def run():
        calls = [cache.load("file", broken, 60) for _ in range(3)]
        return await asyncio.gather(*calls, return_exceptions=True)

    assert [str(e) for e in asyncio.run(run())] == ["a new layout"] * 3
    assert len(tries) == 1
    asyncio.run(run())
    assert len(tries) == 2


def test_an_abandoned_task_does_not_remove_the_one_after_it():
    async def run():
        async def work():
            await asyncio.sleep(0.01)
            return 1

        left = asyncio.create_task(shared.once(("key",), work))
        await asyncio.sleep(0)
        left.cancel()
        await asyncio.gather(left, return_exceptions=True)
        next_one = asyncio.create_task(shared.once(("key",), work))
        for _ in range(3):
            await asyncio.sleep(0)
        assert len(shared._running) == 1
        return await next_one

    assert asyncio.run(run()) == 1


@pytest.mark.parametrize(
    "now, times, seconds",
    [
        # Kept to 8:35: the hour of release and five minutes. New York is at -5 hours
        # in winter and -4 in summer.
        ("2026-12-23T13:20", [clock(8, 30), clock(10)], 15 * 60),
        ("2026-07-22T12:20", [clock(8, 30), clock(10)], 15 * 60),
        ("2026-12-23T13:35", [clock(8, 30), clock(10)], 90 * 60),
        # A figure read between the hour and the margin may be the old one.
        ("2026-12-23T13:31", [clock(8, 30)], 4 * 60),
        ("2026-12-23T16:00", [clock(8, 30), clock(10)], 6 * 60 * 60),
        ("2026-12-24T08:00", [clock(8, 30)], 335 * 60),
        # The evening before.
        ("2026-12-23T04:00", [clock(0, 30)], 95 * 60),
        # Saturday, and no fixed hour.
        ("2026-12-26T13:20", [clock(8, 30)], 6 * 60 * 60),
        ("2026-12-23T13:20", [], 6 * 60 * 60),
    ],
)
def test_figures_are_kept_until_the_next_release(monkeypatch, now, times, seconds):
    class Now(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.fromisoformat(now).replace(tzinfo=UTC)

    monkeypatch.setattr(cache, "datetime", Now)
    assert cache.until_release(*times) == seconds


def test_keys_count_towards_the_limit():
    for n in range(20):
        cache.put(f"{n}" + "x" * MB, 1, 60)
    assert cache._total <= 10 * MB and len(cache._store) < 10


def test_downloads_side_by_side_are_few_and_in_order():
    most = running = 0

    async def one(n):
        nonlocal most, running
        running += 1
        most = max(most, running)
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        running -= 1
        return n

    async def failing():
        raise NotFound("gone")

    async def run():
        found = await shared.together([partial(one, n) for n in range(10)])
        with pytest.raises(NotFound):
            await shared.together([failing, *(partial(one, n) for n in range(10))])
        # The rest is not left running.
        await asyncio.sleep(0)
        return found, len(asyncio.all_tasks())

    assert asyncio.run(run()) == (list(range(10)), 1)
    assert most == shared.PARALLEL
