"""Receipts in PostgreSQL. Reading (PostgresReceiptReader) and the printing queue (PostgresPrintQueue) never share a class."""
from __future__ import annotations

from uuid import UUID

from sqlalchemy import text

from edusync.modules.documents.application.identity import apply_document_preferences
from edusync.modules.finance_checkout.domain.receipts import STATES
from edusync.modules.finance_checkout.ports.receipts import QueuedReceipt

_TODAY = "(date_trunc('day', now() AT TIME ZONE 'Africa/Lubumbashi') AT TIME ZONE 'Africa/Lubumbashi')"
_OWN = " AND (CAST(:cashier AS uuid) IS NULL OR p.actor_user_id=CAST(:cashier AS uuid))"

_BASKET_LINES = """SELECT bp.line_no,p.id payment_id,p.receipt_number,p.amount,p.currency,p.enrollment_id,s.last_name,s.middle_name,s.first_name,c.label class_label,
          (SELECT coalesce(json_agg(json_build_object('label',coalesce(fc.period_label,fc.label),'amount',a.amount::text) ORDER BY fc.period_order NULLS LAST,fc.label),'[]'::json)
          FROM finance_payment_allocations a JOIN finance_charges fc ON fc.id=a.charge_id WHERE a.payment_id=p.id AND a.school_id=p.school_id) allocations
          FROM finance_family_basket_payments bp JOIN finance_payments p ON p.id=bp.payment_id AND p.school_id=bp.school_id
          JOIN enrollments e ON e.id=p.enrollment_id JOIN students s ON s.id=e.student_id JOIN school_classes c ON c.id=e.class_id
          WHERE bp.school_id=:sid AND bp.basket_id=:id ORDER BY bp.line_no"""

# users is readable by the tenant role only for the caller's own row (privacy): another cashier's name comes from PlatformCashiers.
_FACTS = """SELECT p.id,p.school_id,p.receipt_number,p.amount,p.currency,p.created_at,p.actor_user_id,p.payment_mode,p.payment_reference,u.full_name cashier,
          m.civility cashier_civility,m.id cashier_membership_id,
          s.last_name,s.middle_name,s.first_name,s.matricule,s.gender,f.display_name family_name,c.label class_label,y.label academic_year
          FROM finance_payments p LEFT JOIN users u ON u.id=p.actor_user_id
          LEFT JOIN school_memberships m ON m.school_id=p.school_id AND m.user_id=p.actor_user_id
          LEFT JOIN enrollments e ON e.id=p.enrollment_id LEFT JOIN students s ON s.id=e.student_id LEFT JOIN families f ON f.id=s.family_id
          LEFT JOIN school_classes c ON c.id=e.class_id LEFT JOIN academic_years y ON y.id=e.academic_year_id
          WHERE p.school_id=:sid AND p.id=:pid"""

_FEES = """SELECT coalesce(fc.period_label,fc.label) AS label,fc.label AS fee_label,fc.period_label,fc.periodicity,fc.sequence_order,to_char(fc.due_date,'MM/YYYY') AS period_value,a.amount FROM finance_payment_allocations a
          JOIN finance_charges fc ON fc.id=a.charge_id WHERE a.school_id=:sid AND a.payment_id=:pid ORDER BY fc.period_order NULLS LAST,fc.label"""

_ARTICLES = """SELECT pr.label||' × '||trim(to_char(ps.quantity,'FM999999990.###')) AS label,ps.total AS amount FROM finance_product_sales ps
          JOIN school_products pr ON pr.id=ps.product_id WHERE ps.school_id=:sid AND ps.payment_id=:pid"""

_QUEUE = """FROM finance_receipt_print_jobs j JOIN finance_payments p ON p.id=j.payment_id LEFT JOIN enrollments e ON e.id=p.enrollment_id
          LEFT JOIN students s ON s.id=e.student_id WHERE j.school_id=:sid""" + _OWN


def _copies(conn, school_id, payment_id) -> int:
    return int(conn.execute(text("SELECT count(*) FROM finance_receipt_prints WHERE school_id=:sid AND payment_id=:pid"),
                            {"sid": str(school_id), "pid": str(payment_id)}).scalar_one())


class PostgresReceiptReader:
    def __init__(self, conn, school_id: UUID):
        self.conn, self.school_id = conn, school_id

    def _rows(self, sql, **params):
        return self.conn.execute(text(sql), {"sid": str(self.school_id), **params}).mappings()

    def cashier_of(self, payment_id):
        row = self._rows("SELECT actor_user_id FROM finance_payments WHERE school_id=:sid AND id=:pid", pid=str(payment_id)).first()
        return UUID(str(row["actor_user_id"])) if row and row["actor_user_id"] else None

    def facts(self, payment_id):
        pid = str(payment_id)
        payment = self._rows(_FACTS, pid=pid).first()
        if not payment:
            return None
        out = {**payment, "lines": [dict(r) for sql in (_FEES, _ARTICLES) for r in self._rows(sql, pid=pid)]}
        advance = self._rows("SELECT amount,target_summary FROM finance_advance_allocations WHERE school_id=:sid AND payment_id=:pid", pid=pid).first()
        if advance:
            out.update(advance_amount=advance["amount"], advance_target=advance["target_summary"])
        return out

    def copies(self, payment_id):
        return _copies(self.conn, self.school_id, payment_id)

    def settings(self):
        from edusync.adapters.postgres_finance_checkout import PostgresFinanceCheckoutRepository
        return PostgresFinanceCheckoutRepository(self.conn).print_settings(self.school_id)

    def letterhead(self):
        row = self._rows("""SELECT s.id,s.name,s.phone,s.email,s.address,s.city,s.province,b.logo_object_key
              FROM schools s LEFT JOIN school_branding b ON b.school_id=s.id WHERE s.id=:sid""").first()
        return apply_document_preferences(self.conn, {**row, "id": str(row["id"])}) if row else {"name": "École"}

    def basket(self, basket_id):
        head = self._rows("SELECT id,family_id,totals_json,created_at,line_count FROM finance_family_baskets WHERE school_id=:sid AND id=:id", id=str(basket_id)).first()
        if not head:
            return None
        as_text = {"payment_id", "enrollment_id", "amount"}
        return {"basket_id": str(head["id"]), "family_id": str(head["family_id"]), "totals": head["totals_json"], "created_at": head["created_at"].isoformat(),
                "lines": [{k: str(v) if k in as_text else v for k, v in r.items()} for r in self._rows(_BASKET_LINES, id=str(basket_id))]}

    def queue(self, *, cashier_id, status, words, limit, offset):
        who = {"cashier": str(cashier_id) if cashier_id else None}
        counts = {r["status"]: int(r["total"]) for r in self._rows("SELECT j.status,count(*) total " + _QUEUE + " GROUP BY j.status", **who)}
        older = self._rows("SELECT count(*) n " + _QUEUE + " AND j.status='PENDING' AND j.queued_at < " + _TODAY, **who).one()["n"]
        search = "".join(f" AND strpos(lower(concat_ws(' ',p.receipt_number,s.last_name,s.middle_name,s.first_name)),:q{i})>0" for i in range(len(words)))
        rows = self._rows("""SELECT j.payment_id,j.status,j.queued_at,j.printed_at,j.failed_at,j.failure_reason,j.attempts,p.receipt_number,p.amount,p.currency,
              p.actor_user_id,concat_ws(' ',s.last_name,s.middle_name,s.first_name) student """ + _QUEUE + search +
            " AND (:status='ALL' OR j.status=:status) ORDER BY j.queued_at DESC,j.payment_id LIMIT :limit OFFSET :offset",
            **who, status=status, limit=limit + 1, offset=offset, **{f"q{i}": w.lower() for i, w in enumerate(words)}).all()
        return {"older_pending": int(older), "counts": {s: counts.get(s, 0) for s in STATES}, "items": [dict(r) for r in rows[:limit]],
                "has_more": len(rows) > limit}


class PlatformCashiers:
    """Through the platform role: the tenant role cannot read other users' rows."""

    def __init__(self, platform_db):
        self.platform_db = platform_db

    def find(self, user_id, school_id):
        with self.platform_db.platform_transaction() as conn:
            return conn.execute(text("""SELECT u.full_name,m.civility FROM users u
                  LEFT JOIN school_memberships m ON m.user_id=u.id AND m.school_id=:sid WHERE u.id=:id"""),
                {"id": str(user_id), "sid": str(school_id)}).mappings().first()


_MARK = {
    "PRINTED": "printed_at=now(),printed_by=:uid,failed_at=NULL,failure_reason=NULL,attempts=attempts+CASE WHEN status='SUBMITTED' THEN 0 ELSE 1 END",
    "SUBMITTED": "failed_at=NULL,failure_reason=NULL,attempts=attempts+1",
    "FAILED": "failed_at=now(),failure_reason=:reason,attempts=attempts+1",
    "PENDING": "failed_at=NULL,failure_reason=NULL",
}


class PostgresPrintQueue:
    def __init__(self, conn, school_id: UUID, user_id: UUID):
        self.conn, self.school_id, self.user_id = conn, school_id, user_id

    def for_update(self, payment_id):
        row = self.conn.execute(text("""SELECT j.status,p.actor_user_id FROM finance_receipt_print_jobs j JOIN finance_payments p ON p.id=j.payment_id
              WHERE j.school_id=:sid AND j.payment_id=:pid FOR UPDATE OF j"""), {"sid": str(self.school_id), "pid": str(payment_id)}).mappings().first()
        return QueuedReceipt(row["status"], UUID(str(row["actor_user_id"]))) if row else None

    def copies(self, payment_id):
        return _copies(self.conn, self.school_id, payment_id)

    def record_copy(self, payment_id):
        self.conn.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k,0))"), {"k": f"receipt-print:{payment_id}"})
        ids = {"sid": str(self.school_id), "pid": str(payment_id)}
        n = int(self.conn.execute(text("SELECT coalesce(max(copy_no),0) FROM finance_receipt_prints WHERE school_id=:sid AND payment_id=:pid"), ids).scalar_one()) + 1
        self.conn.execute(text("INSERT INTO finance_receipt_prints(school_id,payment_id,copy_no,kind,printed_by) VALUES(:sid,:pid,:n,:k,:u)"),
                          {**ids, "n": n, "k": "ORIGINAL" if n == 1 else "DUPLICATA", "u": str(self.user_id)})
        return n

    def mark(self, payment_id, status, reason=None):
        self.conn.execute(text(f"UPDATE finance_receipt_print_jobs SET status=:status,{_MARK[status]},updated_at=now() WHERE school_id=:sid AND payment_id=:pid"),
                          {"status": status, "uid": str(self.user_id), "reason": reason, "sid": str(self.school_id), "pid": str(payment_id)})

    def submit_previous_days(self, cashier_id):
        return int(self.conn.execute(text("""UPDATE finance_receipt_print_jobs j SET status='SUBMITTED',updated_at=now() FROM finance_payments p
              WHERE p.id=j.payment_id AND j.school_id=:sid AND j.status='PENDING' AND j.queued_at < """ + _TODAY + _OWN),
            {"sid": str(self.school_id), "cashier": str(cashier_id) if cashier_id else None}).rowcount)
