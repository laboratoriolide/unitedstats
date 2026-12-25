"""A time limit for every tool call."""

import asyncio
from typing import Any

from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext

from unitedstats.core.shared import tool_limit


class ToolTimeoutMiddleware(Middleware):
    """Ends a call that runs too long, with an error the client can read.

    Retries can add up to minutes when an agency's site hangs, and some clients drop
    the whole connection before that.
    """

    def __init__(self, seconds: float) -> None:
        self.seconds = seconds

    async def on_call_tool(
        self, context: MiddlewareContext[Any], call_next: CallNext[Any, Any]
    ) -> Any:
        if tool_limit.get() is not None:
            # A tool that call_tool runs is already under the limit of that call.
            return await call_next(context)
        name = context.message.name
        if name == "call_tool":
            name = (context.message.arguments or {}).get("name", name)
        limit = asyncio.timeout(self.seconds)
        # Tells the download that this cuts short why it was cancelled.
        token = tool_limit.set(limit)
        try:
            async with limit:
                return await call_next(context)
        except TimeoutError:
            # A TimeoutError of the tool's own is not this limit.
            if not limit.expired():
                raise
            raise ToolError(
                f"{name} did not finish within {self.seconds:g} seconds. The agency's "
                "site may be slow. Try again, or ask for less data."
            ) from None
        finally:
            tool_limit.reset(token)
