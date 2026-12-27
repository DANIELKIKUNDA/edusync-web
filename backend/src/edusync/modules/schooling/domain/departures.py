"""What a movement does to a pupil. A death is apart from the dropouts (owner, 2026-12-27), and only its day is kept.

It has every effect of a departure — no call, no later fee, no reminder to the family — so it is written as one, with its cause.
A mistake is put right like any departure: « Réintégrer »."""
from __future__ import annotations

from dataclasses import dataclass

DEATH, DECEASED = "DEATH", "DECEASED"
DEATH_NOTE = "Décès"


@dataclass(frozen=True, slots=True)
class Movement:
    event: str                        # as it is written
    status: str                       # of the pupil afterwards
    cause: str | None = None
    label: str = "Ce changement"

    @property
    def deceased(self) -> bool:
        return self.cause == DEATH


MOVEMENTS = {"ABANDON": Movement("ABANDON", "ABANDON", label="L’abandon"), "TRANSFER": Movement("TRANSFER", "TRANSFERRED", label="Le transfert"),
             "SUSPEND": Movement("SUSPEND", "SUSPENDED"), "REINTEGRATE": Movement("REINTEGRATE", "ACTIVE", label="La réintégration"),
             DEATH: Movement("ABANDON", "ABANDON", DEATH, "Le décès")}


def movement(kind: str) -> Movement:
    try:
        return MOVEMENTS[kind]
    except KeyError:
        raise ValueError("Transition invalide") from None


def reason_of(kind: str, written: str) -> str:
    """What is kept of the reason: nothing of a death."""
    reason = DEATH_NOTE if kind == DEATH else written.strip()
    if not reason:
        raise ValueError("Motif obligatoire")
    return reason


def check_may_enroll(deceased: bool) -> None:
    if deceased:
        raise ValueError("Le décès de cet élève est noté : il ne peut pas être inscrit. Si c’est une erreur, ouvrez sa fiche et touchez « Réintégrer ».")
