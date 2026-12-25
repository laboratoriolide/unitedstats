"""Settings read from UNITEDSTATS_* environment variables.

A value that cannot be read stops the server. Falling back to a default could open a
server its operator meant to close.
"""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

SWITCHES = {"1": True, "true": True, "0": False, "false": False}


@dataclass(frozen=True)
class Settings:
    transport: Literal["stdio", "http"] = "stdio"
    host: str = "127.0.0.1"
    port: int = 8000
    auth_token: str | None = None
    # Requests per minute for each caller. 0 removes the limit.
    rate_limit: int = 120
    # Requests that may run at the same time.
    max_concurrent: int = 12
    # Of those, the most that one caller may hold. 0 removes the limit.
    max_per_caller: int = 4
    # Proxies in front that add the caller's address to X-Forwarded-For.
    proxy_hops: int = 0
    # Websites whose pages may call the server from a browser.
    allowed_origins: tuple[str, ...] = ()
    tool_timeout: int = 120
    # Memory for data already downloaded.
    cache_mb: int = 256
    # A larger answer is refused, with advice on how to narrow it.
    max_answer_kb: int = 100
    # Folder for Excel files. Local use only: a web server gives links instead.
    export_dir: Path | None = None
    # Address that callers use, for those links. Without it, the one they called.
    public_url: str | None = None


def _number(
    env: Mapping[str, str], name: str, default: int, low: int, high: int
) -> int:
    raw = env.get(name, "").strip()
    if not raw:
        return default
    if not raw.isdecimal() or not low <= int(raw) <= high:
        raise ValueError(f"{name}={raw!r} is not a whole number from {low} to {high}.")
    return int(raw)


def read(env: Mapping[str, str] = os.environ) -> Settings:
    transport = env.get("UNITEDSTATS_TRANSPORT", "").strip().lower() or "stdio"
    if transport not in ("stdio", "http"):
        raise ValueError(f"UNITEDSTATS_TRANSPORT={transport!r} is not stdio or http.")
    switch = env.get("UNITEDSTATS_REQUIRE_AUTH", "").strip().lower() or "0"
    if switch not in SWITCHES:
        raise ValueError(f"UNITEDSTATS_REQUIRE_AUTH={switch!r} is not 1 or 0.")
    token = env.get("UNITEDSTATS_AUTH_TOKEN", "").strip() or None
    if transport == "http" and SWITCHES[switch] and not token:
        raise ValueError(
            "UNITEDSTATS_AUTH_TOKEN is empty. Set it, or set "
            "UNITEDSTATS_REQUIRE_AUTH=0 to let anyone use this server."
        )
    export_dir = env.get("UNITEDSTATS_EXPORT_DIR", "").strip()
    if transport == "http" and export_dir:
        raise ValueError(
            "UNITEDSTATS_EXPORT_DIR is for local use. A web server gives download "
            "links, so callers cannot fill its disk."
        )
    public_url = env.get("UNITEDSTATS_PUBLIC_URL", "").strip().rstrip("/")
    if public_url and not public_url.startswith(("https://", "http://")):
        raise ValueError(f"UNITEDSTATS_PUBLIC_URL={public_url!r} is not a web address.")
    origins = env.get("UNITEDSTATS_ALLOWED_ORIGINS", "").split(",")
    return Settings(
        transport="http" if transport == "http" else "stdio",
        host=env.get("UNITEDSTATS_HOST", "").strip() or Settings.host,
        port=_number(env, "UNITEDSTATS_PORT", Settings.port, 1, 65_535),
        auth_token=token,
        rate_limit=_number(
            env, "UNITEDSTATS_RATE_LIMIT", Settings.rate_limit, 0, 10_000
        ),
        max_concurrent=_number(
            env, "UNITEDSTATS_MAX_CONCURRENT", Settings.max_concurrent, 1, 256
        ),
        max_per_caller=_number(
            env, "UNITEDSTATS_MAX_PER_CALLER", Settings.max_per_caller, 0, 256
        ),
        proxy_hops=_number(env, "UNITEDSTATS_PROXY_HOPS", Settings.proxy_hops, 0, 10),
        allowed_origins=tuple(o.strip().rstrip("/") for o in origins if o.strip()),
        tool_timeout=_number(
            env, "UNITEDSTATS_TOOL_TIMEOUT", Settings.tool_timeout, 5, 1_800
        ),
        cache_mb=_number(env, "UNITEDSTATS_CACHE_MB", Settings.cache_mb, 1, 65_536),
        max_answer_kb=_number(
            env, "UNITEDSTATS_MAX_ANSWER_KB", Settings.max_answer_kb, 10, 10_000
        ),
        export_dir=Path(export_dir).expanduser() if export_dir else None,
        public_url=public_url or None,
    )
