"""Typed errors. Raised from a tool, each becomes an MCP `isError` result."""


class InvalidInput(ValueError):
    """The caller supplied an argument the tool cannot act on."""


class NotFound(ValueError):
    """The source has no record matching the request."""


class UpstreamError(ValueError):
    """The source answered, but not in the documented shape."""


class UpstreamUnavailable(ValueError):
    """The source is unreachable or refused the request for now."""


class NotPublic(UpstreamError):
    """The agency refuses the file to the public (HTTP 401).

    Seen on 2026-12-24 for the 2025 files of Census's 5-year ACS, not released yet.
    """
