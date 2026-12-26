"""An import batch: analysed first, then carried out once, all of it or nothing."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from edusync.shared.domain.errors import RuleViolation

KINDS = ("students", "staff", "finance-history")
STALE_ANALYSIS = "Les données ont changé depuis l'analyse de ce lot : analysez de nouveau le fichier"


def clean(v: Any) -> str:
    return " ".join(str(v or "").strip().split())


def norm(v: Any) -> str:
    return clean(v).casefold()


def stale(detail: str = "") -> RuleViolation:
    """Something happened between the analysis and now: nothing is imported."""
    return RuleViolation(STALE_ANALYSIS + (f" ({detail})" if detail else ""))


@dataclass(frozen=True, slots=True)
class ImportBatch:
    id: UUID
    status: str
    valid_rows: int = 0
    warning_rows: int = 0
    error_rows: int = 0
    academic_year_id: UUID | None = None

    @property
    def done(self) -> bool:
        return self.status == "EXECUTED"

    @property
    def importable(self) -> int:
        return self.valid_rows + self.warning_rows

    def check_ready(self, accept_warnings: bool, *, errors: str = "Le lot contient des erreurs", warnings: str = "Confirmation explicite requise pour les avertissements") -> None:
        if self.error_rows:
            raise RuleViolation(errors)
        if self.warning_rows and not accept_warnings:
            raise RuleViolation(warnings)

    def check_can_cancel(self) -> None:
        if self.done:
            raise RuleViolation("Un lot exécuté ne peut pas être annulé")


@dataclass(frozen=True, slots=True)
class ImportRow:
    id: UUID
    status: str
    data: dict[str, Any]

    @property
    def doubtful(self) -> bool:
        """Shown as a warning at the analysis: the person accepted it knowingly."""
        return self.status == "WARNING"
