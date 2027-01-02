"""SQL of router.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

import json

from sqlalchemy import text



def invoice_rows(invoice_id, subscription, *, number, start, end, subtotal, discount, fee, total, automatic=False) -> tuple[dict, dict]:
    """The invoice and its line, the same whether a person or EduSync issues it."""
    bill_to = {"school_id": str(subscription["school_id"]), "name": subscription["school_name"], **{k: subscription[k] for k in ("email", "phone", "address", "city", "province")}}
    return ({"id": invoice_id, "number": number, "school": subscription["school_id"], "subscription": subscription["id"], "currency": subscription["currency"],
             "start": start, "end": end, "subtotal": subtotal, "discount": discount, "fee": fee, "total": total, "bill_to": json.dumps(bill_to, ensure_ascii=False)},
            {"invoice": invoice_id, "description": f"Abonnement EduSync — {subscription['plan_name']}", "amount": subtotal,
             "metadata": json.dumps({"plan_version_id": str(subscription["plan_version_id"]), **({"automatic": True} if automatic else {})})})


class PostgresSubscriptionsAdminDesk:
    def __init__(self, connection):
        self.connection = connection

    def select_saas_modules(self):
        return self.connection.execute(text("SELECT code,label,description,status,dependencies,version FROM saas_modules ORDER BY status,code")).mappings()

    def select_saas_plans(self):
        return self.connection.execute(text("""SELECT p.id,p.code,p.name,p.description,p.status,p.public_offer,p.version,
          count(v.id) AS version_count FROM saas_plans p LEFT JOIN saas_plan_versions v ON v.plan_id=p.id
          GROUP BY p.id ORDER BY lower(p.name),p.code""")).mappings()

    def select_saas_plans_2(self, params):
        return self.connection.execute(text("SELECT 1 FROM saas_plans WHERE id=:id"), params).first()

    def select_saas_plan_versions(self, params):
        return self.connection.execute(text("""SELECT v.*,coalesce(array_agg(m.module_code ORDER BY m.module_code)
            FILTER (WHERE m.module_code IS NOT NULL),'{}') AS module_codes FROM saas_plan_versions v
            LEFT JOIN saas_plan_modules m ON m.plan_version_id=v.id WHERE v.plan_id=:id
            GROUP BY v.id ORDER BY v.version DESC,v.billing_cycle,v.currency"""), params).mappings()

    def insert_saas_plans(self, params):
        return self.connection.execute(text("""INSERT INTO saas_plans(id,code,name,description,public_offer)
                    VALUES(:id,:code,:name,:description,:public) RETURNING id,code,name,description,status,public_offer,version,created_at"""), params).mappings().one()

    def select_saas_plans_3(self, params):
        return self.connection.execute(text("SELECT 1 FROM saas_plans WHERE id=:id AND status<>'RETIRED'"), params).first()

    def select_saas_modules_2(self, params):
        return self.connection.execute(text("SELECT code FROM saas_modules WHERE code=ANY(:codes) AND status='ACTIVE'"), params).scalars()

    def select_saas_plan_versions_2(self, params):
        return self.connection.execute(text("SELECT coalesce(max(version),0)+1 FROM saas_plan_versions WHERE plan_id=:id"), params).scalar_one()

    def insert_saas_plan_versions(self, params):
        return self.connection.execute(text("""INSERT INTO saas_plan_versions(id,plan_id,version,billing_cycle,currency,amount,trial_days,grace_days,effective_from)
          VALUES(:id,:plan,:version,:cycle,:currency,:amount,:trial,:grace,:effective) RETURNING *"""), params).mappings().one()

    def insert_saas_plan_modules(self, params):
        return self.connection.execute(text("INSERT INTO saas_plan_modules(plan_version_id,module_code) VALUES(:id,:code)"), params)

    def update_saas_plan_versions(self, params):
        return self.connection.execute(text("""UPDATE saas_plan_versions SET status='PUBLISHED' WHERE id=:id AND status='DRAFT'
          RETURNING plan_id,version,billing_cycle,currency,amount"""), params).mappings().first()

    def update_saas_plans(self, params):
        return self.connection.execute(text("UPDATE saas_plans SET status='ACTIVE',version=version+1,updated_at=now() WHERE id=:id"), params)

    def select_saas_subscriptions(self, params, *, where):
        return self.connection.execute(text(f"""SELECT s.*,sc.name AS school_name,p.name AS plan_name,v.amount,v.currency
          FROM saas_subscriptions s JOIN schools sc ON sc.id=s.school_id JOIN saas_plan_versions v ON v.id=s.plan_version_id
          JOIN saas_plans p ON p.id=v.plan_id WHERE {' AND '.join(where)} ORDER BY s.updated_at DESC,s.id LIMIT :limit"""), params).mappings()

    def select_saas_plan_versions_3(self, params):
        return self.connection.execute(text("""SELECT billing_cycle,grace_days,status FROM saas_plan_versions
          WHERE id=:id"""), params).mappings().first()

    def select_schools(self, params):
        return self.connection.execute(text("SELECT 1 FROM schools WHERE id=:id"), params).first()

    def insert_saas_subscriptions(self, params):
        return self.connection.execute(text("""INSERT INTO saas_subscriptions(id,school_id,plan_version_id,billing_cycle,status,current_period_start,current_period_end,next_billing_on,grace_days,auto_renew)
          VALUES(:id,:school,:plan,:cycle,:status,:start,:end,:next,:grace,:renew) RETURNING *"""), params).mappings().one()

    def insert_saas_subscription_events(self, params):
        return self.connection.execute(text("""INSERT INTO saas_subscription_events(subscription_id,school_id,actor_user_id,to_status,reason,correlation_id,idempotency_key)
          VALUES(:id,:school,:actor,:status,:reason,:correlation,:key)"""), params)

    def insert_saas_entitlements(self, params):
        return self.connection.execute(text("""INSERT INTO saas_entitlements(school_id,subscription_id,module_code,source,status,ends_at,limits,reason)
          SELECT :school,:subscription,module_code,'PLAN','ACTIVE',CAST(:ends AS timestamptz),limits,:reason FROM saas_plan_modules WHERE plan_version_id=:plan
          ON CONFLICT (school_id,module_code) WHERE status='ACTIVE' DO NOTHING"""), params)

    def select_saas_subscriptions_2(self, params):
        return self.connection.execute(text("SELECT * FROM saas_subscriptions WHERE id=:id FOR UPDATE"), params).mappings().first()

    def update_saas_subscriptions(self, params):
        return self.connection.execute(text("""UPDATE saas_subscriptions SET status=:status,version=:new_version,updated_at=now(),
          cancelled_at=CASE WHEN :cancelled THEN now() ELSE NULL END,cancellation_reason=CASE WHEN :cancelled THEN :reason ELSE NULL END
          WHERE id=:id AND version=:expected"""), params)

    def update_saas_entitlements(self, params):
        return self.connection.execute(text("UPDATE saas_entitlements SET status=:status,version=version+1,updated_at=now(),reason=:reason WHERE subscription_id=:id AND status IN ('ACTIVE','SUSPENDED')"), params)

    def insert_saas_subscription_events_2(self, params):
        return self.connection.execute(text("""INSERT INTO saas_subscription_events(subscription_id,school_id,actor_user_id,from_status,to_status,reason,correlation_id,idempotency_key)
          VALUES(:id,:school,:actor,:old,:new,:reason,:correlation,:key)"""), params)

    def select_saas_invoices(self, params, *, where):
        return self.connection.execute(text(f"""SELECT i.*,s.name AS school_name,
            (SELECT count(*) FROM saas_invoice_reminders r WHERE r.invoice_id=i.id AND r.people>0) AS reminders,
            (SELECT max(r.sent_at) FROM saas_invoice_reminders r WHERE r.invoice_id=i.id AND r.people>0) AS reminded_at FROM saas_invoices i
            JOIN schools s ON s.id=i.school_id WHERE {' AND '.join(where)}
            ORDER BY i.created_at DESC,i.id LIMIT :limit"""), params).mappings()

    def select_saas_payments(self, params, *, where):
        return self.connection.execute(text(f"""SELECT p.*,i.invoice_number,s.name AS school_name FROM saas_payments p
            JOIN saas_invoices i ON i.id=p.invoice_id JOIN schools s ON s.id=p.school_id
            WHERE {' AND '.join(where)} ORDER BY p.created_at DESC,p.id LIMIT :limit"""), params).mappings()

    def select_saas_subscriptions_3(self):
        return self.connection.execute(text("""SELECT sc.code AS school_code,sc.name AS school_name,s.status AS subscription_status,
            p.name AS plan_name,s.billing_cycle,s.current_period_start,s.current_period_end,
            coalesce(sum(i.total),0) AS invoiced,coalesce(sum(i.paid_total),0) AS paid,v.currency
            FROM saas_subscriptions s JOIN schools sc ON sc.id=s.school_id
            JOIN saas_plan_versions v ON v.id=s.plan_version_id JOIN saas_plans p ON p.id=v.plan_id
            LEFT JOIN saas_invoices i ON i.subscription_id=s.id
            GROUP BY sc.code,sc.name,s.status,p.name,s.billing_cycle,s.current_period_start,s.current_period_end,v.currency
            ORDER BY lower(sc.name),sc.code LIMIT 10000""")).mappings().all()

    def select_saas_subscriptions_4(self, params):
        return self.connection.execute(text("""SELECT s.*,v.amount,v.currency,p.name AS plan_name,sc.name AS school_name,
                    sc.email,sc.phone,sc.address,sc.city,sc.province FROM saas_subscriptions s
                    JOIN saas_plan_versions v ON v.id=s.plan_version_id JOIN saas_plans p ON p.id=v.plan_id
                    JOIN schools sc ON sc.id=s.school_id WHERE s.id=:id AND s.status NOT IN ('CANCELLED','EXPIRED') FOR UPDATE OF s"""), params).mappings().first()

    def select_action(self):
        return self.connection.execute(text("SELECT 'EDS-'||to_char(CURRENT_DATE,'YYYY')||'-'||lpad(nextval('saas_invoice_number_seq')::text,8,'0')")).scalar_one()

    def insert_saas_invoices(self, params):
        return self.connection.execute(text("""INSERT INTO saas_invoices(id,invoice_number,school_id,subscription_id,status,currency,
                    period_start,period_end,issued_at,due_at,subtotal,discount_total,fee_total,total,bill_to_snapshot)
                    VALUES(:id,:number,:school,:subscription,'ISSUED',:currency,:start,:end,now(),now()+(:days||' days')::interval,
                    :subtotal,:discount,:fee,:total,CAST(:bill_to AS jsonb)) RETURNING *"""), params).mappings().one()

    def insert_saas_invoice_lines(self, params):
        return self.connection.execute(text("""INSERT INTO saas_invoice_lines(invoice_id,description,quantity,unit_price,line_total,metadata)
                    VALUES(:invoice,:description,1,:amount,:amount,CAST(:metadata AS jsonb))"""), params)

    def select_saas_invoices_2(self, params):
        return self.connection.execute(text("SELECT * FROM saas_invoices WHERE id=:id FOR UPDATE"), params).mappings().first()

    def insert_saas_payments(self, params):
        return self.connection.execute(text("""INSERT INTO saas_payments(id,payment_reference,invoice_id,school_id,provider,
                    provider_reference,channel,status,currency,amount,confirmed_at)
                    VALUES(:id,:reference,:invoice,:school,:provider,:provider_reference,'MANUAL','SUCCEEDED',:currency,:amount,now()) RETURNING *"""), params).mappings().one()

    def update_saas_invoices(self, params):
        return self.connection.execute(text("""UPDATE saas_invoices SET paid_total=:paid,status=:status,version=version+1,updated_at=now()
                    WHERE id=:id"""), params)

    def update_saas_subscriptions_2(self, params):
        return self.connection.execute(text("""UPDATE saas_subscriptions SET status='ACTIVE',current_period_start=:start,
                            current_period_end=:end,next_billing_on=:end,version=version+1,updated_at=now()
                            WHERE id=:id RETURNING version"""), params).scalar_one()

    def update_saas_entitlements_2(self, params):
        return self.connection.execute(text("""UPDATE saas_entitlements SET status='ACTIVE',ends_at=:ends,version=version+1,
                            updated_at=now(),reason='Paiement intégral confirmé' WHERE subscription_id=:id AND status IN ('ACTIVE','SUSPENDED')"""), params)

    def insert_saas_subscription_events_3(self, params):
        return self.connection.execute(text("""INSERT INTO saas_subscription_events(subscription_id,school_id,actor_user_id,
                                from_status,to_status,reason,correlation_id,idempotency_key) VALUES(:id,:school,:actor,:old,'ACTIVE',
                                :reason,:correlation,:key)"""), params)
