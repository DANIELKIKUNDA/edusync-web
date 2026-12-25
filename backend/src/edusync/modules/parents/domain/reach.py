"""Whom a member of the school may reach: his school, or only his section. Pure."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

MOST = 200
Scopes = tuple[tuple[str, str | None], ...]


@dataclass(frozen=True, slots=True)
class Reach:
    scopes: Scopes

    def covers(self, section: str | None) -> bool:
        return any(t == "SCHOOL" or (t in ("SECTION", "CYCLE") and section and str(v or "").upper() == section.upper()) for t, v in self.scopes)

    def sections(self) -> list[str] | None:
        """None: the whole school."""
        return None if any(t == "SCHOOL" for t, _ in self.scopes) else sorted({str(v).upper() for t, v in self.scopes if t in ("SECTION", "CYCLE") and v})

    def check(self, section: str | None) -> None:
        if section is None:
            raise LookupError("Classe introuvable.")
        if not self.covers(section):
            raise PermissionError("Cette classe n’est pas dans votre section.")

    def choose(self, wanted: Iterable[str], section_of: dict[str, str]) -> list[str]:
        """The classes of a communiqué: at least one, all of them his."""
        classes = sorted(set(wanted))
        if not classes:
            raise ValueError("Choisissez au moins une classe.")
        if not all(c in section_of and self.covers(section_of[c]) for c in classes):
            raise PermissionError("Une de ces classes n’est pas dans votre section.")
        return classes


def check_pupils(student_ids: tuple[str, ...]) -> None:
    if not 1 <= len(student_ids) <= MOST:
        raise ValueError(f"Choisissez entre 1 et {MOST} élèves.")
