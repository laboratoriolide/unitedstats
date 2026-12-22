"""JSON POST with a few retries on transient failures."""

import asyncio
from typing import Any

import httpx

from unitedstats.core.errors import UpstreamError, UpstreamUnavailable

USER_AGENT = "unitedstats-mcp (+https://github.com/laboratoriolide/unitedstats-mcp)"
ATTEMPTS = 3


async def post_json(url: str, body: dict[str, Any]) -> dict[str, Any]:
    async with httpx.AsyncClient(
        timeout=30.0, headers={"User-Agent": USER_AGENT}
    ) as client:
        for attempt in range(ATTEMPTS):
            last = attempt == ATTEMPTS - 1
            try:
                response = await client.post(url, json=body)
            except httpx.TransportError as exc:
                if last:
                    raise UpstreamUnavailable(f"Could not reach {url}: {exc}") from exc
            else:
                # 429 means the allowance is spent: retrying would not help.
                if response.status_code < 500 or last:
                    break
            await asyncio.sleep(2**attempt)
    if response.status_code == 429 or response.status_code >= 500:
        raise UpstreamUnavailable(f"{url} answered HTTP {response.status_code}.")
    if response.status_code != 200:
        raise UpstreamError(f"{url} answered HTTP {response.status_code}.")
    try:
        return response.json()
    except ValueError as exc:
        raise UpstreamError(f"{url} did not answer with JSON.") from exc
