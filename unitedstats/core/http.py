"""HTTP calls that go easy on the agencies: few retries, no repeats, and pauses."""

import asyncio
import json
import math
import time
from collections import defaultdict
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any, NamedTuple

import httpx

from unitedstats.core.errors import (
    NotFound,
    NotPublic,
    UpstreamError,
    UpstreamUnavailable,
)
from unitedstats.core.shared import once, spent_limit

USER_AGENT = "unitedstats-mcp (+https://github.com/laboratoriolide/unitedstats-mcp)"
ATTEMPTS = 3
# How long to wait for a connection, and then for each part of the answer. A large file
# may take longer in all. Three silent attempts, with the pauses between them, take 108
# seconds: they must end before the tool does (120), or no failure is ever noticed.
CONNECT_SECONDS = 10.0
SILENCE_SECONDS = 25.0
# Failed calls in a row, retries aside, after which a site gets a rest.
FAILURES_TO_PAUSE = 3
PAUSE_SECONDS = 60.0
MAX_BYTES = 200 * 1024**2


# Whether a line is past the part of a file that is wanted.
type PastEnd = Callable[[bytes], bool]


class Download(NamedTuple):
    content: bytes
    retrieved_at: datetime
    # When the publisher last changed the file, if its server says so.
    last_modified: datetime | None = None


class _Host:
    """Whether an agency's site is answering."""

    def __init__(self) -> None:
        self.failures = 0
        self.paused_until = 0.0
        self.last_limit: asyncio.Timeout | None = None

    def check(self, name: str) -> None:
        wait = self.paused_until - time.monotonic()
        if wait > 0:
            raise UpstreamUnavailable(
                f"{name} failed {self.failures} times in a row, so calls to it are "
                f"paused. Try again in {math.ceil(wait)} seconds."
            )

    def failed(self) -> None:
        self.failures += 1
        if self.failures >= FAILURES_TO_PAUSE:
            self.paused_until = time.monotonic() + PAUSE_SECONDS

    def outlasted(self, limit: asyncio.Timeout) -> None:
        """A tool ran out of time here. Its downloads at once count as one failure."""
        if limit is not self.last_limit:
            self.last_limit = limit
            self.failed()

    def answered(self) -> None:
        self.failures = 0


_hosts: defaultdict[str, _Host] = defaultdict(_Host)


async def _request(
    method: str,
    url: str,
    timeout: float | None = None,
    past_end: PastEnd | None = None,
    **kwargs: Any,
) -> httpx.Response:
    """Send a request. Callers who ask for the same thing at once share one."""
    key = ("http", method, url, past_end, json.dumps(kwargs, sort_keys=True))
    return await once(key, lambda: _send(method, url, timeout, past_end, **kwargs))


async def _send(
    method: str,
    url: str,
    timeout: float | None,
    past_end: PastEnd | None,
    **kwargs: Any,
) -> httpx.Response:
    name = httpx.URL(url).host
    host = _hosts[name]
    host.check(name)
    try:
        response = await _attempt(method, url, timeout, past_end, **kwargs)
    except httpx.TransportError as exc:
        host.failed()
        # A timeout has no text of its own.
        why = str(exc) or type(exc).__name__
        raise UpstreamUnavailable(f"Could not reach {url}: {why}") from exc
    except asyncio.CancelledError as exc:
        # Callers who left say nothing about the site.
        if limit := spent_limit(exc):
            host.outlasted(limit)
        raise
    if response.status_code >= 500:
        host.failed()
    else:
        host.answered()
    if response.status_code == 429 or response.status_code >= 500:
        raise UpstreamUnavailable(f"{url} answered HTTP {response.status_code}.")
    if response.status_code == 404:
        raise NotFound(f"{url} does not exist (HTTP 404).")
    if response.status_code == 401:
        raise NotPublic(f"{url} is not open to the public (HTTP 401).")
    if response.status_code != 200:
        raise UpstreamError(f"{url} answered HTTP {response.status_code}.")
    return response


async def _attempt(
    method: str,
    url: str,
    timeout: float | None,
    past_end: PastEnd | None,
    **kwargs: Any,
) -> httpx.Response:
    """The answer, after a few tries. With its own `timeout`, a site gets one."""
    attempts = 1 if timeout else ATTEMPTS
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(timeout or SILENCE_SECONDS, connect=CONNECT_SECONDS),
        headers={"User-Agent": USER_AGENT},
        follow_redirects=True,
    ) as client:
        for attempt in range(attempts):
            last = attempt == attempts - 1
            try:
                stream = client.stream(method, url, **kwargs)
                response = await _read(stream, url, past_end)
            except httpx.TransportError:
                if last:
                    raise
            else:
                # 429 means the allowance is spent: retrying would not help.
                if response.status_code < 500 or last:
                    break
            await asyncio.sleep(2**attempt)
    return response


async def _read(
    stream: AbstractAsyncContextManager[httpx.Response],
    url: str,
    past_end: PastEnd | None,
) -> httpx.Response:
    """The whole answer, or its lines before the first that `past_end` accepts."""
    async with stream as response:
        chunks = _chunks(response, url)
        if past_end and response.status_code == 200:
            content = await _first_lines(chunks, past_end)
        else:
            content = b"".join([chunk async for chunk in chunks])
        # The body is already unpacked, so these no longer describe it.
        headers = [
            (k, v)
            for k, v in response.headers.multi_items()
            if k not in ("content-encoding", "content-length", "transfer-encoding")
        ]
        return httpx.Response(response.status_code, headers=headers, content=content)


async def _chunks(response: httpx.Response, url: str) -> AsyncIterator[bytes]:
    """The answer in parts, unless it is too large to hold in memory."""
    size = 0
    async for chunk in response.aiter_bytes():
        size += len(chunk)
        if size > MAX_BYTES:
            raise UpstreamError(
                f"{url} is over {MAX_BYTES // 1024**2} MB, the most this server "
                "downloads."
            )
        yield chunk


async def _first_lines(chunks: AsyncIterator[bytes], past_end: PastEnd) -> bytes:
    kept: list[bytes] = []
    rest = b""
    async for chunk in chunks:
        *lines, rest = (rest + chunk).split(b"\n")
        for line in lines:
            if past_end(line):
                return b"\n".join(kept)
            kept.append(line)
    if rest and not past_end(rest):
        kept.append(rest)
    return b"\n".join(kept)


async def post_json(
    url: str, body: dict[str, Any], timeout: float | None = None
) -> dict[str, Any]:
    """`timeout` is for a site whose slow answers are real: it gets one long try."""
    response = await _request("POST", url, timeout, json=body)
    try:
        return response.json()
    except ValueError as exc:
        raise UpstreamError(f"{url} did not answer with JSON.") from exc


async def get_json(url: str, params: dict[str, str]) -> dict[str, Any]:
    """`params` can hold a key: errors name `url` only."""
    response = await _request("GET", url, params=params)
    try:
        return response.json()
    except ValueError as exc:
        raise UpstreamError(f"{url} did not answer with JSON.") from exc


async def get_file(url: str, page: bool = False) -> Download:
    """Download a published file. A web page in its place is an error, unless `page`.

    Agencies answer some refusals with HTTP 200 and an HTML page, so the status
    alone does not show that the file arrived.
    """
    return _download(await _request("GET", url), url, page)


async def get_lines(url: str, past_end: PastEnd) -> Download:
    """The lines of a file before the first that `past_end` accepts.

    The rest is not downloaded. Give the same function each time, so that callers who
    ask at once can share the request.
    """
    return _download(await _request("GET", url, past_end=past_end), url)


def _download(response: httpx.Response, url: str, page: bool = False) -> Download:
    content = response.content
    if not content:
        raise UpstreamError(f"{url} answered with an empty file.")
    start = content[:200].lstrip(b"\xef\xbb\xbf \r\n\t").lower()
    if not page and start.startswith((b"<!doctype html", b"<html")):
        raise UpstreamError(f"{url} answered with a web page instead of the file.")
    return Download(
        content, datetime.now(UTC), _http_date(response.headers.get("last-modified"))
    )


async def get_page(url: str) -> Download:
    """Get a web page that holds data. The caller checks that the data is there."""
    response = await _request("GET", url)
    return Download(response.content, datetime.now(UTC))


def _http_date(text: str | None) -> datetime | None:
    try:
        return parsedate_to_datetime(text).astimezone(UTC) if text else None
    except ValueError:
        return None
