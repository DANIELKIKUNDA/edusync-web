"""« Le bulletin de cette année est arrivé » — pure rules (V2 lot 4c, owner 2026-11-26), unit-tested.

Parent project (referentiel-academique): MoteurMigrationReferentiel / MoteurPonderation / VersionReferentielProgramme.
- the differences between two bulletins of a class: PONDERATION_MODIFIEE, ORDRE_MODIFIE, COURS_AJOUTE, COURS_RETIRE,
  COURS_DEVENU_NON_CALCULABLE (+ NON_ENSEIGNE: a course of the State's bulletin that the class does not teach);
- a mark is converted with the locked formula round(old mark ÷ old maximum × new maximum), half up (JavaScript
  Math.round of the parent), never above the new maximum; every conversion is traced, the old value stays in history;
- a weighting change without conversion is refused (PolicyMigration.verifierTransformationObligatoire).
Owner (DRC reality): the school discovers the State's bulletin first; its direction applies it; the same bulletin reported
by several schools has the same signature (lines only — whether the class teaches a course stays the school's own)."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from edusync.modules.pedagogy.domain.referential import MAX_KEYS

PERIODS = ("P1", "P2", "EX1", "P3", "P4", "EX2", "P5", "P6", "EX3")
COLUMN = dict(zip(PERIODS, MAX_KEYS))
LABELS = {"PONDERATION_MODIFIEE": "Pondération changée", "ORDRE_MODIFIE": "Ordre changé", "COURS_AJOUTE": "Cours ajouté par l’État",
          "COURS_RETIRE": "Cours retiré", "COURS_DEVENU_NON_CALCULABLE": "Ne compte plus dans les totaux",
          "NON_ENSEIGNE": "Sur le bulletin, pas enseigné dans la classe"}


class ModelChangeError(ValueError):
    pass


def convert(value: int, old_max: int, new_max: int) -> int:
    """Parent formula, locked: round(old ÷ old max × new max), half up, within 0 … new max."""
    if not isinstance(value, int) or value < 0:
        raise ModelChangeError("Une cote à convertir est un entier positif ou nul")
    if old_max <= 0 or new_max <= 0:
        raise ModelChangeError("Les maxima d’une conversion sont strictement positifs")
    if value > old_max:
        raise ModelChangeError("La cote dépasse l’ancien maximum")
    out = int((Decimal(value) * Decimal(new_max) / Decimal(old_max)).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return max(0, min(new_max, out))


def differences(old: list[dict], new: list[dict]) -> list[dict]:
    """old / new: programme lines {course_code, sort_order, max_p1…max_ex3, has_exam, calculable, taught?}."""
    o = {l["course_code"]: l for l in old}
    n = {l["course_code"]: l for l in new}
    out: list[dict] = []
    for code, line in sorted(n.items(), key=lambda kv: kv[1]["sort_order"]):
        before = o.get(code)
        if before is None:
            out.append({"type": "COURS_AJOUTE", "course_code": code, "new": _maxima(line)})
        else:
            if _maxima(before) != _maxima(line) or bool(before["has_exam"]) != bool(line["has_exam"]):
                out.append({"type": "PONDERATION_MODIFIEE", "course_code": code, "old": _maxima(before), "new": _maxima(line)})
            if before.get("calculable", True) and not line.get("calculable", True):
                out.append({"type": "COURS_DEVENU_NON_CALCULABLE", "course_code": code})
        if not line.get("taught", True):
            out.append({"type": "NON_ENSEIGNE", "course_code": code})
    # order: the relative place of the courses present in both bulletins
    old_common = [c for c in sorted(o, key=lambda c: o[c]["sort_order"]) if c in n]
    new_common = [c for c in sorted(n, key=lambda c: n[c]["sort_order"]) if c in o]
    for code in new_common:
        if old_common.index(code) != new_common.index(code):
            out.append({"type": "ORDRE_MODIFIE", "course_code": code, "old": old_common.index(code) + 1, "new": new_common.index(code) + 1})
    for code in o:
        if code not in n:
            out.append({"type": "COURS_RETIRE", "course_code": code, "old": _maxima(o[code])})
    return out


def _maxima(line: dict) -> list[int]:
    return [int(line[k]) for k in MAX_KEYS]


@dataclass(frozen=True)
class Conversion:
    grade_id: str
    course_code: str
    period: str
    old_value: int
    old_max: int
    new_value: int
    new_max: int


def plan_conversions(grades: list[dict], new: list[dict]) -> tuple[list[Conversion], list[dict]]:
    """grades: {id, course_code, period_code, status, value, max_value}. Marks whose maximum changed are converted;
    a mark of a period the new bulletin no longer grades (course removed, exam removed) is KEPT untouched and listed."""
    n = {l["course_code"]: l for l in new}
    conversions, kept = [], []
    for g in grades:
        if g["status"] != "NOTE" or g["value"] is None:
            continue
        line = n.get(g["course_code"])
        new_max = int(line[COLUMN[g["period_code"]]]) if line else 0
        if new_max <= 0:
            kept.append({"grade_id": str(g["id"]), "course_code": g["course_code"], "period": g["period_code"], "value": g["value"]})
            continue
        if new_max != int(g["max_value"]):
            conversions.append(Conversion(str(g["id"]), g["course_code"], g["period_code"], int(g["value"]), int(g["max_value"]),
                                          convert(int(g["value"]), int(g["max_value"]), new_max), new_max))
    return conversions, kept


def signature(lines: list[dict]) -> str:
    """Same State bulletin → same signature (order, courses, maxima, exam, counted). « Taught here » is the school's own."""
    canon = [[l["course_code"], *_maxima(l), bool(l["has_exam"]), bool(l.get("calculable", True))]
             for l in sorted(lines, key=lambda l: l["sort_order"])]
    return hashlib.sha256(json.dumps(canon, separators=(",", ":")).encode()).hexdigest()


def may_change(*, direction_allowed: bool, ref_class_code: str, titular_of: set[str]) -> bool:
    """Who may prepare, apply or cancel the State's new bulletin of an official class (owner 2026-12-22).

    The bulletin is unique for an official class across the whole country: the direction within its section, or the
    titular of ANY of the school's classes linked to that official class (with parallel classes, one titular changes it
    and the change is for all of them)."""
    return direction_allowed or ref_class_code.upper() in {c.upper() for c in titular_of}

