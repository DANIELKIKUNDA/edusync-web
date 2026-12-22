"""Refusals a use case raises; the HTTP layer only translates them (404, 409, 422…)."""
from __future__ import annotations


class NotFound(LookupError):
    """The thing asked for does not exist for this actor (shown as 404)."""


class Refused(ValueError):
    """A business rule refuses the request. `status` tells the HTTP layer how to show it (409 by default)."""

    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status
