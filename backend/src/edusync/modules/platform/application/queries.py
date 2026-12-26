"""The screens of the platform: first screen, schools, accounts. Read-only."""
from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from edusync.modules.platform.domain import dashboard, readiness, school_identity, searches
from edusync.modules.platform.domain.searches import AccountSearch, SchoolSearch
from edusync.modules.platform.ports.directories import AccountDirectory, PlatformFigures, SchoolCodes, SchoolDirectory
from edusync.shared.application.errors import NotFound

Row = dict[str, Any]


def next_school_code(codes: SchoolCodes) -> str:
    """EDS-000001, EDS-000002… given by the server; a code already taken is skipped."""
    for _ in range(20):
        code = school_identity.school_code(codes.next_number())
        if not codes.taken(code):
            return code
    raise RuntimeError("Génération du code école impossible")


@dataclass(slots=True)
class SchoolQueries:
    directory: SchoolDirectory

    def page(self, search: SchoolSearch, cursor: str | None, limit: int) -> Row:
        limit = searches.page_size(limit)
        rows, following = self.directory.page(search, cursor, limit)
        return {"items": [{**r, "contact_phone_display": school_identity.format_phone(r["contact_phone"])} for r in rows], "total": self.directory.count(search),
                "has_more": following is not None, "next_cursor": following, "limit": limit, "sort": search.sort}

    def everything(self, search: SchoolSearch, most: int) -> list[Row]:
        """The whole filtered list, for the export."""
        rows, cursor = [], None
        while len(rows) < most:
            page = self.page(search, cursor, 100)
            rows += page["items"]
            cursor = page["next_cursor"]
            if not cursor:
                break
        return rows

    def cities(self, province: str | None) -> Row:
        known = school_identity.normalize_province(province)
        return {"provinces": list(school_identity.RDC_PROVINCES), "cities": school_identity.cities(known, self.directory.cities_used(known))}

    def sheet(self, school_id: UUID, *, can_audit: bool) -> Row:
        school = self.directory.school(school_id)
        if school is None:
            raise NotFound("École introuvable")
        return readiness.sheet(school, self.directory.administrators(school_id, readiness.SCHOOL_ADMIN_ROLE), self.directory.setup(school_id), self.directory.counts(school_id),
                               self.directory.history(school_id) if can_audit else None)


@dataclass(slots=True)
class AccountQueries:
    """« Utilisateurs & accès ». Accounts are managed elsewhere: the team, the school sheet, the school itself."""
    directory: AccountDirectory

    def page(self, search: AccountSearch, cursor: str | None, limit: int) -> Row:
        limit = searches.page_size(limit)
        rows, following = self.directory.page(search, cursor, limit)
        items = [{**r, "scope": searches.scope_of(r["is_platform"], r["is_school"]), "platform_roles": list(r["platform_roles"] or []), "school_roles": list(r["school_roles"] or []),
                  "schools_count": int(r["schools_count"] or 0)} for r in rows]
        return {"items": items, "total": self.directory.count(search), "has_more": following is not None, "next_cursor": following, "limit": limit}

    def roles(self) -> list[Row]:
        return self.directory.standard_roles()

    def one(self, user_id: UUID, *, can_security: bool) -> Row:
        account = self.directory.account(user_id)
        if account is None:
            raise NotFound("Compte introuvable")
        roles, schools = self.directory.platform_roles(user_id), [{**m, "roles": list(m["roles"] or [])} for m in self.directory.memberships(user_id)]
        return {**account, "scope": searches.scope_of(roles, [m for m in schools if m["active"]]), "platform_roles": roles, "memberships": schools,
                "security": dict(self.directory.security(user_id)) if can_security else None}


@dataclass(slots=True)
class DashboardQuery:
    figures: PlatformFigures

    def screen(self, permissions: Collection[str], *, backup: Mapping[str, Any] | None, managers: int | None, now: datetime | None = None) -> Row:
        now, schools = now or datetime.now(timezone.utc), self.figures.schools()
        seen = dashboard.Figures(
            schools=schools["total"], active=schools["active"], suspended=schools["suspended"], accesses=self.figures.active_accesses(),
            without_admin=self.figures.schools_without(readiness.SCHOOL_ADMIN_ROLE), invitations=self.figures.pending_invitations(), managers=managers, backup=backup,
            blocked_events=self.figures.blocked_events(dashboard.OUTBOX_STUCK_SECONDS) if dashboard.HEALTH_CAP in permissions else 0)
        trend = dashboard.active_schools_trend(self.figures.school_states(), self.figures.status_changes(), now)
        return dashboard.screen(seen, permissions, trend, self.figures.recent_activity() if dashboard.AUDIT_CAP in permissions else None, now)
