"""A limit on the size of an answer, so that one call cannot fill the conversation."""

from contextvars import ContextVar
from typing import Any

from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext

# Set while a tool runs. A tool called by another one returns everything.
_inside: ContextVar[bool] = ContextVar("inside", default=False)


def _largest_list(data: dict[str, Any]) -> str:
    lists = {key: len(str(v)) for key, v in data.items() if isinstance(v, list)}
    if not lists:
        return ""
    name = max(lists, key=lists.__getitem__)
    return f" Most of it is {name}, with {len(data[name])} entries."


class SizeLimitMiddleware(Middleware):
    """Refuses an answer that is too large.

    It never cuts one: a total or a ranking made from part of the rows would be wrong,
    and nothing would show it.
    """

    def __init__(self, max_kb: int, can_export: bool) -> None:
        self.max_kb = max_kb
        self.can_export = can_export

    async def on_call_tool(
        self, context: MiddlewareContext[Any], call_next: CallNext[Any, Any]
    ) -> Any:
        if _inside.get():
            return await call_next(context)
        mark = _inside.set(True)
        try:
            result = await call_next(context)
        finally:
            _inside.reset(mark)
        texts = [getattr(block, "text", "") for block in result.content]
        size = sum(len(text.encode()) for text in texts)
        if size <= self.max_kb * 1024:
            return result
        name = context.message.name
        if name == "call_tool":
            name = (context.message.arguments or {}).get("name", name)
        other = (
            " Or call export_excel with the same arguments, which puts all of it in a "
            "file."
            if self.can_export
            else ""
        )
        raise ToolError(
            f"{name} returned {size / 1024:,.0f} KB, and the limit is {self.max_kb} "
            f"KB.{_largest_list(result.structured_content or {})} Ask for fewer "
            f"series, places or periods.{other}"
        )
