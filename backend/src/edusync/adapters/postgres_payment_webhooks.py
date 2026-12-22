"""SQL of payment_webhooks.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text



class PostgresPaymentWebhookDesk:
    def __init__(self, connection):
        self.connection = connection

    def update_saas_payment_webhooks(self, params):
        return self.connection.execute(text("""UPDATE saas_payment_webhooks SET processing_status='REJECTED',error_code=:code,
        processed_at=now() WHERE provider=:provider AND provider_event_id=:event"""), params)

    def insert_saas_payment_webhooks(self, params):
        return self.connection.execute(text("""INSERT INTO saas_payment_webhooks(provider,provider_event_id,signature_verified,body_sha256,
            processing_status,error_code) VALUES(:provider,:event,true,:hash,'RECEIVED',NULL)
            ON CONFLICT(provider,provider_event_id) DO NOTHING RETURNING id"""), params).scalar()

    def select_saas_payments(self, params):
        return self.connection.execute(text("""SELECT id,amount,currency,status FROM saas_payments
        WHERE provider=:provider AND provider_reference=:reference FOR UPDATE"""), params).mappings().first()

    def update_saas_payments(self, params):
        return self.connection.execute(text("""UPDATE saas_payments SET status=:status,failure_code=:code,
                failure_message=:message,last_provider_update_at=now(),version=version+1,updated_at=now() WHERE id=:id"""), params)

    def update_saas_payment_webhooks_2(self, params):
        return self.connection.execute(text("""UPDATE saas_payment_webhooks SET processing_status='PROCESSED',processed_at=now()
        WHERE provider=:provider AND provider_event_id=:event"""), params)
