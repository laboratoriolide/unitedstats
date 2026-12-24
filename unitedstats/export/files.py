"""Where a finished workbook goes: a folder in local use, a link on a web server."""

import re
import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastmcp.server.dependencies import get_http_request
from starlette.requests import Request
from starlette.responses import Response

from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput

ROUTE = "/exports/{token}/{name}"
KEEP_SECONDS = 3600
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

# Set when the server starts.
folder: Path | None = None
public_url: str | None = None


def file_name(tool_name: str) -> str:
    now = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    return f"{re.sub(r'[^A-Za-z0-9]+', '_', tool_name)[:60]}-{now}.xlsx"


def _request() -> Request | None:
    try:
        return get_http_request()
    except RuntimeError:
        return None


def check() -> None:
    """Refuse before any data is fetched if the file would have nowhere to go."""
    if folder is None and _request() is None:
        raise InvalidInput(
            "Excel files are off. To turn them on, set UNITEDSTATS_EXPORT_DIR to the "
            "folder where this server may save them. reproduce_code writes a script "
            "that fetches the same data."
        )


def deliver(content: bytes, name: str) -> dict[str, str | None]:
    request = _request()
    if request is None:
        assert folder is not None
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / name
        # 'x' never replaces a file that is already there.
        with path.open("xb") as file:
            file.write(content)
        return {"link": None, "path": str(path), "expires": None}
    # The token is the only key to the file, so it is too long to guess.
    token = secrets.token_urlsafe(24)
    cache.put(f"export:{token}", content, KEEP_SECONDS)
    base = public_url or str(request.base_url).rstrip("/")
    expires = datetime.now(UTC) + timedelta(seconds=KEEP_SECONDS)
    return {
        "link": f"{base}/exports/{token}/{name}",
        "path": None,
        "expires": expires.isoformat(timespec="minutes"),
    }


async def download(request: Request) -> Response:
    content = cache.get(f"export:{request.path_params['token']}")
    if content is None:
        return Response("This link has expired. Ask for the file again.", 404)
    return Response(
        content,
        media_type=XLSX,
        headers={"Content-Disposition": "attachment", "Cache-Control": "no-store"},
    )
