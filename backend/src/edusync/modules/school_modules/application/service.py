"""Modules of a school — reads and changes on saas_entitlements (platform role: the tenant role cannot read them).

One ACTIVE row per (school, module) is guaranteed by the unique index uq_saas_active_entitlement. A withdrawal never
deletes: the row becomes REVOKED with its end date, so the history of a school's modules stays complete.
"""
from __future__ import annotations

import json
from uuid import UUID


from edusync.adapters.postgres_school_modules import PostgresSchoolModulesDesk
from edusync.modules.school_modules.domain.catalog import (
    ENROLLER_RIGHTS, ENROLLER_ROLE, ModuleRuleError, NOT_TAKEN_REASON, V1_MODULES, V1_REASON_AT_CREATION, bundle, modules_at_creation,
    with_enroller, without_finance,
)


def active_codes(conn, school_id: UUID) -> set[str]:
    rows = PostgresSchoolModulesDesk(conn).select_saas_entitlements({"s": str(school_id)})
    return {r[0] for r in rows}


def has_module(conn, school_id: UUID, code: str) -> bool:
    return PostgresSchoolModulesDesk(conn).select_saas_entitlements_2({"s": str(school_id), "m": code}) is not None


def catalogue(conn) -> dict[str, dict]:
    rows = PostgresSchoolModulesDesk(conn).select_saas_modules()
    out = {}
    for r in rows:
        deps = r["dependencies"]
        out[r["code"]] = {**dict(r), "dependencies": deps if isinstance(deps, list) else json.loads(deps or "[]")}
    return out


def finance_active(conn, school_id: UUID) -> bool:
    return PostgresSchoolModulesDesk(conn).finance_active(school_id)


def rights_without_finance(conn, school_id: UUID, user_id: UUID, permissions, scopes=None, active_role: str | None = None):
    """A member of a school without the finance: no money right, and the secretariat enrolls."""
    kept = without_finance(permissions, scopes)
    rights, kept_scopes = kept if scopes is not None else (kept, None)
    granted = PostgresSchoolModulesDesk(conn).enroller_grants(school_id, user_id, role=ENROLLER_ROLE, rights=ENROLLER_RIGHTS, active_role=active_role)
    return with_enroller(rights, kept_scopes, granted) if granted else kept


def give_modules_at_creation(conn, school_id: UUID, *, finance: bool = True, pedagogy: bool = False) -> None:
    """A new school: the socle, then what it took (Finance, Pédagogie or both). What it did not take is recorded too."""
    given, not_taken = modules_at_creation(finance=finance, pedagogy=pedagogy)
    desk = PostgresSchoolModulesDesk(conn)
    for code in given:
        desk.insert_saas_entitlements({"s": str(school_id), "m": code, "r": V1_REASON_AT_CREATION if code in V1_MODULES else "Module choisi à la création de l’école"})
    for code in not_taken:
        desk.record_not_taken(school_id, code, NOT_TAKEN_REASON)


def grant_v1_modules(conn, school_id: UUID, *, reason: str = V1_REASON_AT_CREATION) -> int:
    """Give a school the eight V1 modules it lacks (new school, or repair). Returns how many were added."""
    added = 0
    for code in V1_MODULES:
        # explicit types: the same parameter feeds the SELECT list and the WHERE (else « types incohérents » for $2)
        added += PostgresSchoolModulesDesk(conn).insert_saas_entitlements({"s": str(school_id), "m": code, "r": reason})
    return added


def school_modules(conn, school_id: UUID) -> list[dict]:
    """Every catalogue module with its state for this school (current row first, then the latest history)."""
    cat = catalogue(conn)
    rows = PostgresSchoolModulesDesk(conn).select_saas_entitlements_3({"s": str(school_id)})
    current = {r["module_code"]: r for r in rows}
    out = []
    for code, m in cat.items():
        if m["status"] == "RETIRED":
            continue
        e = current.get(code)
        active = bool(e and e["status"] == "ACTIVE")
        out.append({"code": code, "label": m["label"], "description": m["description"], "catalogue_status": m["status"],
                    "dependencies": m["dependencies"], "active": active,
                    "source": e["source"] if e else None, "entitlement_status": e["status"] if e else None,
                    "since": (e["starts_at"].isoformat() if e and e["starts_at"] else None),
                    "until": (e["ends_at"].isoformat() if e and e["ends_at"] else None),
                    "reason": e["reason"] if e else None, "through_subscription": bool(e and e["subscription_id"])})
    return out


def activate(conn, school_id: UUID, code: str, reason: str) -> dict:
    row = PostgresSchoolModulesDesk(conn).insert_saas_entitlements_2({"s": str(school_id), "m": code, "r": reason})
    for other in bundle(code)[1:]:                       # the finance brings back its recovery and its reports
        PostgresSchoolModulesDesk(conn).insert_saas_entitlements({"s": str(school_id), "m": other, "r": reason})
    return {k: (v.isoformat() if hasattr(v, "isoformat") else str(v) if isinstance(v, UUID) else v) for k, v in dict(row).items()}


def withdraw(conn, school_id: UUID, code: str, reason: str) -> dict:
    row = PostgresSchoolModulesDesk(conn).update_saas_entitlements({"s": str(school_id), "m": code, "r": reason})
    if row is None:
        raise LookupError("Module non actif")
    if row["subscription_id"] is not None:                # raised inside the transaction: nothing is changed
        raise ModuleRuleError("Ce module vient de l’abonnement de l’école : modifiez l’abonnement.")
    for other in bundle(code)[1:]:
        PostgresSchoolModulesDesk(conn).update_saas_entitlements({"s": str(school_id), "m": other, "r": reason})
    return {k: (v.isoformat() if hasattr(v, "isoformat") else str(v) if isinstance(v, UUID) else v) for k, v in dict(row).items()}
