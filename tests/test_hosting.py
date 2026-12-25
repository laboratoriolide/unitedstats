"""The HTTP server: who gets in, how often, and what happens to a stuck request."""

import asyncio
import logging

import httpx
import pytest
from fastmcp import Client, FastMCP

from unitedstats.core.timeouts import ToolTimeoutMiddleware
from unitedstats.hosting import limits
from unitedstats.hosting.app import NoArguments, build
from unitedstats.hosting.limits import RateLimit, caller
from unitedstats.hosting.settings import Settings, read
from unitedstats.server import mcp

HEADERS = {"Accept": "application/json, text/event-stream"}
CALL = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "tools/call",
    "params": {"name": "plan_query", "arguments": {"question": "unemployment rate"}},
}


def serve(settings, requests, server=mcp):
    """Send each (method, path, options) in turn to a running app."""

    async def run():
        app = build(server, settings)
        # The inner app starts the MCP session manager.
        async with app.app.router.lifespan_context(app.app):
            transport = httpx.ASGITransport(app, client=("203.0.113.5", 1))
            async with httpx.AsyncClient(
                transport=transport, base_url="http://stats.example", headers=HEADERS
            ) as client:
                return [await client.request(m, p, **kw) for m, p, kw in requests]

    return asyncio.run(run())


def post(**options):
    return ("POST", "/mcp", {"json": CALL, **options})


def test_answers_a_call_without_a_session():
    (answer,) = serve(Settings(), [post()])
    assert answer.status_code == 200
    assert "bls_get" in answer.text


def test_health_needs_no_token():
    (answer,) = serve(Settings(auth_token="secret"), [("GET", "/health", {})])
    assert answer.json()["status"] == "ok"


def test_token():
    def bearer(token):
        return post(headers={"Authorization": token})

    answers = serve(
        Settings(auth_token="secret"),
        [
            post(),
            bearer("Bearer wrong"),
            bearer("Bearer é".encode()),
            bearer("bearer secret"),
        ],
    )
    assert [a.status_code for a in answers] == [401, 401, 401, 200]


def test_rate_limit_counts_wrong_tokens_but_not_health_checks():
    health = ("GET", "/health", {})
    answers = serve(
        Settings(auth_token="secret", rate_limit=2),
        [health, health, health, post(), post(), post(), health],
    )
    assert [a.status_code for a in answers] == [200, 200, 200, 401, 401, 429, 200]
    assert 1 <= int(answers[5].headers["retry-after"]) <= 60


def test_rate_limit_applies_with_a_trailing_slash():
    slash = ("POST", "/mcp/", {"json": CALL})
    answers = serve(Settings(rate_limit=1), [post(), slash])
    assert answers[1].status_code == 429


def test_only_listed_websites_may_call():
    def origin(url):
        return post(headers={"Origin": url})

    good, bad = "https://lide.example", "https://other.example"
    listed = Settings(allowed_origins=(good,))
    answers = serve(listed, [origin(good), origin(bad)])
    assert [a.status_code for a in answers] == [200, 403]
    assert answers[0].headers["access-control-allow-origin"] == good
    assert serve(Settings(), [origin(good)])[0].status_code == 403


def test_browser_preflight_needs_no_token():
    settings = Settings(auth_token="secret", allowed_origins=("https://lide.example",))
    headers = {
        "Origin": "https://lide.example",
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "authorization,content-type",
    }
    (answer,) = serve(settings, [("OPTIONS", "/mcp", {"headers": headers})])
    assert answer.status_code == 200
    assert "authorization" in answer.headers["access-control-allow-headers"]


def test_large_body_is_refused():
    big = ("POST", "/mcp", {"content": b"x" * (limits.MAX_BODY_BYTES + 1)})
    assert serve(Settings(), [big])[0].status_code == 413


def scope(forwarded=None, peer="10.0.0.1"):
    headers = [(b"x-forwarded-for", f.encode()) for f in forwarded or []]
    return {"type": "http", "headers": headers, "client": (peer, 1)}


@pytest.mark.parametrize(
    "forwarded, hops, expected",
    [
        (["203.0.113.5"], 0, "10.0.0.1"),
        (["203.0.113.5"], 1, "203.0.113.5"),
        (["203.0.113.5:4711"], 1, "203.0.113.5"),
        (["::ffff:203.0.113.5"], 1, "203.0.113.5"),
        # What the caller wrote itself is on the left, or on a line of its own.
        (["6.6.6.6, 203.0.113.5"], 1, "203.0.113.5"),
        (["6.6.6.6", "203.0.113.5"], 1, "203.0.113.5"),
        (["203.0.113.5, 10.0.0.9"], 2, "203.0.113.5"),
        (["2001:db8:1:2::1"], 1, "2001:db8:1:2::/64"),
        (["[2001:db8:1:2::9]:443"], 1, "2001:db8:1:2::/64"),
        # Not an address, or fewer entries than proxies: the peer.
        (["unknown"], 1, "10.0.0.1"),
        (["203.0.113.5"], 2, "10.0.0.1"),
        ([], 1, "10.0.0.1"),
    ],
)
def test_caller(forwarded, hops, expected):
    assert caller(scope(forwarded), hops) == expected


def test_rate_limit_window(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(limits.time, "monotonic", lambda: now[0])
    rate = RateLimit(2)
    assert [rate.wait("a"), rate.wait("a"), rate.wait("b")] == [0, 0, 0]
    now[0] += 20
    assert rate.wait("a") == 40
    now[0] += 40
    assert rate.wait("a") == 0
    # Callers who have gone are forgotten.
    assert set(rate._hits) == {"a"}
    assert [RateLimit(0).wait("a") for _ in range(500)] == [0] * 500


def test_a_stalled_body_holds_no_slot(monkeypatch):
    monkeypatch.setattr(limits, "BODY_SECONDS", 0.05)
    sent = []

    async def run():
        async def receive():
            await asyncio.sleep(10)

        async def send(message):
            sent.append(message)

        app = limits.LimitsMiddleware(None, Settings(max_concurrent=1), "/mcp")
        await app({**scope(), "path": "/mcp"}, receive, send)
        return app.slots.locked()

    assert asyncio.run(run()) is False
    assert sent[0]["status"] == 408


def test_a_full_server_refuses_then_recovers(monkeypatch):
    monkeypatch.setattr(limits, "QUEUE_SECONDS", 0.05)

    async def run():
        release = asyncio.Event()

        async def slow(scope, receive, send):
            await release.wait()
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b""})

        app = limits.LimitsMiddleware(slow, Settings(max_concurrent=1), "/mcp")
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://stats.example"
        ) as client:
            first = asyncio.create_task(client.post("/mcp"))
            await asyncio.sleep(0.01)
            refused = await client.post("/mcp")
            release.set()
            return (await first), refused, (await client.post("/mcp"))

    assert [r.status_code for r in asyncio.run(run())] == [200, 503, 200]


def test_one_caller_cannot_hold_every_slot():
    async def run(most):
        release = asyncio.Event()

        async def slow(scope, receive, send):
            await release.wait()
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b""})

        settings = Settings(max_concurrent=4, max_per_caller=most)
        app = limits.LimitsMiddleware(slow, settings, "/mcp")

        def client(address):
            return httpx.AsyncClient(
                transport=httpx.ASGITransport(app, client=(address, 1)),
                base_url="http://stats.example",
            )

        async with client("203.0.113.5") as greedy, client("203.0.113.6") as other:
            calls = [asyncio.create_task(greedy.post("/mcp")) for _ in range(3)]
            await asyncio.sleep(0.01)
            calls.append(asyncio.create_task(other.post("/mcp")))
            await asyncio.sleep(0.01)
            release.set()
            answers = await asyncio.gather(*calls)
            # A caller whose requests are done may call again, and is forgotten.
            answers.append(await greedy.post("/mcp"))
            return [a.status_code for a in answers], app.running

    assert asyncio.run(run(2)) == ([200, 200, 429, 200, 200], {})
    assert asyncio.run(run(0)) == ([200] * 5, {})


def test_a_stuck_request_loses_its_slot(monkeypatch):
    monkeypatch.setattr(limits, "MARGIN_SECONDS", 0.05)

    async def run():
        async def stuck(scope, receive, send):
            await asyncio.sleep(10)

        settings = Settings(tool_timeout=0)
        app = limits.LimitsMiddleware(stuck, settings, "/mcp")
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://stats.example"
        ) as client:
            return await client.post("/mcp")

    assert asyncio.run(run()).status_code == 504


def test_slow_tool_ends_with_an_error():
    server = FastMCP("slow", middleware=[ToolTimeoutMiddleware(0.05)])

    @server.tool
    async def wait_long() -> str:
        await asyncio.sleep(10)
        return "done"

    @server.tool
    async def own_timeout() -> str:
        raise TimeoutError("the tool's own")

    async def run():
        async with Client(server) as session:
            return [
                await session.call_tool(name, raise_on_error=False)
                for name in ("wait_long", "own_timeout")
            ]

    slow, own = asyncio.run(run())
    assert slow.is_error and "wait_long did not finish" in slow.content[0].text
    assert own.is_error and "did not finish" not in own.content[0].text


def test_logs_leave_out_what_was_asked(caplog):
    logger = logging.getLogger("fastmcp.server.server")
    keep = NoArguments()
    logger.addFilter(keep)
    logger.addHandler(caplog.handler)
    call = {"name": "bls_get_series", "arguments": {"series_ids": ["my secret!"]}}
    body = {**CALL, "params": {"name": "call_tool", "arguments": call}}
    try:
        (answer,) = serve(Settings(), [("POST", "/mcp", {"json": body})])
    finally:
        logger.removeFilter(keep)
        logger.removeHandler(caplog.handler)
    assert "SECRET" in answer.text.upper()
    assert "bls_get_series" in caplog.text
    assert "SECRET" not in caplog.text.upper()


def test_settings_defaults_are_local():
    assert read({}) == Settings()


def test_settings_from_the_environment():
    chosen = read(
        {
            "UNITEDSTATS_TRANSPORT": "HTTP",
            "UNITEDSTATS_HOST": "0.0.0.0",
            "UNITEDSTATS_PORT": "9000",
            "UNITEDSTATS_AUTH_TOKEN": "secret",
            "UNITEDSTATS_REQUIRE_AUTH": "1",
            "UNITEDSTATS_RATE_LIMIT": "0",
            "UNITEDSTATS_MAX_PER_CALLER": "0",
            "UNITEDSTATS_PROXY_HOPS": "1",
            "UNITEDSTATS_ALLOWED_ORIGINS": "https://a.example/, https://b.example",
        }
    )
    assert chosen == Settings(
        transport="http",
        host="0.0.0.0",
        port=9000,
        auth_token="secret",
        rate_limit=0,
        max_per_caller=0,
        proxy_hops=1,
        allowed_origins=("https://a.example", "https://b.example"),
    )


@pytest.mark.parametrize(
    "env, reason",
    [
        ({"UNITEDSTATS_TRANSPORT": "htpp"}, "not stdio or http"),
        ({"UNITEDSTATS_PORT": "80a"}, "not a whole number"),
        ({"UNITEDSTATS_RATE_LIMIT": "-1"}, "not a whole number"),
        ({"UNITEDSTATS_REQUIRE_AUTH": "required"}, "not 1 or 0"),
        (
            {"UNITEDSTATS_TRANSPORT": "http", "UNITEDSTATS_REQUIRE_AUTH": "1"},
            "AUTH_TOKEN is empty",
        ),
    ],
)
def test_wrong_settings_stop_the_server(env, reason):
    with pytest.raises(ValueError, match=reason):
        read(env)
