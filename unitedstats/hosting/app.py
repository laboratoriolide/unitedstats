"""The server over HTTP, at /mcp, with a health check at /health."""

import logging
from importlib.metadata import version

import uvicorn
from fastmcp import FastMCP
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.types import ASGIApp

from unitedstats.export import files
from unitedstats.hosting.limits import LimitsMiddleware
from unitedstats.hosting.settings import Settings

PATH = "/mcp"
# Longer than a proxy keeps an idle connection, so that the proxy closes it first. The
# other way round, the proxy can send a request into a closed connection.
KEEP_ALIVE_SECONDS = 130

logger = logging.getLogger("uvicorn.error")


class NoArguments(logging.Filter):
    """Keeps what callers asked for out of the logs.

    FastMCP logs a failed call with its traceback, and the error text can quote the
    arguments. The caller still gets the full error.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        if record.exc_info and record.exc_info[0]:
            record.msg = f"{record.getMessage()} ({record.exc_info[0].__name__})"
            record.args = ()
            record.exc_info = record.exc_text = None
        return True


async def health(_: Request) -> JSONResponse:
    return JSONResponse({"status": "ok", "version": version("unitedstats-mcp")})


def build(mcp: FastMCP, settings: Settings) -> ASGIApp:
    app = mcp.http_app(
        path=PATH,
        # No tool needs a session, so a restart or a second copy loses nothing.
        stateless_http=True,
        json_response=True,
        # Refuses calls from web pages, except those of the origins listed here. This
        # keeps a page from reaching a server on the visitor's own computer.
        host_origin_protection="auto",
        allowed_origins=list(settings.allowed_origins),
        middleware=[Middleware(LimitsMiddleware, settings=settings, path=PATH)],
    )
    app.router.routes.append(Route("/health", health))
    app.router.routes.append(Route(files.ROUTE, files.download))
    return CORSMiddleware(
        app,
        allow_origins=settings.allowed_origins,
        allow_methods=["POST", "DELETE"],
        allow_headers=["*"],
        expose_headers=["Retry-After", "WWW-Authenticate"],
    )


def serve(mcp: FastMCP, settings: Settings) -> None:
    if settings.host not in ("127.0.0.1", "localhost", "::1") and (
        not settings.auth_token
    ):
        logger.warning(
            "No UNITEDSTATS_AUTH_TOKEN: anyone who can reach this may use it."
        )
    logging.getLogger("fastmcp.server.server").addFilter(NoArguments())
    uvicorn.run(
        build(mcp, settings),
        host=settings.host,
        port=settings.port,
        timeout_keep_alive=KEEP_ALIVE_SECONDS,
        # It would trust X-Forwarded-For by its own rule. limits.caller reads it.
        proxy_headers=False,
    )
