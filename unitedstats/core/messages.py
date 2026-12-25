"""Errors that tell the model what to change, in one line.

Without this, a wrong argument comes back as the validation library's own report, and a
misspelled tool name only as unknown.
"""

import difflib
import re
from collections.abc import Iterable, Sequence
from typing import Any

from fastmcp.exceptions import ToolError
from fastmcp.exceptions import ValidationError as WrongArguments
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from pydantic import ValidationError

from unitedstats.core import arguments
from unitedstats.core.errors import InvalidInput

# Text a caller sent is repeated only up to this length.
MAX_SHOWN = 80


def _short(value: Any) -> str:
    text = repr(value)
    return text if len(text) <= MAX_SHOWN else text[: MAX_SHOWN - 3] + "..."


def _describe(problem: Any) -> str:
    where = ".".join(str(part) for part in problem["loc"])
    kind = problem["type"]
    if kind in ("missing", "missing_argument"):
        return f"{where} is missing"
    if kind in ("unexpected_keyword_argument", "extra_forbidden"):
        return f"there is no argument {where}"
    text = problem["msg"].removeprefix("Input ").partition(", unable to")[0]
    return f"{where} {text}, not {_short(problem['input'])}"


def _plain(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name[:200].lower()).strip("_")


def find_name(asked: str, names: Iterable[str]) -> str | None:
    """The tool meant. Clients add prefixes, as in 'unitedstats.bls_get_series'."""
    plain = _plain(asked)
    for name in names:
        if plain == name or re.fullmatch(rf"(mcp_)?unitedstats_{name}", plain):
            return name
    return None


class ClearErrorsMiddleware(Middleware):
    """`names` are the tools that call_tool can run."""

    def __init__(self, names: Sequence[str]) -> None:
        self.names = list(names)

    def _find(self, asked: str) -> str:
        if found := find_name(asked, self.names):
            return found
        # A name that is only close could be another tool, so it is not run.
        close = difflib.get_close_matches(_plain(asked), self.names, n=3, cutoff=0.7)
        hint = f"Did you mean {', '.join(close)}?" if close else "Try search_tools."
        raise ToolError(f"There is no tool {_short(asked)}. {hint}")

    async def on_call_tool(
        self, context: MiddlewareContext[Any], call_next: CallNext[Any, Any]
    ) -> Any:
        message = context.message
        name = message.name
        sent = message.arguments or {}
        try:
            arguments.check(sent)
        except InvalidInput as exc:
            raise ToolError(str(exc)) from None
        if name == "call_tool" and isinstance(sent.get("name"), str):
            if sent["name"] in ("call_tool", "search_tools"):
                raise ToolError(f"Call {sent['name']} directly, not with call_tool.")
            sent = {**sent, "name": self._find(sent["name"])}
            message = message.model_copy(update={"arguments": sent})
            context = context.copy(message=message)
        try:
            return await call_next(context)
        except WrongArguments as exc:
            if not isinstance(exc.__cause__, ValidationError):
                raise
            problems = [_describe(p) for p in exc.__cause__.errors(include_url=False)]
            raise ToolError(
                f"{name}: {'; '.join(problems)}. {await self._arguments(context, name)}"
            ) from None

    async def _arguments(self, context: MiddlewareContext[Any], name: str) -> str:
        assert context.fastmcp_context is not None
        tool = await context.fastmcp_context.fastmcp.get_tool(name)
        if tool is None:
            return ""
        required = tool.parameters.get("required", [])
        takes = [
            f"{argument} (required)" if argument in required else argument
            for argument in tool.parameters.get("properties", {})
        ]
        return f"It takes: {', '.join(takes)}."
