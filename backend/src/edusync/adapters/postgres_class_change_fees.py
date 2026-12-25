"""The fees of a pupil who changes class, in PostgreSQL. The line of a month is kept, so its payments and receipts stay on it."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

from edusync.adapters.postgres_advance_funds import PostgresAdvanceFundsRepository
from edusync.adapters.postgres_fee_schedules import PostgresFeeScheduleRepository
from edusync.adapters.postgres_financial_decisions import PostgresFinancialDecisionsRepository
from edusync.modules.finance_fee_tracking.domain.class_change import Owed, Price

REFERENCE = "CHANGEMENT_CLASSE"


class PostgresClassChangeFees:
    def __init__(self, conn: Connection, *, school_id: UUID, enrollment_id: UUID, event_id: UUID, change: date, actor_user_id: UUID):
        self.conn, self.school_id, self.enrollment_id = conn, school_id, enrollment_id
        self.event_id, self.change, self.user_id = event_id, change, actor_user_id
        self.schedules = PostgresFeeScheduleRepository(conn)
        self._priced: dict[str, dict] = {}

    def _run(self, sql: str, **params):
        return self.conn.execute(text(sql), {"s": str(self.school_id), "e": str(self.enrollment_id), **params})

    def owed(self) -> list[Owed]:
        rows = self._run("""SELECT c.id,coalesce(s.fee_type_id,c.fee_type_id) AS fee,s.period_code,c.due_date,c.currency,c.status,
              c.paid_amount+coalesce((SELECT sum(r.amount) FROM finance_charge_regularizations r WHERE r.charge_id=c.id),0) AS settled
            FROM finance_charges c LEFT JOIN fee_schedules s ON s.id=c.schedule_id WHERE c.school_id=:s AND c.enrollment_id=:e
            ORDER BY c.due_date NULLS FIRST,c.id FOR UPDATE OF c""").mappings()
        return [Owed(str(r["id"]), str(r["fee"]), r["period_code"], r["due_date"], r["settled"], r["currency"], r["status"] == "ACTIVE") for r in rows]

    def prices(self) -> list[Price]:
        self._priced = {str(p["schedule_id"]): p for p in self.schedules.priced_schedules(self.school_id, self.enrollment_id)}
        return [Price(k, str(p["fee_type_id"]), p["period_code"], p["due"], p["cur"]) for k, p in self._priced.items() if p["claimed"] and p["due"]]

    def paid(self, charge_id):
        return self._run("SELECT paid_amount FROM finance_charges WHERE id=:c AND school_id=:s", c=charge_id).scalar_one()

    def net(self, schedule_id):
        return self._priced[schedule_id]["net"]

    def forget_change(self, charge_id):
        for (decision,) in self._run("SELECT id FROM finance_decisions WHERE school_id=:s AND charge_id=:c AND reference=:r AND status='ACTIVE'", c=charge_id, r=REFERENCE).all():
            why = "Nouveau changement de classe"
            PostgresAdvanceFundsRepository(self.conn).close_decision_credits(self.school_id, decision, user_id=self.user_id, reason=why)
            self._run("UPDATE finance_decisions SET status='CANCELLED',cancelled_by=:u,cancelled_at=now(),cancel_reason=:r WHERE id=:d AND school_id=:s",
                      u=str(self.user_id), r=why, d=decision)

    def reprice(self, charge_id, schedule_id, net: Decimal):
        p = self._priced[schedule_id]
        self._run("DELETE FROM finance_charge_lifecycle_states WHERE charge_id=:c AND school_id=:s", c=charge_id)
        self._run("""UPDATE finance_charges SET schedule_id=:sc,label=:label,currency=:cur,net_amount=:net,gross_amount=:gross,discount_percent=:pct,
              discount_amount=:disc,due_date=:due,period_label=:pl,period_order=:po,sequence_group=:sg,sequence_order=:so,tariff_id=:t,status='ACTIVE',
              updated_at=now() WHERE id=:c AND school_id=:s""", c=charge_id, sc=schedule_id, **{**self.schedules.terms_of(p), "net": net})

    def lower(self, charge_id, amount: Decimal):
        self._run("""INSERT INTO finance_decisions(school_id,enrollment_id,charge_id,decision_type,currency,amount,reason,effective_date,created_by,
              scope_type,scope_ref,value_type,value_amount,priority,cumulative,reference,model)
            SELECT :s,:e,c.id,'DISCOUNT',c.currency,:a,:r,c.due_date,:u,'CHARGE',CAST(c.id AS text),'FIXED',:a,0,true,:ref,'DESKTOP' FROM finance_charges c WHERE c.id=:c""",
                  c=charge_id, a=amount, r=f"Changement de classe le {self.change:%d/%m/%Y} : prix de la nouvelle classe", u=str(self.user_id), ref=REFERENCE)

    def stop(self, charge_id):
        self._run("""INSERT INTO finance_charge_lifecycle_states(charge_id,school_id,event_id,effective_on,reason) VALUES(:c,:s,:v,:d,'CLASS_CHANGE')
            ON CONFLICT (charge_id) DO UPDATE SET event_id=EXCLUDED.event_id,effective_on=EXCLUDED.effective_on,reason=EXCLUDED.reason""",
                  c=charge_id, v=str(self.event_id), d=self.change)
        self._run("UPDATE finance_charges SET status='CANCELLED' WHERE id=:c AND school_id=:s", c=charge_id)

    def add(self, schedule_id):
        self.schedules.generate_charges_for_enrollment(self.school_id, self.enrollment_id, only_schedule_id=UUID(schedule_id))

    def settle(self):
        PostgresFinancialDecisionsRepository(self.conn).recalculate(self.school_id, self.enrollment_id)
