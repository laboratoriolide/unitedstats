"""Who may call the server, how often, and how many at once.

Trimmed from the security layer of MapleStats.
"""

import asyncio
import hmac
import ipaddress
import logging
import math
import time
from collections import Counter, deque

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from unitedstats.hosting.settings import Settings

WINDOW_SECONDS = 60.0
# A tool call is a few KB.
MAX_BODY_BYTES = 64 * 1024
# A body still incomplete after this is stalled, not slow.
BODY_SECONDS = 10.0
# How long a request waits for a free slot.
QUEUE_SECONDS = 10.0
# Time a request gets beyond the tool timeout, to send its answer.
MARGIN_SECONDS = 10.0

logger = logging.getLogger(__name__)


def _address(text: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    """The address in '1.2.3.4', '1.2.3.4:5678', '::1' or '[::1]:5678'."""
    text = text.strip()
    if text.startswith("["):
        text = text[1:].partition("]")[0]
    elif text.count(":") == 1:
        text = text.partition(":")[0]
    try:
        return ipaddress.ip_address(text.partition("%")[0])
    except ValueError:
        return None


def caller(scope: Scope, proxy_hops: int) -> str:
    """The caller's address, which the rate limit counts by.

    Each proxy adds the address it was called from at the end of X-Forwarded-For, so
    the caller is `proxy_hops` places from the end. The caller can write anything
    before that, so nothing before that is read.
    """
    found = None
    if proxy_hops:
        forwarded = ",".join(Headers(scope=scope).getlist("x-forwarded-for"))
        entries = [entry for entry in forwarded.split(",") if entry.strip()]
        if len(entries) >= proxy_hops:
            found = _address(entries[-proxy_hops])
    if found is None:
        peer = scope.get("client")
        if not peer:
            return "unknown"
        found = _address(peer[0])
        if found is None:
            return str(peer[0])
    if isinstance(found, ipaddress.IPv6Address):
        if found.ipv4_mapped:
            return str(found.ipv4_mapped)
        # One home or office usually holds a whole /64.
        return str(ipaddress.ip_network((found, 64), strict=False))
    return str(found)


class RateLimit:
    """At most `limit` requests per caller in any 60 seconds."""

    def __init__(self, limit: int) -> None:
        self.limit = limit
        self._hits: dict[str, deque[float]] = {}
        self._swept = time.monotonic()

    def wait(self, key: str) -> int:
        """Count a request. Seconds to wait if it is over the limit, else 0."""
        if not self.limit:
            return 0
        now = time.monotonic()
        if now - self._swept >= WINDOW_SECONDS:
            self._swept = now
            self._hits = {
                k: hits
                for k, hits in self._hits.items()
                if now - hits[-1] < WINDOW_SECONDS
            }
        hits = self._hits.setdefault(key, deque())
        while hits and now - hits[0] >= WINDOW_SECONDS:
            hits.popleft()
        if len(hits) >= self.limit:
            return max(1, math.ceil(WINDOW_SECONDS - (now - hits[0])))
        hits.append(now)
        return 0


class _BodyTooLarge(Exception):
    pass


class _CallerLeft(Exception):
    pass


async def _read_body(receive: Receive) -> bytes:
    body = b""
    async with asyncio.timeout(BODY_SECONDS):
        while True:
            message = await receive()
            if message["type"] != "http.request":
                raise _CallerLeft
            body += message.get("body", b"")
            if len(body) > MAX_BODY_BYTES:
                raise _BodyTooLarge
            if not message.get("more_body", False):
                return body


class LimitsMiddleware:
    """Checks each request to `path`; other paths, such as /health, pass."""

    def __init__(self, app: ASGIApp, settings: Settings, path: str) -> None:
        self.app = app
        self.settings = settings
        self.path = path
        self.rate = RateLimit(settings.rate_limit)
        self.slots = asyncio.Semaphore(settings.max_concurrent)
        # Requests of each caller that run or wait for a slot.
        self.running: Counter[str] = Counter()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"].rstrip("/") != self.path:
            await self.app(scope, receive, send)
            return

        async def refuse(status: int, error: str, **headers: str) -> None:
            names = {k.replace("_", "-"): v for k, v in headers.items()}
            response = JSONResponse({"error": error}, status, headers=names)
            await response(scope, receive, send)

        # Before the token check, so that guessing tokens is limited too.
        who = caller(scope, self.settings.proxy_hops)
        wait = self.rate.wait(who)
        if wait:
            await refuse(429, "Too many requests; try later.", retry_after=str(wait))
            return
        if not self._authorized(scope):
            await refuse(401, "A valid token is required.", www_authenticate="Bearer")
            return
        # The body is read before a slot is taken, so a stalled caller holds none.
        try:
            body = await _read_body(receive)
        except _CallerLeft:
            return
        except _BodyTooLarge:
            await refuse(413, "The request is too large.", connection="close")
            return
        except TimeoutError:
            await refuse(408, "The request did not arrive in time.", connection="close")
            return
        most = self.settings.max_per_caller
        if most and self.running[who] >= most:
            error = f"At most {most} requests at a time; wait for one to finish."
            await refuse(429, error, retry_after="5")
            return
        self.running[who] += 1
        try:
            try:
                async with asyncio.timeout(QUEUE_SECONDS):
                    await self.slots.acquire()
            except TimeoutError:
                await refuse(503, "The server is busy; try again.", retry_after="5")
                return
            try:
                await self._run(scope, _replay(body, receive), send)
            finally:
                self.slots.release()
        finally:
            self.running[who] -= 1
            if not self.running[who]:
                del self.running[who]

    def _authorized(self, scope: Scope) -> bool:
        if not self.settings.auth_token:
            return True
        header = Headers(scope=scope).get("authorization", "")
        scheme, _, token = header.partition(" ")
        return scheme.lower() == "bearer" and hmac.compare_digest(
            token.strip().encode("latin-1"), self.settings.auth_token.encode()
        )

    async def _run(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Run the request, but never hold its slot for good.

        The tool timeout ends a slow tool. This also ends a caller that stops reading.
        """
        started = False

        async def watched(message: Message) -> None:
            nonlocal started
            started = started or message["type"] == "http.response.start"
            await send(message)

        limit = asyncio.timeout(self.settings.tool_timeout + MARGIN_SECONDS)
        try:
            async with limit:
                await self.app(scope, receive, watched)
        except TimeoutError:
            if not limit.expired():
                raise
            logger.warning("A request held a slot for too long and was stopped.")
            if not started:
                response = JSONResponse({"error": "The request took too long."}, 504)
                await response(scope, receive, send)


def _replay(body: bytes, receive: Receive) -> Receive:
    """A `receive` that gives the body already read, then waits for the caller."""
    given = False

    async def replayed() -> Message:
        nonlocal given
        if given:
            return await receive()
        given = True
        return {"type": "http.request", "body": body, "more_body": False}

    return replayed
