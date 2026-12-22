"""SQL of lifecycle.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text



class PostgresSubscriptionLifecycleDesk:
    def __init__(self, connection):
        self.connection = connection

    def select_run_once(self, params):
        return self.connection.execute(text("SELECT pg_try_advisory_xact_lock(:key)"), params).scalar()

    def update_saas_invoices(self, params):
        return self.connection.execute(text("""UPDATE saas_invoices SET status='OVERDUE',version=version+1,updated_at=now()
            WHERE status='ISSUED' AND paid_total=0 AND due_at::date<:today RETURNING id"""), params).all()

    def update_saas_payments(self):
        return self.connection.execute(text("""UPDATE saas_payments SET status='EXPIRED',failure_code='TIMEOUT',
            failure_message='Délai de confirmation dépassé',last_provider_update_at=now(),version=version+1,updated_at=now()
            WHERE status IN ('CREATED','PENDING') AND expires_at IS NOT NULL AND expires_at<now() RETURNING id""")).all()

    def select_saas_subscriptions(self):
        return self.connection.execute(text("""SELECT id,school_id,status,current_period_end,grace_days,version
            FROM saas_subscriptions WHERE status NOT IN ('CANCELLED','EXPIRED','SUSPENDED') FOR UPDATE""")).mappings().all()

    def update_saas_subscriptions(self, params):
        return self.connection.execute(text("""UPDATE saas_subscriptions SET status=:status,version=version+1,updated_at=now()
                WHERE id=:id AND version=:version"""), params)

    def update_saas_entitlements(self, params):
        return self.connection.execute(text("""UPDATE saas_entitlements SET status=:status,version=version+1,updated_at=now(),
                reason=:reason WHERE subscription_id=:id AND status IN ('ACTIVE','SUSPENDED')"""), params)

    def insert_saas_subscription_events(self, params):
        return self.connection.execute(text("""INSERT INTO saas_subscription_events(subscription_id,school_id,from_status,to_status,reason)
                VALUES(:id,:school,:old,:new,'Politique automatique d’échéance')"""), params)
