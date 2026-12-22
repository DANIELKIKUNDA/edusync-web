"""A business rule that refuses an action. Pure domain: no database, no HTTP.

`status` only says what kind of refusal it is, for whoever shows it: 409 = conflicts with the current state of the thing,
422 = the request itself is not acceptable, 403 = this person may not."""
from __future__ import annotations


class RuleViolation(ValueError):
    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status
