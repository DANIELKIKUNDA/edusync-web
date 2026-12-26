"""SQL of school_router.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text



class PostgresSchoolSubscriptionDesk:
    def __init__(self, connection):
        self.connection = connection

    def select_saas_subscriptions(self, params):
        return self.connection.execute(text("""SELECT s.id,s.status,s.billing_cycle,s.current_period_start,s.current_period_end,
            s.next_billing_on,s.grace_days,s.auto_renew,s.version,p.name AS plan_name,p.description AS plan_description,
            v.amount,v.currency,v.trial_days FROM saas_subscriptions s
            JOIN saas_plan_versions v ON v.id=s.plan_version_id JOIN saas_plans p ON p.id=v.plan_id
            WHERE s.school_id=:school AND s.status NOT IN ('CANCELLED','EXPIRED')
            ORDER BY s.created_at DESC LIMIT 1"""), params).mappings().first()

    def select_saas_entitlements(self, params):
        return self.connection.execute(text("""SELECT e.module_code,m.label,m.description,e.status,e.ends_at,e.limits
            FROM saas_entitlements e JOIN saas_modules m ON m.code=e.module_code
            WHERE e.school_id=:school AND e.subscription_id=:subscription ORDER BY m.label,m.code"""), params).mappings().all()

    def select_saas_invoices(self, params):
        return self.connection.execute(text("""SELECT id,invoice_number,status,currency,period_start,period_end,issued_at,due_at,
            subtotal,discount_total,fee_total,total,paid_total,version FROM saas_invoices
            WHERE school_id=:school AND subscription_id=:subscription ORDER BY created_at DESC LIMIT 100"""), params).mappings().all()

    def select_saas_payments(self, params):
        return self.connection.execute(text("""SELECT p.id,p.payment_reference,p.invoice_id,i.invoice_number,p.provider,p.provider_reference,
            p.channel,p.status,p.currency,p.amount,p.confirmed_at,p.created_at,p.expires_at,p.failure_message FROM saas_payments p
            JOIN saas_invoices i ON i.id=p.invoice_id
            WHERE p.school_id=:school AND i.subscription_id=:subscription ORDER BY p.created_at DESC LIMIT 100"""), params).mappings().all()



class PostgresMobilePaymentBook:
    def __init__(self, connection):
        self.connection = connection

    def invoice(self, invoice_id, school_id):
        return self.connection.execute(text("""SELECT * FROM saas_invoices WHERE id=:id AND school_id=:school FOR UPDATE"""),
                                       {"id": invoice_id, "school": school_id}).mappings().first()

    def open_payment(self, payment_id, invoice_id, school_id, request, *, provider, expires) -> None:
        self.connection.execute(text("""INSERT INTO saas_payments(id,payment_reference,invoice_id,school_id,provider,channel,status,
                    currency,amount,payer_phone_masked,expires_at) VALUES(:id,:reference,:invoice,:school,:provider,
                    'MOBILE_MONEY','CREATED',:currency,:amount,:phone,:expires)"""),
                                {"id": payment_id, "reference": request.payment_reference, "invoice": invoice_id, "school": school_id,
                                 "provider": provider, "currency": request.currency, "amount": request.amount,
                                 "phone": request.masked_phone, "expires": expires})

    def provider_unavailable(self, payment_id, message) -> None:
        self.connection.execute(text("""UPDATE saas_payments SET status='FAILED',failure_code='PROVIDER_UNAVAILABLE',
                        failure_message=:message,version=version+1,updated_at=now() WHERE id=:id"""), {"id": payment_id, "message": message[:240]})

    def asked(self, payment_id, initiation) -> None:
        self.connection.execute(text("""UPDATE saas_payments SET status='PENDING',provider_reference=:provider_reference,
                    provider_payload_sha256=:hash,last_provider_update_at=now(),version=version+1,updated_at=now()
                    WHERE id=:id"""), {"id": payment_id, "provider_reference": initiation.provider_reference, "hash": initiation.raw_sha256})
