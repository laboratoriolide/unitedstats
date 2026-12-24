import asyncio
from typing import Any

from fastmcp import Context
from fastmcp.tools import tool

from unitedstats.core.errors import InvalidInput
from unitedstats.export import files, workbook
from unitedstats.export.schemas import ExportResult, Sheet


@tool(
    annotations={"readOnlyHint": False, "destructiveHint": False, "openWorldHint": True}
)
async def export_excel(
    tool_name: str, arguments: dict[str, Any], ctx: Context
) -> ExportResult:
    """Save the result of a data tool as an Excel workbook (.xlsx, spreadsheet).

    Pass the name of the data tool and the arguments you called it with. The data has
    one row per figure, and a Source sheet holds units, citations and warnings. It also
    works for a result too large to show here. On a web server the answer is a download
    link that lasts one hour, and anyone who has the link can open it.
    """
    files.check()
    # Through call_tool, so that names and arguments get the usual clear errors.
    result = await ctx.fastmcp.call_tool(
        "call_tool", {"name": tool_name, "arguments": arguments}
    )
    data = result.structured_content or {}
    if "provenance" not in data or not (sheets := workbook.tables(data)):
        raise InvalidInput(f"{tool_name} returned no table to export.")
    content = await asyncio.to_thread(workbook.build, data, tool_name, arguments)
    return ExportResult(
        **files.deliver(content, files.file_name(tool_name)),
        sheets=[Sheet(name=name, rows=len(rows)) for name, rows in sheets.items()],
        citations=workbook.citations(data),
        warnings=data.get("warnings", []),
    )
