"""« Qui voit quoi dans mon école » (owner, 2026-12-12: « chaque école a sa propre politique… tout dépend de l'école »).

For each PUBLIC of the school, the level of what it sees about the pupils' payments:
  0 nothing · 1 in order (a fee and a month, no amount) · 2 + months late · 3 + amounts due · 4 full finance (the rights
  of its role, as today).
The SERVER applies it: an amount the school did not open never leaves the server.

Two effects:
  * narrow(): a public set below 4 loses the money capabilities that come ONLY from its roles (a préfet who is also the
    cashier keeps the cashier's rights). No row = the school has not chosen = nothing changes (schools in service).
  * standing_level(): the « in order » view of a class, at the level the school opened, for the titular (his class), a
    teacher (the classes he teaches), the direction of a section, the directors (their sections).
"""
from __future__ import annotations

from sqlalchemy import text

from edusync.modules.school_modules.application.service import finance_active, rights_without_finance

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


def chosen_levels(conn, school_id) -> dict[str, int]:
    """Only the publics the school has set (no row = not chosen)."""
    return {r[0]: int(r[1]) for r in conn.execute(text("SELECT audience,level FROM school_visibility_policies WHERE school_id=:s"),
                                                   {"s": str(school_id)})}


def levels(conn, school_id) -> dict[str, int]:
    return {**UNCHOSEN, **chosen_levels(conn, school_id)}


def _restricted_roles(chosen: dict[str, int]) -> list[str]:
    return [role for role, audience in ROLE_AUDIENCE.items() if chosen.get(audience, 4) < 4]


SQL_MONEY_FROM_OTHER_ROLES = """
    SELECT DISTINCT rc.code, s.scope_type, s.scope_value
      FROM rbac_assignments a
      JOIN rbac_roles r ON r.id=a.role_id AND r.status='ACTIVE'
      CROSS JOIN LATERAL (
        SELECT x.capability_code AS code FROM rbac_role_capabilities x
         WHERE x.role_id=a.role_id
           AND NOT EXISTS (SELECT 1 FROM rbac_school_role_policies p WHERE p.active AND p.effect='REVOKE' AND p.school_id=a.school_id
                             AND p.role_id=a.role_id AND p.capability_code=x.capability_code)
        UNION SELECT p.capability_code FROM rbac_school_role_policies p
         WHERE p.active AND p.effect='GRANT' AND p.school_id=a.school_id AND p.role_id=a.role_id) rc
      JOIN rbac_assignment_scopes s ON s.assignment_id=a.id
     WHERE a.user_id=:u AND a.school_id=:s AND a.active AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())
       AND r.code <> ALL(:restricted)
    UNION
    SELECT eg.capability_code, eg.scope_type, eg.scope_value FROM rbac_exception_grants eg
     WHERE eg.user_id=:u AND eg.school_id=:s AND eg.active AND eg.valid_from<=now() AND eg.valid_until>now()"""


def narrow(conn, school_id, user_id, permissions, scopes=None, active_role=None):
    """The money capabilities that come only from a public the school set below 4 are taken away (with their scopes).
    A school without the finance module (owner, 2026-12-23) keeps none of them, whatever the role or the exception."""
    if not finance_active(conn, school_id):
        return rights_without_finance(conn, school_id, user_id, permissions, scopes, active_role)
    chosen = chosen_levels(conn, school_id)
    restricted = _restricted_roles(chosen)
    if not restricted or not any(is_money(c) for c in permissions):
        return (permissions, scopes) if scopes is not None else permissions
    held = conn.execute(text("""SELECT 1 FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id WHERE a.user_id=:u AND a.school_id=:s
        AND a.active AND r.code = ANY(:restricted) LIMIT 1"""), {"u": str(user_id), "s": str(school_id), "restricted": restricted}).first()
    if held is None:
        return (permissions, scopes) if scopes is not None else permissions
    others = conn.execute(text(SQL_MONEY_FROM_OTHER_ROLES), {"u": str(user_id), "s": str(school_id), "restricted": restricted}).all()
    kept_codes = {r[0] for r in others if is_money(r[0])}
    alias = {r[0]: r[1] for r in conn.execute(text("SELECT code,alias_of FROM capability_catalog WHERE alias_of IS NOT NULL"))}
    kept_codes |= {alias[c] for c in kept_codes if c in alias} | {k for k, v in alias.items() if v in kept_codes}
    narrowed = frozenset(c for c in permissions if not is_money(c) or c in kept_codes)
    if scopes is None:
        return narrowed
    kept_scopes = {(r[0], r[1], r[2]) for r in others if r[0] in kept_codes}
    return narrowed, tuple(s for s in scopes if not is_money(s[0]) or s in kept_scopes or (s[0] in kept_codes and not kept_scopes))


# ------------------------------------------------------------------------------------------- « Ma classe »
def titular_classes(conn, school_id, membership_id) -> list[str]:
    """The classes of which the person is titular (pedagogy module or personnel file), whatever the school's policy."""
    return [str(r[0]) for r in conn.execute(text("""SELECT class_id FROM pedagogy_class_titulars WHERE school_id=:s AND membership_id=:m
        UNION SELECT a.titular_class_id FROM staff_assignments a JOIN staff_access_links l ON l.staff_id=a.staff_id AND l.active
         WHERE a.school_id=:s AND l.membership_id=:m AND a.is_titular AND (a.end_date IS NULL OR a.end_date>=CURRENT_DATE)"""),
        {"s": str(school_id), "m": str(membership_id)}) if r[0]]


# ------------------------------------------------------------------------------------------- the « in order » view
def standing_classes(conn, school_id, user_id, membership_id) -> dict[str, int]:
    """Every class the person may follow, with the level the school opened to him for it (the highest of his publics)."""
    if not finance_active(conn, school_id):
        return {}
    lv = levels(conn, school_id)
    out: dict[str, int] = {}

    def give(class_ids, level):
        for c in class_ids:
            out[str(c)] = max(out.get(str(c), 0), level)
    if lv["TITULAIRE"] > 0:
        give([r[0] for r in conn.execute(text("""SELECT class_id FROM pedagogy_class_titulars WHERE school_id=:s AND membership_id=:m
            UNION SELECT a.titular_class_id FROM staff_assignments a JOIN staff_access_links l ON l.staff_id=a.staff_id AND l.active
             WHERE a.school_id=:s AND l.membership_id=:m AND a.is_titular AND (a.end_date IS NULL OR a.end_date>=CURRENT_DATE)"""),
            {"s": str(school_id), "m": str(membership_id)})], lv["TITULAIRE"])
    if lv["ENSEIGNANT"] > 0:
        give([r[0] for r in conn.execute(text("SELECT DISTINCT class_id FROM pedagogy_teaching_assignments WHERE school_id=:s AND membership_id=:m"),
                                         {"s": str(school_id), "m": str(membership_id)})], lv["ENSEIGNANT"])
    roles = conn.execute(text("""SELECT r.code, s.scope_type, s.scope_value FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
        JOIN rbac_assignment_scopes s ON s.assignment_id=a.id WHERE a.user_id=:u AND a.school_id=:s AND a.active
        AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now()) AND r.code = ANY(:codes)"""),
        {"u": str(user_id), "s": str(school_id), "codes": list(ROLE_AUDIENCE)}).all()
    for code, scope_type, scope_value in roles:
        level = lv[ROLE_AUDIENCE[code]]
        if level <= 0:
            continue
        if scope_type == "SCHOOL":
            ids = [r[0] for r in conn.execute(text("SELECT id FROM school_classes WHERE school_id=:s"), {"s": str(school_id)})]
        elif scope_type == "SECTION":
            ids = [r[0] for r in conn.execute(text("""SELECT c.id FROM school_classes c JOIN school_sections s ON s.id=c.section_id
                WHERE c.school_id=:s AND upper(s.code)=upper(:v)"""), {"s": str(school_id), "v": scope_value})]
        else:
            ids = [r[0] for r in conn.execute(text("SELECT id FROM school_classes WHERE school_id=:s AND upper(code)=upper(:v)"),
                                              {"s": str(school_id), "v": scope_value})]
        give(ids, min(level, 4))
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
