"""Run the website's example calls against the agencies and save the answers.

    uv run python -m scripts.capture_examples site/examples [name ...]

The "Website examples" workflow runs it, because some agencies block cloud machines
other than GitHub's. Copy its files into site/examples/ to refresh the website.
"""

import asyncio
import json
import sys
import tomllib
from pathlib import Path

from fastmcp import Client

from unitedstats.server import mcp

CALLS = Path(__file__).parent.parent / "site" / "examples.toml"


async def capture(folder: Path, names: list[str]) -> list[str]:
    calls = tomllib.loads(CALLS.read_text(encoding="utf-8"))
    folder.mkdir(parents=True, exist_ok=True)
    failed = []
    async with Client(mcp) as session:
        for name in names or calls:
            call = {"name": calls[name]["tool"], "arguments": calls[name]["arguments"]}
            reply = await session.call_tool("call_tool", call, raise_on_error=False)
            result = reply.structured_content
            if reply.is_error or not result:
                failed.append(f"{name}: {reply.content}")
                continue
            path = folder / f"{name}.json"
            path.write_text(
                json.dumps(result, ensure_ascii=False, indent=1) + "\n",
                encoding="utf-8",
            )
            print("saved", path)
    return failed


if __name__ == "__main__":
    problems = asyncio.run(capture(Path(sys.argv[1]), sys.argv[2:]))
    if problems:
        raise SystemExit("\n".join(problems))
