"""Homework: what a teacher may give, and until when it can be asked. Pure."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

SHORTEST, LONGEST, FARTHEST = 3, 500, timedelta(days=60)
KEPT = timedelta(days=30)                                # what the teacher still sees of what he gave


@dataclass(frozen=True, slots=True)
class Homework:
    class_id: str
    course_code: str
    body: str
    given_on: date
    due_on: date


def homework(class_id: str, course_code: str, body: str, given_on: date, due_on: date) -> Homework:
    words = "\n".join(" ".join(line.split()) for line in body.strip().splitlines())
    if len(words) < SHORTEST:
        raise ValueError("Écrivez le devoir à faire.")
    if len(words) > LONGEST:
        raise ValueError(f"Le devoir est trop long : {LONGEST} caractères au plus.")
    if due_on <= given_on:
        raise ValueError("Le devoir se rend un autre jour que celui où il est donné : choisissez une date après.")
    if due_on - given_on > FARTHEST:
        raise ValueError("Cette date est trop loin : deux mois au plus.")
    return Homework(class_id, course_code, words, given_on, due_on)


def check_teaches(his: bool) -> None:
    if not his:
        raise PermissionError("Ce cours ne vous est pas attribué dans cette classe.")
