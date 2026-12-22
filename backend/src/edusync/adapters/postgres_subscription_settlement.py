"""SQL of settlement.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text



class PostgresSubscriptionSettlementDesk:
    def __init__(self, connection):
        self.connection = connection

    def select_saas_payments(self, params):
        return self.connection.execute(text("SELECT * FROM saas_payments WHERE id=:id FOR UPDATE"), params).mappings().first()

    def select_saas_invoices(self, params):
        return self.connection.execute(text("SELECT * FROM saas_invoices WHERE id=:id FOR UPDATE"), params).mappings().one()

    def update_saas_payments(self, params):
        return self.connection.execute(text("""UPDATE saas_payments SET status='SUCCEEDED',confirmed_at=now(),last_provider_update_at=now(),
        failure_code=NULL,failure_message=NULL,version=version+1,updated_at=now() WHERE id=:id"""), params)

    def update_saas_invoices(self, params):
        return self.connection.execute(text("UPDATE saas_invoices SET paid_total=:paid,status=:status,version=version+1,updated_at=now() WHERE id=:id"), params)

    def select_saas_subscriptions(self, params):
        return self.connection.execute(text("SELECT * FROM saas_subscriptions WHERE id=:id FOR UPDATE"), params).mappings().first()

    def update_saas_subscriptions(self, params):
        return self.connection.execute(text("""UPDATE saas_subscriptions SET status='ACTIVE',current_period_start=:start,
                current_period_end=:end,next_billing_on=:end,version=version+1,updated_at=now() WHERE id=:id"""), params)

    def update_saas_entitlements(self, params):
        return self.connection.execute(text("""UPDATE saas_entitlements SET status='ACTIVE',ends_at=:end,
                version=version+1,updated_at=now(),reason=:reason WHERE subscription_id=:id AND status IN ('ACTIVE','SUSPENDED')"""), params)

    def insert_saas_subscription_events(self, params):
        return self.connection.execute(text("""INSERT INTO saas_subscription_events(subscription_id,school_id,actor_user_id,
                    from_status,to_status,reason,correlation_id) VALUES(:id,:school,:actor,:old,'ACTIVE',:reason,gen_random_uuid())"""), params)
