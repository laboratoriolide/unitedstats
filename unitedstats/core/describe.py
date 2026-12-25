"""How search_tools prints a tool: everything a caller needs for a valid first call.

FastMCP's own text leaves out the allowed values of a list or of a long choice, and
what the fields of an input mean.
"""

import json
from collections.abc import Sequence
from typing import Any

from fastmcp.tools import Tool

Schema = dict[str, Any]


def _resolve(schema: Schema, defs: Schema) -> Schema:
    """Follows a reference to a model, which pydantic keeps apart in `$defs`."""
    name = schema.get("$ref", "").rpartition("/")[2]
    return defs[name] if name else schema


def _branches(schema: Schema, defs: Schema) -> list[Schema]:
    """The schema, or each type it can be, without null."""
    schema = _resolve(schema, defs)
    found = [_resolve(branch, defs) for branch in schema.get("anyOf", [schema])]
    return [branch for branch in found if branch.get("type") != "null"]


def _type(schema: Schema, defs: Schema) -> str:
    names = [
        f"{_type(branch['items'], defs)}[]"
        if "items" in branch
        else branch.get("type", "any")
        for branch in _branches(schema, defs)
    ]
    return " | ".join(dict.fromkeys(names))


def _choices(schema: Schema, defs: Schema) -> list[Any]:
    """The allowed values, also those of the items of a list."""
    found = []
    for branch in _branches(schema, defs):
        if "items" in branch:
            found += _choices(branch["items"], defs)
        else:
            found += branch.get("enum", [branch["const"]] if "const" in branch else [])
    return list(dict.fromkeys(found))


def _fields(schema: Schema, defs: Schema) -> Schema:
    """The fields of an object, or of each object in a list."""
    found: Schema = {}
    for branch in _branches(schema, defs):
        found |= _fields(branch["items"], defs) if "items" in branch else {}
        found |= branch.get("properties", {})
    return found


def _inputs(schema: Schema, defs: Schema, indent: str = "") -> list[str]:
    lines = []
    for name, field in schema.get("properties", {}).items():
        facts = [_type(field, defs)]
        if name in schema.get("required", []):
            facts.append("required")
        if field.get("default") is not None:
            facts.append(f"default {json.dumps(field['default'])}")
        if choices := _choices(field, defs):
            facts.append(f"one of {', '.join(map(json.dumps, choices))}")
        about = f": {field['description']}" if "description" in field else ""
        lines.append(f"{indent}- `{name}` ({'; '.join(facts)}){about}")
        for branch in _branches(field, defs):
            nested = _resolve(branch.get("items", branch), defs)
            lines += _inputs(nested, defs, indent + "  ")
    return lines


def _returns(schema: Schema) -> str:
    defs = schema.get("$defs", {})
    parts = []
    for name, field in schema.get("properties", {}).items():
        # Every result has it, with the same fields.
        nested = {} if name == "provenance" else _fields(field, defs)
        parts.append(f"{name} ({', '.join(nested)})" if nested else name)
    return ", ".join(parts)


def describe_tools(tools: Sequence[Tool]) -> str:
    if not tools:
        return "No tools matched the query."
    blocks = []
    for tool in tools:
        parameters = tool.parameters
        lines = [f"### {tool.name}", "", (tool.description or "").strip(), ""]
        inputs = _inputs(parameters, parameters.get("$defs", {}))
        lines += ["**Parameters**", *(inputs or ["None."])]
        if tool.output_schema:
            lines += ["", f"**Returns** {_returns(tool.output_schema)}"]
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)
