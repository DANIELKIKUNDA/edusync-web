"""The figures of the platform's first screen, what needs a decision, and the schools in activity month after month."""
from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

TEAM_CAP = "platform.collaborators.manage"
AUDIT_CAP = "platform.audit.read"
HEALTH_CAP = "platform.health.read"
OUTBOX_STUCK_SECONDS = 300
TREND_MONTHS = 12


def month_starts(now: datetime, months: int) -> list[datetime]:
    """First instant (UTC) of each of the last `months` months, oldest first, current month last."""
    y, m = now.year, now.month
    out = []
    for _ in range(months):
        out.append(datetime(y, m, 1, tzinfo=timezone.utc))
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return out[::-1]


def active_schools_trend(schools: list[dict], events: list[dict], now: datetime, months: int = TREND_MONTHS) -> list[dict]:
    """Active schools at the end of each month, rebuilt from the audited status changes.

    schools: {id, created_at, status}; events: {school_id, occurred_at, action in SCHOOL_SUSPENDED|SCHOOL_REACTIVATED}.
    A school is ACTIVE when created, then follows its audited suspensions / reactivations. A school without any audited
    change keeps its current status (data older than the audit trail). The current month is the live figure, so the
    last point always equals the "Écoles actives" indicator."""
    by_school: dict[str, list[tuple[datetime, str]]] = {}
    for e in events:
        by_school.setdefault(str(e["school_id"]), []).append((e["occurred_at"], "SUSPENDED" if e["action"] == "SCHOOL_SUSPENDED" else "ACTIVE"))
    for changes in by_school.values():
        changes.sort()
    starts = month_starts(now, months)
    points = []
    for i, start in enumerate(starts):
        current = i == len(starts) - 1
        end = now if current else starts[i + 1]
        active = 0
        for s in schools:
            if current:
                active += s["status"] == "ACTIVE"
                continue
            if s["created_at"] >= end:
                continue
            changes = by_school.get(str(s["id"]))
            if changes is None:
                state = s["status"]
            else:
                state = "ACTIVE"
                for at, st in changes:
                    if at < end:
                        state = st
            active += state == "ACTIVE"
        points.append({"month": start.strftime("%Y-%m"), "active": active})
    return points


@dataclass(frozen=True, slots=True)
class Figures:
    schools: int
    active: int
    suspended: int
    accesses: int
    without_admin: int
    invitations: int
    managers: int | None = None                    # None: this person does not see the team
    blocked_events: int = 0
    backup: Mapping[str, Any] | None = None


def _item(key: str, count: int, title: str, detail: str, target: dict[str, str], *, action: bool) -> dict[str, Any]:
    return {"key": key, "tone": "action" if action else "info", "count": count, "title": title, "detail": detail, "target": target}


def watchlist(f: Figures, permissions: Collection[str]) -> list[dict[str, Any]]:
    """« À surveiller »: an action only for whoever can act, nothing beyond what the person may open."""
    out = []
    if f.without_admin:
        can_fix = "platform.school_admin.bootstrap" in permissions
        out.append(_item("schools_without_admin", f.without_admin, f"{f.without_admin} école(s) active(s) sans administrateur",
                         "Créez l’administrateur initial pour que l’école puisse se configurer." if can_fix else "Un Manager Système doit créer l’administrateur initial.",
                         {"tab": "schools", "filter": "needs_admin"}, action=can_fix))
    if f.managers is not None and f.managers < 2:
        out.append(_item("single_manager", 1, "Un seul Manager Système actif", "Ajoutez un second Manager pour pouvoir rétablir un accès perdu.", {"tab": "team"}, action=True))
    if HEALTH_CAP in permissions:
        if f.blocked_events:
            out.append(_item("outbox_stuck", f.blocked_events, f"{f.blocked_events} événement(s) bloqué(s) dans la file de diffusion",
                             "La diffusion des événements prend du retard ou a mis des messages en quarantaine.", {"tab": "diagnostics"}, action=True))
        state, detail = (f.backup.get("state"), f.backup.get("detail") or "") if f.backup else (None, "")
        if state in ("DOWN", "DEGRADED"):
            out.append(_item("backup", 1, "Sauvegarde automatique à vérifier", detail, {"tab": "diagnostics"}, action=True))
        elif state == "NOT_CONFIGURED":
            out.append(_item("backup_not_configured", 0, "Sauvegarde automatique non configurée", detail, {"tab": "diagnostics"}, action=False))
    if f.suspended:
        out.append(_item("schools_suspended", f.suspended, f"{f.suspended} école(s) suspendue(s)", "Accès fermé jusqu’à réactivation.",
                         {"tab": "schools", "status": "SUSPENDED"}, action=False))
    if f.invitations:
        out.append(_item("pending_invitations", f.invitations, f"{f.invitations} invitation(s) en attente", "Comptes invités qui n’ont pas encore choisi leur mot de passe.",
                         {"tab": "access"}, action=False))
    return out


def screen(f: Figures, permissions: Collection[str], trend: list[dict], recent: list[dict] | None, now: datetime) -> dict[str, Any]:
    """Every figure has the definition of the list it opens."""
    watch = watchlist(f, permissions)
    return {"kpis": {"schools": f.schools, "active_schools": f.active, "active_accesses": f.accesses,
                     "actions_required": sum(w["count"] for w in watch if w["tone"] == "action")},
            "watchlist": watch, "trend": {"months": trend, "has_data": any(p["active"] for p in trend)}, "recent_activity": recent, "generated_at": now.isoformat()}
