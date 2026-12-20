"""The « EXAMEN D'ETAT » frame of the 4e bulletins (owner, 2026-12-14): every pupil of the class sits in the same centre."""
from __future__ import annotations

from dataclasses import dataclass, field

MAX_LENGTH = 12


def centre_code(typed: str) -> str:
    """« 4021 3 » → « 40213 ». Raises ValueError with the sentence to show."""
    code = "".join(typed.split()).upper()
    if not code or len(code) > MAX_LENGTH or not code.isascii() or not code.isalnum():
        raise ValueError(f"Le code du centre contient seulement des chiffres (ou des lettres), {MAX_LENGTH} au maximum.")
    return code


@dataclass(frozen=True, slots=True)
class ExamFrame:
    """What the frame prints: the code of the centre and, once the E13 is applied, (points, maximum, %) of each pupil."""
    centre_code: str = ""
    marks: dict[str, tuple[int, int, int]] = field(default_factory=dict)
