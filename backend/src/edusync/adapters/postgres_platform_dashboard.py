"""SQL of dashboard.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text



class PostgresPlatformDashboardDesk:
    def __init__(self, connection):
        self.connection = connection

    def count_schools(self):
        return self.connection.execute(text("""SELECT count(*) total, count(*) FILTER(WHERE status='ACTIVE') active,
        count(*) FILTER(WHERE status='SUSPENDED') suspended FROM schools""")).mappings().one()

    def count_users(self):
        return self.connection.execute(text("""SELECT count(*) FROM users u WHERE u.active
        AND EXISTS (SELECT 1 FROM school_memberships m WHERE m.user_id=u.id AND m.active)""")).scalar_one()

    def count_schools_2(self, params):
        return self.connection.execute(text("""SELECT count(*) FROM schools s WHERE s.status='ACTIVE' AND NOT EXISTS (
        SELECT 1 FROM school_memberships m JOIN rbac_assignments a ON a.membership_id=m.id AND a.active
        JOIN rbac_roles r ON r.id=a.role_id AND r.code=:admin WHERE m.school_id=s.id)"""), params).scalar_one()

    def count_account_tokens(self):
        return self.connection.execute(text("""SELECT count(*) FROM account_tokens WHERE purpose='INVITATION' AND used_at IS NULL
        AND revoked_at IS NULL AND expires_at>now()""")).scalar_one()

    def count_outbox_events(self, params):
        return self.connection.execute(text("""SELECT count(*) FILTER(WHERE dead_lettered_at IS NULL AND created_at<now()-make_interval(secs=>:s)) stuck,
            count(*) FILTER(WHERE dead_lettered_at IS NOT NULL) dead FROM outbox_events WHERE published_at IS NULL"""), params).mappings().one()

    def select_schools(self):
        return self.connection.execute(text("SELECT id, created_at, status FROM schools")).mappings()

    def select_audit_events(self):
        return self.connection.execute(text("""SELECT entity_id AS school_id, occurred_at, action FROM audit_events
        WHERE entity_type='School' AND action IN ('SCHOOL_SUSPENDED','SCHOOL_REACTIVATED')""")).mappings()

    def select_audit_events_2(self):
        return self.connection.execute(text("""SELECT a.id, a.occurred_at, a.action, a.entity_type, a.result, s.code school_code,
            s.name school_name, u.full_name actor FROM audit_events a LEFT JOIN schools s ON s.id=a.school_id
            LEFT JOIN users u ON u.id=a.actor_user_id ORDER BY a.occurred_at DESC, a.id DESC LIMIT 5""")).mappings()
