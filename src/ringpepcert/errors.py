"""One exception type that carries a structured, user-facing error."""

from __future__ import annotations

from .contracts import ErrorCode, ErrorItem


class RingpepCertError(Exception):
    """Raised inside the core; the CLI and the MCP server turn it into ``ErrorItem``.

    ``hint`` should tell the user the single next thing to do (which setting to change,
    which file is missing), never a generic "check your input".
    """

    def __init__(
        self, code: ErrorCode, message: str, *, hint: str | None = None, path: str | None = None
    ):
        super().__init__(f"{code}: {message}")
        self.item = ErrorItem(code=code, message=message, hint=hint, path=path)
