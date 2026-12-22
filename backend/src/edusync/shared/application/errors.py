"""Refusals a use case raises; the HTTP layer only translates them (404, 409, 422…)."""
from __future__ import annotations

from edusync.shared.domain.errors import RuleViolation


class NotFound(LookupError):
    """The thing asked for does not exist for this actor (shown as 404)."""


# A refusal from a use case and a rule of the domain are the same thing for whoever shows them.
Refused = RuleViolation
