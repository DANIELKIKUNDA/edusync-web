"""PostgreSQL side of the cash desk ports (finance_checkout/ports), all on the connection of one tenant transaction."""
from __future__ import annotations

import json
from decimal import Decimal
from uuid import UUID

from sqlalchemy import text

from edusync.modules.finance_checkout.domain.tender import PayableCharge, RecordedLine, RecordedTender


def _uuid(value) -> UUID:
    return UUID(str(value))


class PostgresTenderLedger:
    def __init__(self, conn, school_id: UUID, checkout):
        self.conn, self.school_id, self.checkout = conn, school_id, checkout

    def lock_key(self, key):
        self.conn.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k,0))"), {"k": f"tender-with-fund:{self.school_id}:{key}"})

    def recorded(self, *, payment_key, fund_key):
        row = self.conn.execute(text("""SELECT p.id payment_id,p.amount payment_amount,p.enrollment_id,p.currency,p.payment_mode,p.payment_reference,
              f.amount fund_amount,f.id fund_id,f.currency fund_currency,f.enrollment_id fund_enrollment_id,f.mode fund_mode,f.reference fund_reference
              FROM finance_payments p LEFT JOIN finance_advance_funds f ON f.school_id=p.school_id AND f.idempotency_key=:fk
              WHERE p.school_id=:sid AND p.idempotency_key=:pk"""),
            {"sid": str(self.school_id), "pk": payment_key, "fk": fund_key}).mappings().first()
        if not row:
            return None
        charges = self.conn.execute(text("SELECT charge_id FROM finance_payment_allocations WHERE school_id=:sid AND payment_id=:pid"),
                                    {"sid": str(self.school_id), "pid": str(row["payment_id"])}).all()
        payment = RecordedLine(_uuid(row["enrollment_id"]), Decimal(str(row["payment_amount"])), row["currency"], row["payment_mode"],
                               row["payment_reference"])
        fund = RecordedLine(_uuid(row["fund_enrollment_id"]), Decimal(str(row["fund_amount"])), row["fund_currency"], row["fund_mode"],
                            row["fund_reference"]) if row["fund_id"] else None
        return RecordedTender(payment, frozenset(_uuid(c[0]) for c in charges), fund)

    def payable_for_update(self, enrollment_id):
        self.conn.execute(text("SELECT id FROM finance_charges WHERE school_id=:sid AND enrollment_id=:eid AND status='ACTIVE' FOR UPDATE"),
                          {"sid": str(self.school_id), "eid": str(enrollment_id)}).all()
        return [PayableCharge(_uuid(r["id"]), r["currency"], Decimal(str(r["remaining"]))) for r in self.checkout.charges(self.school_id, enrollment_id)]


class CheckoutPaymentDesk:
    def __init__(self, actor, checkout):
        self.actor, self.checkout = actor, checkout

    def collect(self, tender, amount, key):
        a = self.actor
        return self.checkout.collect(a.school_id, a.user_id, a.membership_id, tender.enrollment_id, list(tender.charge_ids), amount, tender.currency,
                                     key, False, mode=tender.mode, reference=tender.reference)


class CheckoutAdvanceFundDesk:
    def __init__(self, actor, funds):
        self.actor, self.funds = actor, funds

    def receive(self, tender, amount, key):
        a = self.actor
        return self.funds.receive(a.school_id, user_id=a.user_id, membership_id=a.membership_id, enrollment_id=tender.enrollment_id, amount=amount,
                                  currency=tender.currency, mode=tender.mode, reference=tender.reference, idempotency_key=key)


class PostgresAuditTrail:
    def __init__(self, conn, actor):
        self.conn, self.actor = conn, actor

    def record(self, action, entity_type, entity_id, facts):
        self.conn.execute(text("""INSERT INTO audit_events(school_id,actor_user_id,membership_id,action,entity_type,entity_id,source,new_json)
              VALUES(:sid,:uid,:mid,:a,:et,:eid,'WEB',CAST(:n AS jsonb))"""),
            {"sid": str(self.actor.school_id), "uid": str(self.actor.user_id), "mid": str(self.actor.membership_id), "a": action, "et": entity_type,
             "eid": str(entity_id), "n": json.dumps(facts, default=str)})

    def change(self, action, entity_type, entity_id, old, new, reason=None):
        """Same trail, with what was there before and the reason given."""
        self.conn.execute(text("""INSERT INTO audit_events(school_id,actor_user_id,membership_id,action,entity_type,entity_id,source,old_json,new_json)
              VALUES(:sid,:uid,:mid,:a,:et,:eid,'WEB',CAST(:o AS jsonb),CAST(:n AS jsonb))"""),
            {"sid": str(self.actor.school_id), "uid": str(self.actor.user_id), "mid": str(self.actor.membership_id), "a": action, "et": entity_type, "eid": str(entity_id),
             "o": None if old is None else json.dumps(old, default=str), "n": json.dumps({**new, **({"reason": reason} if reason else {})}, default=str)})
