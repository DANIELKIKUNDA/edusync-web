"""PostgreSQL side of the command « encaisser le panier famille », on the connection of one tenant transaction."""
from __future__ import annotations

import json
from uuid import UUID, uuid4

from sqlalchemy import text

from edusync.adapters.postgres_payment_ledger import PostgresPaymentLedger
from edusync.adapters.postgres_receipts import PostgresReceiptReader
from edusync.modules.finance_checkout.ports.repositories import RecordedBasket


class PostgresFamilyBasketLedger:
    def __init__(self, payments: PostgresPaymentLedger):
        self.payments, self.checkout, self.conn = payments, payments.checkout, payments.conn
        self.school_id, self.user_id = payments.school_id, payments.user_id

    def lock_key(self, key):
        self.checkout._lock_idempotency_key(self.school_id, "family-basket:" + key)

    def recorded(self, key):
        row = self.conn.execute(text("SELECT id,request_sha256 FROM finance_family_baskets WHERE school_id=:sid AND idempotency_key=:k"),
                                {"sid": str(self.school_id), "k": key}).mappings().first()
        return RecordedBasket(UUID(str(row["id"])), row["request_sha256"]) if row else None

    def pupils_of_family(self, family_id, enrollment_ids):
        rows = self.conn.execute(text("""SELECT e.id FROM enrollments e JOIN students s ON s.id=e.student_id AND s.school_id=e.school_id
              WHERE e.school_id=:sid AND s.family_id=:fid AND e.id=ANY(CAST(:ids AS uuid[]))"""),
            {"sid": str(self.school_id), "fid": str(family_id), "ids": sorted(str(i) for i in enrollment_ids)}).all()
        return {UUID(str(r[0])) for r in rows}

    def open_session(self):
        return self.payments.open_session()

    def save(self, basket, payment_ids, *, session_id, key):
        sid, basket_id = str(self.school_id), uuid4()
        self.conn.execute(text("""INSERT INTO finance_family_baskets(id,school_id,family_id,idempotency_key,request_sha256,cash_session_id,actor_user_id,line_count,totals_json)
              VALUES(:id,:sid,:fid,:k,:h,:cs,:uid,:n,CAST(:t AS jsonb))"""),
            {"id": str(basket_id), "sid": sid, "fid": str(basket.family_id), "k": key, "h": basket.fingerprint, "cs": str(session_id),
             "uid": str(self.user_id), "n": len(payment_ids), "t": json.dumps({k: str(v) for k, v in basket.totals().items()})})
        for number, payment_id in enumerate(payment_ids, start=1):
            self.conn.execute(text("INSERT INTO finance_family_basket_payments(basket_id,school_id,line_no,payment_id) VALUES(:b,:sid,:n,:p)"),
                              {"b": str(basket_id), "sid": sid, "n": number, "p": str(payment_id)})
        return basket_id

    def read(self, basket_id):
        return PostgresReceiptReader(self.conn, self.school_id).basket(basket_id)
