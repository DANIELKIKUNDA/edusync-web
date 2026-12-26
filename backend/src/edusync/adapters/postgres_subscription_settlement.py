"""The payment of a subscription on PostgreSQL."""
from __future__ import annotations

from sqlalchemy import text


class PostgresSettlementBook:
    def __init__(self, connection):
        self.connection = connection

    def _run(self, sql: str, **params):
        return self.connection.execute(text(sql), params)

    def payment(self, payment_id):
        return self._run("SELECT * FROM saas_payments WHERE id=:id FOR UPDATE", id=payment_id).mappings().first()

    def invoice(self, invoice_id):
        return self._run("SELECT * FROM saas_invoices WHERE id=:id FOR UPDATE", id=invoice_id).mappings().one()

    def confirm_payment(self, payment_id):
        self._run("""UPDATE saas_payments SET status='SUCCEEDED',confirmed_at=now(),last_provider_update_at=now(),
        failure_code=NULL,failure_message=NULL,version=version+1,updated_at=now() WHERE id=:id""", id=payment_id)

    def save_invoice(self, invoice_id, *, paid_total, status):
        self._run("UPDATE saas_invoices SET paid_total=:paid,status=:status,version=version+1,updated_at=now() WHERE id=:id",
                  paid=paid_total, status=status, id=invoice_id)

    def subscription(self, subscription_id):
        return self._run("SELECT * FROM saas_subscriptions WHERE id=:id FOR UPDATE", id=subscription_id).mappings().first()

    def extend(self, subscription, *, start, end, modules_until, reason):
        self._run("""UPDATE saas_subscriptions SET status='ACTIVE',current_period_start=:start,
                current_period_end=:end,next_billing_on=:end,version=version+1,updated_at=now() WHERE id=:id""", start=start, end=end, id=subscription["id"])
        self._run("""UPDATE saas_entitlements SET status='ACTIVE',ends_at=:end,
                version=version+1,updated_at=now(),reason=:reason WHERE subscription_id=:id AND status IN ('ACTIVE','SUSPENDED')""",
                  end=modules_until, reason=reason, id=subscription["id"])

    def record_activation(self, subscription, *, actor_user_id, reason):
        self._run("""INSERT INTO saas_subscription_events(subscription_id,school_id,actor_user_id,
                    from_status,to_status,reason,correlation_id) VALUES(:id,:school,:actor,:old,'ACTIVE',:reason,gen_random_uuid())""",
                  id=subscription["id"], school=subscription["school_id"], actor=actor_user_id, old=subscription["status"], reason=reason)
