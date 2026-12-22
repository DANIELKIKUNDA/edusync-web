"""SQL of router.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text



class PostgresPlatformHealthDesk:
    def __init__(self, connection):
        self.connection = connection

    def select_measure(self):
        return self.connection.execute(text("SELECT 1")).scalar_one()

    def count_outbox_events(self):
        return self.connection.execute(text("""SELECT
                (SELECT count(*) FROM outbox_events WHERE published_at IS NULL AND dead_lettered_at IS NULL) AS outbox_pending,
                (SELECT extract(epoch FROM now()-min(created_at))::int FROM outbox_events WHERE published_at IS NULL AND dead_lettered_at IS NULL) AS outbox_oldest_s,
                (SELECT count(*) FROM outbox_events WHERE published_at IS NULL AND dead_lettered_at IS NOT NULL) AS outbox_dead,
                (SELECT count(*) FROM communication_deliveries WHERE status IN ('PENDING','QUEUED')) AS sms_pending,
                (SELECT count(*) FROM communication_deliveries WHERE status='FAILED' AND attempts>=5) AS sms_dead,
                (SELECT count(*) FROM schools WHERE status='ACTIVE') AS schools_active,
                (SELECT count(*) FROM user_device_sessions WHERE revoked_at IS NULL) AS sessions_open""")).mappings().one()

    def select_communication_deliveries(self):
        return self.connection.execute(text("""SELECT channel,
                    max(coalesce(delivered_at, sent_at)) FILTER (WHERE status IN ('SENT','DELIVERED')) AS last_success,
                    max(failed_at) FILTER (WHERE status LIKE 'FAILED%') AS last_failure,
                    count(*) FILTER (WHERE status LIKE 'FAILED%' AND failed_at > now()-interval '15 minutes') AS failed_15m,
                    count(*) FILTER (WHERE status IN ('SENT','DELIVERED') AND coalesce(delivered_at, sent_at) > now()-interval '15 minutes') AS ok_15m,
                    (array_agg(last_error_code ORDER BY failed_at DESC) FILTER (WHERE status LIKE 'FAILED%'))[1] AS last_error_code
                FROM communication_deliveries WHERE created_at > now()-interval '7 days' GROUP BY channel""")).mappings()

    def select_platform_incidents(self):
        return self.connection.execute(text("""SELECT id, component_key, component_label, explain, opened_at, notified_at, resolved_at, resolution_notified_at
            FROM platform_incidents ORDER BY (resolved_at IS NULL) DESC, opened_at DESC LIMIT 50""")).mappings().all()

    def select_platform_alert_recipients(self):
        return self.connection.execute(text("SELECT id, email, label, created_at FROM platform_alert_recipients WHERE active ORDER BY created_at")).mappings().all()

    def count_users(self):
        return self.connection.execute(text("""SELECT count(DISTINCT u.id) FROM users u JOIN rbac_assignments a ON a.user_id=u.id AND a.school_id IS NULL AND a.active
            JOIN rbac_roles r ON r.id=a.role_id AND r.code='MANAGER_SYSTEME' AND r.status='ACTIVE' WHERE u.active AND u.email IS NOT NULL""")).scalar()

    def count_platform_alert_recipients(self):
        return self.connection.execute(text("SELECT count(*) FROM platform_alert_recipients WHERE active")).scalar()

    def insert_platform_alert_recipients(self, params):
        return self.connection.execute(text("""INSERT INTO platform_alert_recipients(email, label, added_by_user_id) VALUES (:e, :l, :u)
            ON CONFLICT (lower(email)) WHERE active DO NOTHING RETURNING id"""), params).first()

    def update_platform_alert_recipients(self, params):
        return self.connection.execute(text("""UPDATE platform_alert_recipients SET active=false, removed_at=now(), removed_by_user_id=:u
            WHERE id=:id AND active RETURNING email"""), params).first()

    def insert_audit_events(self, params):
        return self.connection.execute(text("""INSERT INTO audit_events(school_id, actor_user_id, action, entity_type, entity_id, source, result, new_json)
        VALUES (NULL, :a, :act, 'PlatformAlerts', :e, 'WEB', 'SUCCESS', CAST(:d AS jsonb))"""), params)
