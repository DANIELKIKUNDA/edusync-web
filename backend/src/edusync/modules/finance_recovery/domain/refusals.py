"""Why a recovery read is refused, in words the school understands."""
from __future__ import annotations


class NotFound(LookupError):
    """The class, the fee or the register asked for does not exist in this school."""


class OutOfScope(PermissionError):
    """The class is not one of this person's classes."""


class NoSchoolYear(ValueError):
    def __init__(self) -> None:
        super().__init__("Année scolaire introuvable")
