"""SQL of alerts.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text



class PostgresPlatformHealthAlertsDesk:
    def __init__(self, connection):
        self.connection = connection

    def select_users(self):
        return self.connection.execute(text("""SELECT DISTINCT u.id, u.full_name, lower(u.email) AS email FROM users u
        JOIN rbac_assignments a ON a.user_id=u.id AND a.school_id IS NULL AND a.active
             AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())
        JOIN rbac_roles r ON r.id=a.role_id AND r.code='MANAGER_SYSTEME' AND r.status='ACTIVE'
        WHERE u.active AND u.email IS NOT NULL""")).mappings().all()

    def select_platform_alert_recipients(self):
        return self.connection.execute(text("SELECT lower(email) AS email, label FROM platform_alert_recipients WHERE active")).mappings()

    def select_evaluate(self, params):
        return self.connection.execute(text("SELECT pg_try_advisory_xact_lock(:k)"), params).scalar()

    def select_platform_incidents(self):
        return self.connection.execute(text("SELECT * FROM platform_incidents WHERE resolved_at IS NULL FOR UPDATE")).mappings()

    def insert_platform_incidents(self, params):
        return self.connection.execute(text("""INSERT INTO platform_incidents(component_key, component_label, explain, opened_at, last_seen_at)
                    VALUES (:k, :l, :e, :t, :t) RETURNING *"""), params).mappings().one()

    def update_platform_incidents(self, params):
        return self.connection.execute(text("UPDATE platform_incidents SET last_seen_at=:t, explain=:e WHERE id=:id"), params)

    def update_platform_incidents_2(self, params):
        return self.connection.execute(text("UPDATE platform_incidents SET notified_at=:t WHERE id=:id"), params)

    def update_platform_incidents_3(self, params):
        return self.connection.execute(text("UPDATE platform_incidents SET resolved_at=:t WHERE id=:id"), params)

    def update_platform_incidents_4(self, params):
        return self.connection.execute(text("UPDATE platform_incidents SET resolution_notified_at=:t WHERE id=:id"), params)
