"""HTTP calls that go easy on the agencies: few retries, no repeats, and pauses."""

import asyncio
import json
import math
import time
from collections import defaultdict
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

USER_AGENT = "unitedstats-mcp (+https://github.com/laboratoriolide/unitedstats-mcp)"
ATTEMPTS = 3
# Failed calls in a row, retries aside, after which a site gets a rest.
FAILURES_TO_PAUSE = 3
PAUSE_SECONDS = 60.0
MAX_BYTES = 200 * 1024**2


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

    def answered(self) -> None:
        self.failures = 0


_hosts: defaultdict[str, _Host] = defaultdict(_Host)
# Requests on their way, by loop and content, with how many callers wait for each.
_running: dict[tuple[Any, ...], tuple[asyncio.Task[httpx.Response], list[None]]] = {}


async def _request(
    method: str, url: str, timeout: float, **kwargs: Any
) -> httpx.Response:
    """Send a request. Callers who ask for the same thing at once share one."""
    key = (asyncio.get_running_loop(), method, url, json.dumps(kwargs, sort_keys=True))
    if key not in _running:
        task = asyncio.create_task(_send(method, url, timeout, **kwargs))
        _running[key] = (task, [])
        task.add_done_callback(lambda _: _running.pop(key, None))
    task, waiting = _running[key]
    waiting.append(None)
    try:
        # One caller giving up must not end the request for the others.
        return await asyncio.shield(task)
    finally:
        waiting.pop()
        if not waiting and not task.done():
            _running.pop(key, None)
            task.cancel()


async def _send(method: str, url: str, timeout: float, **kwargs: Any) -> httpx.Response:
    name = httpx.URL(url).host
    host = _hosts[name]
    host.check(name)
    async with httpx.AsyncClient(
        timeout=timeout, headers={"User-Agent": USER_AGENT}, follow_redirects=True
    ) as client:
        for attempt in range(ATTEMPTS):
            last = attempt == ATTEMPTS - 1
            try:
                response = await _read(client.stream(method, url, **kwargs), url)
            except httpx.TransportError as exc:
                if last:
                    host.failed()
                    raise UpstreamUnavailable(f"Could not reach {url}: {exc}") from exc
            else:
                # 429 means the allowance is spent: retrying would not help.
                if response.status_code < 500 or last:
                    break
            await asyncio.sleep(2**attempt)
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


async def _read(
    stream: AbstractAsyncContextManager[httpx.Response], url: str
) -> httpx.Response:
    """The whole answer, unless it is too large to hold in memory."""
    async with stream as response:
        chunks, size = [], 0
        async for chunk in response.aiter_bytes():
            size += len(chunk)
            if size > MAX_BYTES:
                raise UpstreamError(
                    f"{url} is over {MAX_BYTES // 1024**2} MB, the most this server "
                    "downloads."
                )
            chunks.append(chunk)
        # The body is already unpacked, so these no longer describe it.
        headers = [
            (k, v)
            for k, v in response.headers.multi_items()
            if k not in ("content-encoding", "content-length", "transfer-encoding")
        ]
        return httpx.Response(
            response.status_code, headers=headers, content=b"".join(chunks)
        )


async def post_json(
    url: str, body: dict[str, Any], timeout: float = 30.0
) -> dict[str, Any]:
    response = await _request("POST", url, timeout, json=body)
    try:
        return response.json()
    except ValueError as exc:
        raise UpstreamError(f"{url} did not answer with JSON.") from exc


async def get_json(url: str, params: dict[str, str]) -> dict[str, Any]:
    """`params` can hold a key: errors name `url` only."""
    response = await _request("GET", url, 120.0, params=params)
    try:
        return response.json()
    except ValueError as exc:
        raise UpstreamError(f"{url} did not answer with JSON.") from exc


async def get_file(url: str, page: bool = False) -> Download:
    """Download a published file. A web page in its place is an error, unless `page`.

    Agencies answer some refusals with HTTP 200 and an HTML page, so the status
    alone does not show that the file arrived.
    """
    response = await _request("GET", url, 120.0)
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
    response = await _request("GET", url, 60.0)
    return Download(response.content, datetime.now(UTC))


def _http_date(text: str | None) -> datetime | None:
    try:
        return parsedate_to_datetime(text).astimezone(UTC) if text else None
    except ValueError:
        return None
