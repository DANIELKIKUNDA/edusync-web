"""Sales of articles in PostgreSQL: the list the cashier reads (articles_on_sale) and the ledger of the command."""
from __future__ import annotations

from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import text

from edusync.adapters.postgres_payment_ledger import PostgresPaymentLedger
from edusync.modules.finance_checkout.domain.sale import Article, Sale
from edusync.modules.finance_checkout.ports.sales import RecordedSale


def _uuid(value) -> UUID | None:
    return UUID(str(value)) if value else None


def articles_on_sale(conn, school_id: UUID, search: str = "") -> list[dict]:
    word = search.strip()
    rows = conn.execute(text("""SELECT p.id,p.code,p.label,p.currency,p.unit_price,p.stock_tracking,p.enabled,
          CASE WHEN p.stock_tracking THEN coalesce(s.quantity,0) ELSE NULL END stock_quantity,
          CASE WHEN p.stock_tracking THEN coalesce(s.low_threshold,0) ELSE NULL END low_threshold
          FROM school_products p LEFT JOIN inventory_stock s ON s.school_id=p.school_id AND s.product_id=p.id
          WHERE p.school_id=:sid AND p.enabled=true AND (:raw='' OR p.code ILIKE :q OR p.label ILIKE :q)
          ORDER BY p.label LIMIT 40"""), {"sid": str(school_id), "q": f"%{word}%", "raw": word}).mappings().all()
    return [dict(r) for r in rows]


class PostgresSaleLedger:
    def __init__(self, payments: PostgresPaymentLedger):
        self.payments, self.conn = payments, payments.conn
        self.school_id, self.user_id = payments.school_id, payments.user_id

    def _run(self, sql, **params):
        return self.conn.execute(text(sql), {"sid": str(self.school_id), **params})

    def lock_key(self, key):
        self.payments.lock_key(key)         # same family of keys as the fees: one key, one entry of money

    def recorded(self, key):
        row = self._run("""SELECT s.id,s.payment_id,p.receipt_number,p.amount,p.currency,s.quantity,pr.label product_label,s.product_id,s.student_id,s.enrollment_id
              FROM finance_product_sales s JOIN finance_payments p ON p.id=s.payment_id JOIN school_products pr ON pr.id=s.product_id
              WHERE s.school_id=:sid AND p.idempotency_key=:k""", k=key).mappings().first()
        if not row:
            return None
        sale = Sale(_uuid(row["product_id"]), Decimal(str(row["quantity"])), _uuid(row["student_id"]), _uuid(row["enrollment_id"]))
        return RecordedSale(sale, {k: str(row[k]) for k in ("id", "payment_id", "receipt_number", "amount", "currency", "quantity", "product_label")})

    def open_session(self):
        return self.payments.open_session()

    def article_for_update(self, product_id):
        p = self._run("SELECT label,currency,unit_price,stock_tracking FROM school_products WHERE school_id=:sid AND id=:pid AND enabled=true FOR UPDATE",
                      pid=str(product_id)).mappings().first()
        if not p:
            return None
        stock = None
        if p["stock_tracking"]:
            stock = self._run("SELECT quantity FROM inventory_stock WHERE school_id=:sid AND product_id=:pid FOR UPDATE", pid=str(product_id)).scalar_one_or_none()
            stock = Decimal(str(stock or 0))
        return Article(p["label"], p["currency"], Decimal(str(p["unit_price"])), stock)

    def save(self, sale, article, total, *, session_id, key):
        receipt = self.payments.checkout.next_receipt_number(self.school_id)      # one receipt sequence for every cash entry
        payment_id, sale_id, product_id = uuid4(), uuid4(), str(sale.product_id)
        enrollment = str(sale.enrollment_id) if sale.enrollment_id else None
        common = {"eid": enrollment, "cs": str(session_id), "uid": str(self.user_id), "cur": article.currency, "total": total}
        self._run("""INSERT INTO finance_payments(id,school_id,enrollment_id,cash_session_id,actor_user_id,amount,currency,receipt_number,idempotency_key)
              VALUES(:id,:sid,:eid,:cs,:uid,:total,:cur,:r,:k)""", **common, id=str(payment_id), r=receipt, k=key)
        self._run("""INSERT INTO finance_product_sales(id,school_id,student_id,enrollment_id,cash_session_id,payment_id,product_id,quantity,unit_price,currency,total,actor_user_id)
              VALUES(:id,:sid,:student,:eid,:cs,:pay,:product,:q,:price,:cur,:total,:uid)""", **common, id=str(sale_id),
                  student=str(sale.student_id) if sale.student_id else None, pay=str(payment_id), product=product_id, q=sale.quantity, price=article.unit_price)
        if article.stock_tracked:
            self._run("UPDATE inventory_stock SET quantity=quantity-:q,updated_at=now(),version=version+1 WHERE school_id=:sid AND product_id=:pid",
                      q=sale.quantity, pid=product_id)
            self._run("""INSERT INTO inventory_stock_movements(id,school_id,product_id,movement_type,quantity_delta,reason,reference,actor_user_id)
                  VALUES(:id,:sid,:pid,'SALE',:delta,'Vente au guichet',:ref,:uid)""", id=str(uuid4()), pid=product_id, delta=-sale.quantity, ref=receipt,
                      uid=str(self.user_id))
        return {"id": str(sale_id), "payment_id": str(payment_id), "receipt_number": receipt}
