"""SQL of router.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text



class PostgresCommunicationsSchoolDesk:
    def __init__(self, connection):
        self.connection = connection

    def insert_audit_events(self, params):
        return self.connection.execute(text("""INSERT INTO audit_events(school_id,actor_user_id,membership_id,action,entity_type,entity_id,source,new_json)
        VALUES(:sid,:uid,:mid,:a,:t,:id,'WEB',CAST(:j AS jsonb))"""), params)

    def select_communication_settings(self, params):
        return self.connection.execute(text('SELECT * FROM communication_settings WHERE school_id=:sid'), params).mappings().first()

    def select_school_sms_wallets(self, params):
        return self.connection.execute(text('SELECT balance, reserved FROM school_sms_wallets WHERE school_id=:s'), params).mappings().first()

    def insert_communication_settings(self, params):
        return self.connection.execute(text("""INSERT INTO communication_settings(school_id, enabled, sms_enabled, email_enabled, push_enabled, sms_low_balance_threshold)
            VALUES (:s, :e, :sms, :mail, :push, :th)
            ON CONFLICT (school_id) DO UPDATE SET enabled=EXCLUDED.enabled, sms_enabled=EXCLUDED.sms_enabled, email_enabled=EXCLUDED.email_enabled,
              push_enabled=EXCLUDED.push_enabled, sms_low_balance_threshold=EXCLUDED.sms_low_balance_threshold, updated_at=now(),
              version=communication_settings.version+1
            WHERE communication_settings.version=:v RETURNING version"""), params).first()

    def select_school_sms_ledger(self, params):
        return self.connection.execute(text("""SELECT coalesce(sum(quantity),0) FROM school_sms_ledger WHERE school_id=:s AND movement_type='CONSUMPTION'
            AND created_at >= date_trunc('month', now())"""), params).scalar_one()

    def select_school_sms_ledger_2(self, params):
        return self.connection.execute(text("""SELECT id, movement_type, direction, quantity, balance_after, reserved_after, source_type, reference, reason, created_at
            FROM school_sms_ledger WHERE school_id=:s ORDER BY created_at DESC, id DESC LIMIT :n"""), params).mappings().all()

    def select_communication_messages(self, params, *, scope_sql):
        return self.connection.execute(text("""SELECT m.id, m.kind, m.subject, m.audience_type, m.channels, m.recipient_count, m.sms_segments_reserved,
                m.created_at, m.dispatched_at, u.full_name AS author,
                coalesce(jsonb_object_agg(x.channel || ':' || x.status, x.n) FILTER (WHERE x.channel IS NOT NULL), '{}'::jsonb) AS counts,
                coalesce(sum(x.billed),0)::int AS sms_units_billed,
                (array_agg(x.err) FILTER (WHERE x.err IS NOT NULL))[1:3] AS errors
            FROM communication_messages m
            LEFT JOIN users u ON u.id=m.created_by
            LEFT JOIN LATERAL (SELECT d.channel, d.status, count(*) n, sum(d.segments_billed) billed,
                    max(d.last_error_code) FILTER (WHERE d.status IN ('FAILED_PERMANENT','FAILED_RETRYABLE')) err
                FROM communication_deliveries d WHERE d.message_id=m.id AND d.school_id=m.school_id GROUP BY d.channel, d.status) x ON true
            WHERE m.school_id=:sid AND """ + scope_sql + """ GROUP BY m.id, u.full_name ORDER BY m.created_at DESC LIMIT :n"""), params).mappings().all()

    def select_communication_messages_2(self, params, *, scope_sql):
        return self.connection.execute(text("SELECT 1 FROM communication_messages m WHERE m.id=:m AND m.school_id=:s AND " + scope_sql), params).first()

    def select_communication_deliveries(self, params):
        return self.connection.execute(text("""SELECT d.id, d.channel, d.status, d.attempts, d.last_error_code, d.estimated_segments, d.segments_billed,
                d.sent_at, d.delivered_at, d.failed_at, d.cancelled_at, r.display_name,
                CASE WHEN d.channel='PUSH' THEN 'appareil' ELSE d.destination END AS destination
            FROM communication_deliveries d
            JOIN communication_messages m ON m.id=d.message_id AND m.school_id=d.school_id
            LEFT JOIN communication_recipients r ON r.id=d.recipient_id AND r.school_id=d.school_id AND r.message_id=d.message_id
            WHERE d.message_id=:m AND d.school_id=:s ORDER BY r.display_name NULLS LAST, d.channel LIMIT 2000"""), params).mappings().all()

    def select_communication_deliveries_2(self, params):
        return self.connection.execute(text('SELECT status, channel, estimated_segments, attempts FROM communication_deliveries WHERE id=:id AND school_id=:sid FOR UPDATE'), params).mappings().first()

    def count_audit_events(self, params):
        return self.connection.execute(text("SELECT count(*) FROM audit_events WHERE entity_id=:id AND action='COMMUNICATION_DELIVERY_RETRIED'"), params).scalar_one()

    def update_communication_deliveries(self, params):
        return self.connection.execute(text("""UPDATE communication_deliveries SET status='QUEUED', attempts=0, next_attempt_at=NULL, last_error_code=NULL, failed_at=NULL,
                wallet_state=CASE WHEN channel='SMS' AND estimated_segments IS NOT NULL THEN 'RESERVED' ELSE wallet_state END
                WHERE id=:id AND school_id=:sid AND status='FAILED_PERMANENT'"""), params)

    def select_communication_templates(self, params):
        return self.connection.execute(text('SELECT id,code,label,channel,body,enabled,version,updated_at FROM communication_templates WHERE school_id=:sid ORDER BY label'), params).mappings().all()

    def insert_communication_templates(self, params):
        return self.connection.execute(text('''INSERT INTO communication_templates(school_id,code,label,channel,body) VALUES(:sid,:code,:label,:ch,:body)
            ON CONFLICT(school_id,code,channel) DO UPDATE SET label=EXCLUDED.label,body=EXCLUDED.body,updated_at=now(),version=communication_templates.version+1 RETURNING id,version'''), params).mappings().one()
