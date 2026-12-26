"""How far a school is with its own set-up. It never locks anything: the school works while it completes it.

  ADMIN_MISSING  no active administrator of the school
  ADMIN_PENDING  administrator(s) assigned, none activated yet (temporary password not replaced, or open invitation)
  INCOMPLETE     an administrator is active but a step is missing (school year, classes, fees)
  COMPLETE       every step is done"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from edusync.modules.platform.domain.school_identity import format_phone

SCHOOL_ADMIN_ROLE = "ADMIN_SYSTEME_ECOLE"
CONFIG_STATES = ("COMPLETE", "INCOMPLETE", "ADMIN_PENDING", "ADMIN_MISSING")

Row = Mapping[str, Any]


def admin_state(a: Row) -> str:
    if not (a["user_active"] and a["membership_active"]):
        return "DISABLED"
    return "PENDING" if a["must_change_password"] or a["invitation_pending"] else "ACTIVE"


@dataclass(frozen=True, slots=True)
class Readiness:
    admins: int
    active_admins: int
    year: bool
    classes: bool
    fees: bool

    @property
    def gates(self) -> dict[str, bool]:
        return {"school_identity": True, "initial_admin": self.admins > 0, "academic_year": self.year, "classes": self.classes, "fee_catalog": self.fees}

    @property
    def state(self) -> str:
        if not self.admins:
            return "ADMIN_MISSING"
        if not self.active_admins:
            return "ADMIN_PENDING"
        return "COMPLETE" if all(self.gates.values()) else "INCOMPLETE"


def sheet(school: Row, admins: Sequence[Row], setup: Row, counts: Row, history: list[dict[str, Any]] | None) -> dict[str, Any]:
    people = [{**a, "state": admin_state(a)} for a in admins]
    active = sum(a["state"] == "ACTIVE" for a in people)
    ready = Readiness(len(people), active, bool(setup["has_year"]), bool(setup["has_classes"]), bool(setup["has_fees"]))
    return {"school": {**school, "phone_display": format_phone(school["phone"]), "contact_phone_display": format_phone(school["contact_phone"])},
            "admins": people, "readiness": ready.gates, "ready_count": sum(ready.gates.values()), "total_gates": len(ready.gates),
            "config_state": ready.state, "global_lock": False,
            "counters": {"users_active": int(counts["users_active"]), "users_disabled": int(counts["users_disabled"]), "admins_active": active,
                         "invitations_pending": int(counts["invitations_pending"])},
            "health": {"access_ok": school["status"] == "ACTIVE" and active > 0, "status": school["status"], "admin_active": active > 0,
                       "configuration": ready.state, "last_activity_at": counts["last_activity_at"], "open_conflicts": int(counts["open_conflicts"])},
            "history": history}
