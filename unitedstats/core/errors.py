"""Typed errors. Raised from a tool, each becomes an MCP `isError` result."""


class InvalidInput(ValueError):
    """The caller supplied an argument the tool cannot act on."""


class NotFound(ValueError):
    """The source has no record matching the request."""


class UpstreamError(ValueError):
    """The source answered, but not in the documented shape."""


class UpstreamUnavailable(ValueError):
    """The source is unreachable or refused the request for now."""
