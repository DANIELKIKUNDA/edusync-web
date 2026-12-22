"""SQL of platform_router.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text



class PostgresCommunicationsPlatformDesk:
    def __init__(self, connection):
        self.connection = connection

    def select_now(self, params):
        return self.connection.execute(text("""SELECT channel,
            max(sent_at) AS last_success,
            max(failed_at) FILTER (WHERE status='FAILED_PERMANENT') AS last_failure,
            count(*) FILTER (WHERE ((status='FAILED_PERMANENT' AND failed_at > now() - interval '15 minutes')
                             OR (status='FAILED_RETRYABLE' AND last_attempt_at > now() - interval '15 minutes'))
                             AND coalesce(last_error_code, '') <> ALL(:recipient)) AS failed_15m,
            count(*) FILTER (WHERE ((status='FAILED_PERMANENT' AND failed_at > now() - interval '15 minutes')
                             OR (status='FAILED_RETRYABLE' AND last_attempt_at > now() - interval '15 minutes'))
                             AND last_error_code = ANY(:recipient)) AS failed_15m_recipient,
            count(*) FILTER (WHERE sent_at > now() - interval '15 minutes') AS sent_15m,
            count(*) FILTER (WHERE status IN ('QUEUED','FAILED_RETRYABLE','PROCESSING')) AS backlog,
            count(*) FILTER (WHERE status='FAILED_RETRYABLE') AS retrying,
            count(*) FILTER (WHERE status='FAILED_PERMANENT' AND failed_at > now() - interval '7 days') AS dead_7d,
            extract(epoch FROM now() - min(created_at) FILTER (WHERE status IN ('QUEUED','FAILED_RETRYABLE')))::int AS oldest_due_seconds
        FROM communication_deliveries GROUP BY channel"""), params).mappings().all()

    def select_communication_deliveries(self):
        return self.connection.execute(text("""SELECT DISTINCT ON (channel) channel, last_error_code, last_error_detail FROM communication_deliveries
            WHERE status IN ('FAILED_PERMANENT','FAILED_RETRYABLE') AND last_error_code IS NOT NULL
            ORDER BY channel, coalesce(failed_at, last_attempt_at) DESC NULLS LAST""")).mappings()

    def select_communication_deliveries_2(self):
        return self.connection.execute(text("""SELECT channel, status, count(*) n FROM communication_deliveries
            WHERE created_at >= now() - interval '24 hours' GROUP BY channel, status""")).mappings()

    def select_communication_deliveries_3(self):
        return self.connection.execute(text("""SELECT DISTINCT ON (d.channel) d.channel, d.status, d.last_error_code, d.sent_at, d.created_at, d.provider_message_id
            FROM communication_deliveries d JOIN communication_messages m ON m.id=d.message_id
            WHERE m.idempotency_key LIKE 'provider-test:%' ORDER BY d.channel, d.created_at DESC""")).mappings()

    def count_communication_deliveries(self):
        return self.connection.execute(text("""SELECT count(*) FILTER (WHERE status IN ('QUEUED','FAILED_RETRYABLE')) due,
                count(*) FILTER (WHERE status='PROCESSING') processing,
                count(*) FILTER (WHERE status='FAILED_RETRYABLE') retrying,
                count(*) FILTER (WHERE status='FAILED_PERMANENT' AND failed_at >= now() - interval '7 days') dead_7d,
                count(*) FILTER (WHERE status='FAILED_PERMANENT' AND failed_at >= now() - interval '15 minutes') failed_15m,
                min(created_at) FILTER (WHERE status IN ('QUEUED','FAILED_RETRYABLE')) oldest_due
            FROM communication_deliveries""")).mappings().one()

    def count_communication_messages(self):
        return self.connection.execute(text("""SELECT count(*) FROM communication_messages WHERE dispatched_at IS NULL
            AND created_at >= now() - interval '7 days'""")).scalar_one()

    def count_provider_receipts(self):
        return self.connection.execute(text("SELECT count(*) FROM provider_receipts WHERE applied_at IS NULL")).scalar_one()

    def select_communication_deliveries_4(self, params, *, where):
        return self.connection.execute(text(f"""SELECT d.id, d.channel, d.status, d.provider_code, d.destination, d.attempts, d.created_at, d.last_attempt_at,
                d.next_attempt_at, d.sent_at, d.delivered_at, d.failed_at, d.last_error_code, d.school_id, s.name AS school_name,
                m.kind, m.template_code
            FROM communication_deliveries d LEFT JOIN communication_messages m ON m.id=d.message_id LEFT JOIN schools s ON s.id=d.school_id
            WHERE {' AND '.join(where)} ORDER BY d.created_at DESC, d.id DESC LIMIT :n"""), params).mappings().all()

    def select_outbox_events(self, params):
        return self.connection.execute(text("""SELECT d.*, s.name AS school_name, m.kind, m.template_code, m.correlation_id AS message_correlation_id,
                m.recipient_count, m.created_at AS message_created_at, m.dispatched_at,
                (SELECT o.id FROM outbox_events o WHERE o.aggregate_id=d.message_id AND o.event_type='COMMUNICATION_REQUESTED' ORDER BY o.created_at LIMIT 1) AS outbox_id,
                (SELECT o.correlation_id FROM outbox_events o WHERE o.aggregate_id=d.message_id AND o.event_type='COMMUNICATION_REQUESTED' ORDER BY o.created_at LIMIT 1) AS outbox_correlation_id
            FROM communication_deliveries d LEFT JOIN communication_messages m ON m.id=d.message_id LEFT JOIN schools s ON s.id=d.school_id
            WHERE d.id=:id"""), params).mappings().first()

    def select_communication_deliveries_5(self, params):
        return self.connection.execute(text("""SELECT status, count(*) n FROM communication_deliveries WHERE message_id=:m GROUP BY status"""), params).mappings().all()

    def select_audit_events(self, params):
        return self.connection.execute(text("""SELECT occurred_at, reason FROM audit_events WHERE entity_id=:id AND action IN
            ('PLATFORM_MESSAGING_DELIVERY_RETRIED','COMMUNICATION_DELIVERY_RETRIED') ORDER BY occurred_at DESC LIMIT 10"""), params).mappings().all()

    def select_audit_events_2(self, params):
        return self.connection.execute(text("""SELECT 1 FROM audit_events WHERE action='PLATFORM_MESSAGING_DELIVERY_RETRIED' AND entity_id=:id AND idempotency_key=:k"""), params).first()

    def select_communication_deliveries_6(self, params):
        return self.connection.execute(text("SELECT status, channel FROM communication_deliveries WHERE id=:id"), params).mappings().first()

    def select_communication_deliveries_7(self, params):
        return self.connection.execute(text("SELECT status, channel FROM communication_deliveries WHERE id=:id FOR UPDATE"), params).mappings().one()

    def update_communication_deliveries(self, params):
        return self.connection.execute(text("""UPDATE communication_deliveries SET status='QUEUED', attempts=0, next_attempt_at=NULL, last_error_code=NULL,
            last_error_detail=NULL, failed_at=NULL WHERE id=:id AND status='FAILED_PERMANENT' AND channel IN ('EMAIL','PUSH')"""), params)

    def wallets(self, params, *, where, low):
        base = f"""SELECT s.id AS school_id, s.name, s.code, s.status, coalesce(w.balance,0) balance, coalesce(w.reserved,0) reserved,
                coalesce(cs.sms_enabled,false) sms_enabled, coalesce(cs.sms_low_balance_threshold,50) threshold,
                coalesce((SELECT sum(l.quantity) FROM school_sms_ledger l WHERE l.school_id=s.id AND l.movement_type='CONSUMPTION'
                          AND l.created_at >= now() - interval '30 days'),0) consumed_30d,
                (SELECT max(l.created_at) FROM school_sms_ledger l WHERE l.school_id=s.id AND l.movement_type='TOPUP') last_topup_at
            FROM schools s LEFT JOIN school_sms_wallets w ON w.school_id=s.id LEFT JOIN communication_settings cs ON cs.school_id=s.id
            WHERE {' AND '.join(where)}"""
        if low:
            base = f"SELECT * FROM ({base}) x WHERE x.sms_enabled AND x.balance - x.reserved <= x.threshold"
        return self.connection.execute(text(base + " ORDER BY name, school_id LIMIT :n"), params).mappings().all()

    def select_school_sms_wallets(self):
        return self.connection.execute(text("""SELECT coalesce(sum(balance),0) balance, coalesce(sum(reserved),0) reserved, count(*) FILTER (WHERE balance>0) funded
            FROM school_sms_wallets""")).mappings().one()

    def select_schools(self, params):
        return self.connection.execute(text("""SELECT s.name, coalesce(w.balance,0) balance, coalesce(w.reserved,0) reserved FROM schools s
            LEFT JOIN school_sms_wallets w ON w.school_id=s.id WHERE s.id=:s"""), params).mappings().first()

    def select_school_sms_ledger(self, params):
        return self.connection.execute(text("""SELECT l.id, l.movement_type, l.direction, l.quantity, l.balance_after, l.reserved_after, l.reference, l.reason,
                l.source_type, l.provider_cost, l.provider_cost_currency, l.commercial_price, l.commercial_currency, l.created_at, u.full_name AS actor
            FROM school_sms_ledger l LEFT JOIN users u ON u.id=l.actor_user_id WHERE l.school_id=:s
            ORDER BY l.created_at DESC, l.id DESC LIMIT :n"""), params).mappings().all()

    def select_schools_2(self, params):
        return self.connection.execute(text("SELECT 1 FROM schools WHERE id=:s"), params).first()

    def select_school_sms_ledger_2(self, params):
        return self.connection.execute(text("SELECT 1 FROM school_sms_ledger WHERE school_id=:s AND idempotency_key=:k"), params).first()

    def select_school_sms_wallets_2(self, params):
        return self.connection.execute(text("SELECT coalesce(balance,0) b, coalesce(reserved,0) r FROM school_sms_wallets WHERE school_id=:s"), params).mappings().first()

    def select_users(self, params):
        return self.connection.execute(text("SELECT id, email, full_name FROM users WHERE id=:u"), params).mappings().one()

    def select_push_subscriptions(self, params):
        return self.connection.execute(text("""SELECT 1 FROM push_subscriptions WHERE user_id=:u AND school_id IS NULL
                AND revoked_at IS NULL AND token_ciphertext IS NOT NULL LIMIT 1"""), params).first()

    def select_communication_deliveries_8(self, params):
        return self.connection.execute(text("""SELECT id, channel, status, last_error_code, attempts, sent_at, provider_message_id IS NOT NULL AS provider_proof
            FROM communication_deliveries WHERE message_id=:m AND school_id IS NULL"""), params).mappings().all()
