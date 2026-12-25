"""The messages to send, seen by the communications worker: dispatch, claim, outcome, receipts."""
from __future__ import annotations

from sqlalchemy import text


class PostgresDeliveryQueue:
    def __init__(self, connection):
        self.connection = connection

    def next_message_to_dispatch(self):
        return self.connection.execute(text("""
                SELECT o.id AS event_id, m.id, m.school_id, m.kind, m.channels, m.sms_segments_reserved, m.body
                FROM outbox_events o JOIN communication_messages m ON m.id=o.aggregate_id
                WHERE o.event_type='COMMUNICATION_REQUESTED' AND m.dispatched_at IS NULL
                ORDER BY o.created_at, o.id FOR UPDATE OF m SKIP LOCKED LIMIT 1""")).mappings().first()

    def school_settings(self, params):
        return self.connection.execute(text("SELECT * FROM communication_settings WHERE school_id=:s"), params).mappings().first()

    def recipients(self, params):
        return self.connection.execute(text("""SELECT id, recipient_kind, recipient_ref, user_id, phone_e164, email, target_school_id FROM communication_recipients
                WHERE message_id=:m ORDER BY created_at, id"""), params).mappings().all()

    def push_devices(self, params):
        return self.connection.execute(text("""SELECT id FROM push_subscriptions WHERE user_id=:u AND revoked_at IS NULL
                        AND token_ciphertext IS NOT NULL AND school_id IS NOT DISTINCT FROM :s"""), params).all()

    def add_delivery(self, params):
        return self.connection.execute(text("""INSERT INTO communication_deliveries(school_id, message_id, recipient_id, channel, recipient_ref, destination,
                            status, estimated_segments, wallet_state, last_error_code, cancelled_at, queued_at)
                        VALUES (:s, :m, :r, :ch, :ref, :dest, :st, :seg, :ws, :err, :cancel, now())
                        ON CONFLICT (message_id, channel, destination) DO NOTHING"""), params)

    def reserve_sms(self, params):
        return self.connection.execute(text("""UPDATE communication_deliveries SET estimated_segments=:u, wallet_state='RESERVED'
                    WHERE message_id=:m AND channel='SMS' AND status='QUEUED'"""), params)

    def mark_dispatched(self, params):
        return self.connection.execute(text("UPDATE communication_messages SET dispatched_at=now() WHERE id=:m"), params)

    def next_due_delivery(self, params, *, extra):
        return self.connection.execute(text(f"""SELECT d.id, d.school_id, d.destination, d.attempts, d.channel, d.estimated_segments, d.wallet_state,
                d.recipient_id, d.message_id, m.body, m.subject, m.kind, m.template_code, m.link_path, m.correlation_id,
                r.display_name, r.secret_ciphertext, r.target_school_id, s.enabled, s.sms_enabled, s.email_enabled, s.push_enabled
            FROM communication_deliveries d
            JOIN communication_messages m ON m.id=d.message_id
            LEFT JOIN communication_recipients r ON r.id=d.recipient_id
            LEFT JOIN communication_settings s ON s.school_id=d.school_id
            WHERE (d.status IN ('QUEUED','FAILED_RETRYABLE') OR (d.status='PROCESSING' AND d.locked_until<now()))
              AND (d.next_attempt_at IS NULL OR d.next_attempt_at<=now())
              AND (d.locked_until IS NULL OR d.locked_until<now()) {extra}
              AND (d.school_id IS NULL OR EXISTS (SELECT 1 FROM schools sc WHERE sc.id=d.school_id AND sc.status='ACTIVE'))
            ORDER BY d.created_at, d.id FOR UPDATE OF d SKIP LOCKED LIMIT 1"""), params).mappings().first()

    def lease(self, params):
        return self.connection.execute(text("""UPDATE communication_deliveries SET processing_token=:token, locked_until=now()+(:lease||' seconds')::interval,
            status='PROCESSING', last_attempt_at=now(), first_attempt_at=coalesce(first_attempt_at, now()) WHERE id=:id"""), params)

    def school_name(self, params):
        return self.connection.execute(text("SELECT name FROM schools WHERE id=:s"), params).scalar_one_or_none()

    def attachments(self, params):
        return self.connection.execute(text("SELECT file_name, content_type, data FROM communication_attachments WHERE message_id=:m ORDER BY created_at, id"), params).all()

    def push_token(self, params):
        return self.connection.execute(text("SELECT id, token_ciphertext FROM push_subscriptions WHERE id=:id AND revoked_at IS NULL"), params).mappings().first()

    def set_wallet_state(self, params):
        return self.connection.execute(text("UPDATE communication_deliveries SET wallet_state=:w WHERE id=:id"), params)

    def wipe_secret(self, params):
        return self.connection.execute(text("""UPDATE communication_recipients SET secret_ciphertext=NULL WHERE id=:r AND NOT EXISTS (
            SELECT 1 FROM communication_deliveries d WHERE d.recipient_id=:r AND d.status IN ('QUEUED','PROCESSING','FAILED_RETRYABLE'))"""), params)

    def mark_sent(self, params):
        return self.connection.execute(text("""UPDATE communication_deliveries SET status='SENT', attempts=:a, sent_at=now(), provider_message_id=:pm,
                provider_code=:pc, segments_billed=CASE WHEN channel='SMS' THEN estimated_segments END,
                last_error_code=NULL, last_error_detail=NULL, next_attempt_at=NULL, locked_until=NULL, processing_token=NULL
                WHERE id=:id AND processing_token=:t"""), params).rowcount

    def push_used(self, params):
        return self.connection.execute(text("UPDATE push_subscriptions SET last_used_at=now(), last_error_code=NULL WHERE id=:id"), params)

    def mark_retryable(self, params):
        return self.connection.execute(text("""UPDATE communication_deliveries SET status='FAILED_RETRYABLE', attempts=:a,
                next_attempt_at=now()+(:d||' seconds')::interval, last_error_code=:e, last_error_detail=:x, locked_until=NULL, processing_token=NULL
                WHERE id=:id AND processing_token=:t"""), params)

    def mark_failed(self, params):
        return self.connection.execute(text("""UPDATE communication_deliveries SET status='FAILED_PERMANENT', attempts=:a, failed_at=now(), last_error_code=:e,
            last_error_detail=:x, next_attempt_at=NULL, locked_until=NULL, processing_token=NULL WHERE id=:id AND processing_token=:t"""), params).rowcount

    def revoke_push_device(self, params):
        return self.connection.execute(text("""UPDATE push_subscriptions SET revoked_at=coalesce(revoked_at, now()), revoked_reason=coalesce(revoked_reason, 'PROVIDER_INVALID_TOKEN'),
                    last_error_code=:e, last_error_at=now() WHERE id=:id"""), params)

    def cancel(self, params):
        return self.connection.execute(text("""UPDATE communication_deliveries SET status='CANCELLED', cancelled_at=now(), last_error_code=:e,
            locked_until=NULL, processing_token=NULL WHERE id=:id AND processing_token=:t"""), params).rowcount

    def receipt_delivered(self, params):
        return self.connection.execute(text("""UPDATE communication_deliveries SET status='DELIVERED', delivered_at=coalesce(delivered_at, now()), last_error_code=NULL
                WHERE provider_code=:p AND provider_message_id=:m AND (status='SENT' OR (status='FAILED_PERMANENT' AND last_error_code='UNDELIVERABLE'))"""), params).rowcount

    def receipt_failed(self, params):
        return self.connection.execute(text("""UPDATE communication_deliveries SET status='FAILED_PERMANENT', failed_at=now(), last_error_code=:e
                WHERE provider_code=:p AND provider_message_id=:m AND status='SENT'"""), params).rowcount

    def receipts_to_apply(self, params):
        return self.connection.execute(text("""SELECT id, provider_code, provider_message_id, provider_status, status FROM provider_receipts
            WHERE applied_at IS NULL ORDER BY received_at, id FOR UPDATE SKIP LOCKED LIMIT :n"""), params).mappings().all()

    def receipts_applied(self, params):
        return self.connection.execute(text("UPDATE provider_receipts SET applied_at=now() WHERE id = ANY(CAST(:ids AS uuid[]))"), params)
