"""The figures of the platform's first screen in PostgreSQL."""
from __future__ import annotations

from sqlalchemy import text

from edusync.modules.platform.application.queries import DashboardQuery


class PostgresPlatformFigures:
    def __init__(self, connection):
        self.connection = connection

    def _run(self, sql, **params):
        return self.connection.execute(text(sql), params)

    def _rows(self, sql):
        return [dict(r) for r in self._run(sql).mappings()]

    def schools(self):
        return self._run("""SELECT count(*) total, count(*) FILTER(WHERE status='ACTIVE') active,
        count(*) FILTER(WHERE status='SUSPENDED') suspended FROM schools""").mappings().one()

    def active_accesses(self):
        return self._run("""SELECT count(*) FROM users u WHERE u.active
        AND EXISTS (SELECT 1 FROM school_memberships m WHERE m.user_id=u.id AND m.active)""").scalar_one()

    def schools_without(self, role):
        return self._run("""SELECT count(*) FROM schools s WHERE s.status='ACTIVE' AND NOT EXISTS (
        SELECT 1 FROM school_memberships m JOIN rbac_assignments a ON a.membership_id=m.id AND a.active
        JOIN rbac_roles r ON r.id=a.role_id AND r.code=:admin WHERE m.school_id=s.id)""", admin=role).scalar_one()

    def pending_invitations(self):
        return self._run("""SELECT count(*) FROM account_tokens WHERE purpose='INVITATION' AND used_at IS NULL
        AND revoked_at IS NULL AND expires_at>now()""").scalar_one()

    def blocked_events(self, seconds):
        late = self._run("""SELECT count(*) FILTER(WHERE dead_lettered_at IS NULL AND created_at<now()-make_interval(secs=>:s)) stuck,
            count(*) FILTER(WHERE dead_lettered_at IS NOT NULL) dead FROM outbox_events WHERE published_at IS NULL""", s=seconds).mappings().one()
        return int(late["stuck"] or 0) + int(late["dead"] or 0)

    def school_states(self):
        return self._rows("SELECT id, created_at, status FROM schools")

    def status_changes(self):
        return self._rows("""SELECT entity_id AS school_id, occurred_at, action FROM audit_events
        WHERE entity_type='School' AND action IN ('SCHOOL_SUSPENDED','SCHOOL_REACTIVATED')""")

    def recent_activity(self):
        return self._rows("""SELECT a.id, a.occurred_at, a.action, a.entity_type, a.result, s.code school_code,
            s.name school_name, u.full_name actor FROM audit_events a LEFT JOIN schools s ON s.id=a.school_id
            LEFT JOIN users u ON u.id=a.actor_user_id ORDER BY a.occurred_at DESC, a.id DESC LIMIT 5""")


def platform_dashboard(connection) -> DashboardQuery:
    return DashboardQuery(PostgresPlatformFigures(connection))
