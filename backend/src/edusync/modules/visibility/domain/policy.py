"""« Qui voit quoi dans mon école » (owner, 2026-12-12: « chaque école a sa propre politique… tout dépend de l'école »).

For each PUBLIC of the school, the level of what it sees about the pupils' payments:
  0 nothing · 1 in order (a fee and a month, no amount) · 2 + months late · 3 + amounts due · 4 full finance (the rights
  of its role, as today).
The SERVER applies it: an amount the school did not open never leaves the server.

The rules only (the reads are in adapters/postgres_visibility_read_model.py, the use cases in application/access.py):
  * keep_rights(): a public set below 4 loses the money capabilities that come ONLY from its roles (a préfet who is also the
    cashier keeps the cashier's rights). No row = the school has not chosen = nothing changes (schools in service).
  * standing_levels(): the payments' view of a class, at the level the school opened, for the titular (his class), a
    teacher (the classes he teaches), the direction of a section, the directors (their sections).
"""
from __future__ import annotations

from edusync.shared.domain.errors import RuleViolation

AUDIENCES = ("TITULAIRE", "ENSEIGNANT", "DIRECTION_SECTION", "DIRECTEUR_ETUDES", "DIRECTEUR_DISCIPLINE")
LABELS = {"TITULAIRE": "Titulaire de classe", "ENSEIGNANT": "Enseignant (non titulaire)",
          "DIRECTION_SECTION": "Préfet / direction de section", "DIRECTEUR_ETUDES": "Directeur des études",
          "DIRECTEUR_DISCIPLINE": "Directeur de discipline"}
LEVELS = {0: "Rien", 1: "En ordre (sans montant)", 2: "En ordre + mois de retard", 3: "+ montants dus", 4: "Finance complète"}
MAX_LEVEL = {"TITULAIRE": 3, "ENSEIGNANT": 3, "DIRECTION_SECTION": 4, "DIRECTEUR_ETUDES": 4, "DIRECTEUR_DISCIPLINE": 4}
# The roles of the school that make a person part of a public (the titular / teacher publics come from the classes).
ROLE_AUDIENCE = {"PREFET_ETUDES": "DIRECTION_SECTION", "DIRECTION_SECTION": "DIRECTION_SECTION",
                 "DIRECTEUR_ETUDES": "DIRECTEUR_ETUDES", "DIRECTEUR_DISCIPLINE": "DIRECTEUR_DISCIPLINE"}
TEMPLATES = {
    "DISCRET": {"TITULAIRE": 0, "ENSEIGNANT": 0, "DIRECTION_SECTION": 1, "DIRECTEUR_ETUDES": 0, "DIRECTEUR_DISCIPLINE": 0},
    "COLLABORATIF": {"TITULAIRE": 1, "ENSEIGNANT": 0, "DIRECTION_SECTION": 2, "DIRECTEUR_ETUDES": 1, "DIRECTEUR_DISCIPLINE": 1},
    "TRANSPARENT": {"TITULAIRE": 3, "ENSEIGNANT": 0, "DIRECTION_SECTION": 4, "DIRECTEUR_ETUDES": 2, "DIRECTEUR_DISCIPLINE": 2},
}
# What the roles give today when the school has not chosen (nothing changes for it).
UNCHOSEN = {"TITULAIRE": 0, "ENSEIGNANT": 0, "DIRECTION_SECTION": 4, "DIRECTEUR_ETUDES": 0, "DIRECTEUR_DISCIPLINE": 0}
# Capabilities that show money: removed from a public set below 4.
MONEY_PREFIXES = ("finance.", "students.account.", "contributions.")


def is_money(code: str) -> bool:
    return code.startswith(MONEY_PREFIXES)


def all_levels(chosen: dict[str, int]) -> dict[str, int]:
    return {**UNCHOSEN, **chosen}


def restricted_roles(chosen: dict[str, int]) -> list[str]:
    return [role for role, audience in ROLE_AUDIENCE.items() if chosen.get(audience, 4) < 4]


def keep_rights(permissions, scopes, money_elsewhere: list[tuple], alias: dict[str, str]):
    """money_elsewhere: (capability, scope type, scope value) held through a role the school did not restrict."""
    kept_codes = {code for code, _, _ in money_elsewhere if is_money(code)}
    kept_codes |= {alias[c] for c in kept_codes if c in alias} | {k for k, v in alias.items() if v in kept_codes}
    narrowed = frozenset(c for c in permissions if not is_money(c) or c in kept_codes)
    if scopes is None:
        return narrowed
    kept_scopes = {row for row in money_elsewhere if row[0] in kept_codes}
    return narrowed, tuple(s for s in scopes if not is_money(s[0]) or s in kept_scopes or (s[0] in kept_codes and not kept_scopes))


def standing_levels(levels: dict[str, int], classes: list[tuple[str, list[str]]]) -> dict[str, int]:
    """classes: (public, its classes). Each class gets the highest level of the publics the person belongs to."""
    out: dict[str, int] = {}
    for audience, ids in classes:
        if levels[audience] > 0:
            for c in ids:
                out[c] = max(out.get(c, 0), levels[audience])
    return out


def standing_view(followup: dict, level: int) -> dict:
    """The class « in order » list, cut to the level: 1 status only · 2 + months late · 3/4 + amounts."""
    rows = []
    for r in followup["rows"]:
        if r["status"] == "NA":
            continue
        row = {"student_id": r["student_id"], "student_name": r["student_name"], "in_order": r["status"] == "OK"}
        if level >= 2:
            row["late"] = len(r["missing"])
            row["missing"] = r["missing"]
        if level >= 3:
            row["remaining"] = r["remaining"]
            row["partial"] = r["status"] == "PARTIAL"
        rows.append(row)
    rows.sort(key=lambda x: (x["in_order"], (x["student_name"] or "").upper()))
    fee, period = followup["fee_label"], followup["period_label"]
    # 13/12/2026 (captures): « Minerval — Septembre — Minerval — Septembre » when the period's name already holds the fee
    title = period if period == fee or period.startswith(fee) else f"{fee} · {period}"
    out = {"level": level, "fee_label": fee, "period_label": period, "title": title,
           "column": followup["column"], "counts": {k: followup["counts"][k] for k in ("students", "in_order", "not_in_order")}, "rows": rows}
    if level >= 3:
        out.update({"currency": followup["currency"], "remaining": followup["remaining"], "expected": followup["expected"], "rate": followup["rate"]})
    return out


def wanted_levels(template: str | None, levels: dict[str, int] | None) -> dict[str, int]:
    """A model and/or one level per public, each within what that public may see."""
    wanted = dict(TEMPLATES[template]) if template in TEMPLATES else {}
    if template and not wanted:
        raise RuleViolation("Modèle inconnu.", 422)
    wanted.update(levels or {})
    if not wanted:
        raise RuleViolation("Choisissez un modèle ou un niveau.", 422)
    for audience, level in wanted.items():
        if audience not in AUDIENCES or not isinstance(level, int) or not 0 <= level <= MAX_LEVEL[audience]:
            raise RuleViolation(f"Niveau impossible pour {LABELS.get(audience, audience)}.", 422)
    return wanted
