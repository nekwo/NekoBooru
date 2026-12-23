"""How a route says no: a status, a code for the client and a sentence for the person."""
from __future__ import annotations

from fastapi import HTTPException


class Refusal(HTTPException):
    def __init__(self, status_code: int, code: str, message: str, *, retry_after: int | None = None):
        detail = {"code": code, "message": message}
        if retry_after is None:
            super().__init__(status_code=status_code, detail=detail)
        else:
            super().__init__(
                status_code=status_code,
                detail={**detail, "retryAfter": retry_after},
                headers={"Retry-After": str(retry_after)},
            )

    def __str__(self) -> str:
        """The sentence alone, for jobs and sync, which keep it as text."""
        return self.detail["message"]


class NotAllowed(Refusal):
    """Something this account may not do."""

    def __init__(self, message: str):
        super().__init__(403, "not_allowed", message)
