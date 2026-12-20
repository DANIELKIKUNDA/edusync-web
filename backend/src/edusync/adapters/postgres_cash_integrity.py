"""N3-B — payment and cash-desk integrity, copied from the Desktop golden master.

Desktop reference: app/db/operations.py (EduSync École Offline 0.11.0-rc.1)
  * reverse_payment (225-287): ANNULATION / REMBOURSEMENT, reason >= 3 characters, only a valid payment, refused when the
    cash day is closed; the payment stops counting (charges become payable again) and a SORTIE is booked.
  * record_expense (518-553): category, reason >= 3, amount > 0, CDF / USD, refused when the cash day is closed.
  * close_cash_day (555-579): snapshot per currency (entries, outflows, net); idempotent when already closed.
  * reopen_cash_day (581-598): reason >= 5 characters, only today's closed day.
  * daily_financial_report (737-748): totals per currency and detail per source / direction / currency.
Web transposition (owner decision 2026-10-15, G-ROLE-1 / G-CAI-4):
  * individual cash sessions per cashier are kept; the school's cash day is closed globally on top of them, once every
    individual session of that day is closed, by the superior authority (finance.cash.day.close), reopened likewise;
  * a cashier corrects only his own payment while his session is open (finance.payments.reverse); any other payment
    needs the superior authority (finance.payments.reverse.supervisor);
  * nothing is updated nor deleted on a payment: the reversal is an append-only row (finance_payment_reversals).
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

from edusync.modules.finance_cash.domain.money import money

class PostgresCashIntegrityRepository:
    def __init__(self, connection: Connection):
        self.c = connection

    # ---------- school cash day ----------
    def day_row(self, school_id: UUID, day: date) -> dict[str, Any] | None:
        r = self.c.execute(text("SELECT * FROM finance_cash_days WHERE school_id=:s AND business_date=:d"), {"s": school_id, "d": day}).mappings().first()
        return dict(r) if r else None

    def require_day_open(self, school_id: UUID, day: date) -> None:
        row = self.day_row(school_id, day)
        if row and row["status"] == "CLOSED":
            raise ValueError("La journée de caisse de l'école est clôturée. Seule l'autorité supérieure peut la rouvrir.")

    def today(self) -> date:
        return self.c.execute(text("SELECT CURRENT_DATE")).scalar_one()

    def require_session_of_today(self, business_date: date) -> None:
        """Owner 2026-11-27: a cashier forgot to close yesterday's session — this morning's payments went into it, dated
        yesterday. No money goes into the session of a past day any more: close it, then open today's. An operation
        made offline on that day and replayed later is still accepted there (its device moment proves it); a device
        that does not send the moment yet (older version) is never refused for it."""
        if business_date >= self.today():
            return
        from edusync.shared.infrastructure.replay import is_replay, made_at
        if is_replay():
            moment = made_at()
            if moment is None:
                return
            made_day = self.c.execute(text("SELECT CAST(CAST(:t AS timestamptz) AS date)"), {"t": moment}).scalar_one()
            if made_day <= business_date:
                return
        raise ValueError(f"Votre caisse du {business_date:%d/%m/%Y} est encore ouverte : clôturez-la d'abord, puis ouvrez la caisse d'aujourd'hui.")

    # ---------- daily report (Desktop daily_financial_report / cash_day_summary) ----------
    def session_operations(self, school_id: UUID, session_id: UUID) -> list[dict[str, Any]]:
        """Operations of ONE cash session (2026-10-25, « exporter la caisse »): the movements its theoretical balance is made
        of — receipts, advance funds received, expenses, counter-operations — same shape as day_operations."""
        rows = self.c.execute(text("""
            SELECT p.created_at, 'ENTREE' AS direction,
                   CASE WHEN EXISTS (SELECT 1 FROM finance_product_sales ps WHERE ps.payment_id=p.id) THEN 'VENTE_ARTICLE' ELSE 'PAIEMENT_ELEVE' END AS source,
                   p.amount, p.currency, p.payment_mode AS mode, p.receipt_number AS reference, NULL::text AS reason, p.actor_user_id AS user_id,
                   concat_ws(' ', st.last_name, st.middle_name, st.first_name) AS party,
                   EXISTS (SELECT 1 FROM finance_payment_reversals x WHERE x.payment_id=p.id) AS reversed,
                   CAST(p.id AS text) AS payment_id, sc.label AS class_label,
                   (SELECT string_agg(concat_ws(' / ', ch.label, ch.period_label,
                                      a.amount::text || CASE WHEN p.currency='CDF' THEN ' FC' ELSE ' USD' END),
                                      ' ; ' ORDER BY ch.due_date, ch.id)
                      FROM finance_payment_allocations a JOIN finance_charges ch ON ch.id=a.charge_id AND ch.school_id=p.school_id
                     WHERE a.payment_id=p.id) AS allocation_detail
              FROM finance_payments p LEFT JOIN enrollments e ON e.id=p.enrollment_id LEFT JOIN students st ON st.id=e.student_id
              LEFT JOIN school_classes sc ON sc.id=e.class_id AND sc.school_id=p.school_id
             WHERE p.school_id=:s AND p.cash_session_id=:cs
            UNION ALL
            SELECT e.created_at, 'SORTIE', 'DEPENSE_JOURNALIERE', e.amount, e.currency, 'CASH', coalesce(e.reference, e.label), coalesce(e.reason, e.label),
                   e.actor_user_id, e.label, false, NULL, NULL, NULL
              FROM finance_cash_expenses e WHERE e.school_id=:s AND e.cash_session_id=:cs
            UNION ALL
            SELECT r.performed_at, 'SORTIE', r.reversal_type, r.amount, r.currency, p.payment_mode, p.receipt_number, r.reason, r.performed_by, NULL, false, NULL, NULL, NULL
              FROM finance_payment_reversals r JOIN finance_payments p ON p.id=r.payment_id WHERE r.school_id=:s AND r.cash_session_id=:cs
            UNION ALL
            SELECT f.received_at, 'ENTREE', 'FONDS_ANTICIPE', f.amount, f.currency, f.mode, f.receipt_number, NULL, f.received_by, NULL, false, NULL, NULL, NULL
              FROM finance_advance_funds f WHERE f.school_id=:s AND f.origin_type='PAYMENT_ADVANCE' AND f.cash_session_id=:cs
            ORDER BY 1"""), {"s": school_id, "cs": session_id}).mappings().all()
        return [dict(r) for r in rows]

    def day_operations(self, school_id: UUID, day: date) -> list[dict[str, Any]]:
        rows = self.c.execute(text("""
            SELECT p.created_at, 'ENTREE' AS direction,
                   CASE WHEN EXISTS (SELECT 1 FROM finance_product_sales ps WHERE ps.payment_id=p.id) THEN 'VENTE_ARTICLE' ELSE 'PAIEMENT_ELEVE' END AS source,
                   p.amount, p.currency, p.payment_mode AS mode, p.receipt_number AS reference, NULL::text AS reason, u.full_name AS user_name,
                   concat_ws(' ',st.last_name,st.middle_name,st.first_name) AS party,
                   s.membership_id, p.actor_user_id AS user_id, CAST(p.id AS text) AS payment_id,
                   (SELECT string_agg(concat_ws(' · ', coalesce(ft.label, ch.label), nullif(ch.period_label, coalesce(ft.label, ch.label)),
                                     a.amount::text || CASE WHEN p.currency='CDF' THEN ' FC' ELSE ' USD' END),
                                     ' / ' ORDER BY ch.due_date, ch.id)
                      FROM finance_payment_allocations a
                      JOIN finance_charges ch ON ch.id=a.charge_id AND ch.school_id=p.school_id
                      LEFT JOIN fee_types ft ON ft.id=ch.fee_type_id AND ft.school_id=p.school_id
                     WHERE a.payment_id=p.id) AS allocation_detail,
                   EXISTS (SELECT 1 FROM finance_payment_reversals x WHERE x.payment_id=p.id) AS reversed,
                   sc.label AS class_label
              FROM finance_payments p JOIN finance_cash_sessions s ON s.id=p.cash_session_id LEFT JOIN users u ON u.id=p.actor_user_id
              LEFT JOIN enrollments en ON en.id=p.enrollment_id LEFT JOIN students st ON st.id=en.student_id
              LEFT JOIN school_classes sc ON sc.id=en.class_id AND sc.school_id=p.school_id
             WHERE p.school_id=:s AND s.business_date=:d
            UNION ALL
            SELECT e.created_at, 'SORTIE', 'DEPENSE_JOURNALIERE', e.amount, e.currency, 'CASH', coalesce(e.reference, e.label), coalesce(e.reason, e.label),
                   u.full_name, e.label, s.membership_id, e.actor_user_id, NULL, ft.label, false, NULL
              FROM finance_cash_expenses e JOIN finance_cash_sessions s ON s.id=e.cash_session_id LEFT JOIN users u ON u.id=e.actor_user_id
              LEFT JOIN fee_types ft ON ft.id=e.fee_type_id AND ft.school_id=e.school_id
             WHERE e.school_id=:s AND s.business_date=:d
            UNION ALL
              SELECT r.performed_at, 'SORTIE', r.reversal_type, r.amount, r.currency, p.payment_mode, p.receipt_number, r.reason, u.full_name, NULL, NULL, r.performed_by, NULL, NULL, false, NULL
              FROM finance_payment_reversals r JOIN finance_payments p ON p.id=r.payment_id LEFT JOIN users u ON u.id=r.performed_by
             WHERE r.school_id=:s AND r.business_date=:d
            UNION ALL
              SELECT f.received_at, 'ENTREE', 'FONDS_ANTICIPE', f.amount, f.currency, f.mode, f.receipt_number, NULL, u.full_name, NULL, s.membership_id, f.received_by, NULL, NULL, false, NULL
              FROM finance_advance_funds f JOIN finance_cash_sessions s ON s.id=f.cash_session_id LEFT JOIN users u ON u.id=f.received_by
             WHERE f.school_id=:s AND f.origin_type='PAYMENT_ADVANCE' AND s.business_date=:d
            UNION ALL
              SELECT c.performed_at, 'SORTIE', 'RESTITUTION_FONDS_ANTICIPE', c.amount, f.currency, f.mode, coalesce(f.receipt_number, f.reference), c.reason, u.full_name, NULL, NULL, c.performed_by, NULL, NULL, false, NULL
              FROM finance_advance_fund_closures c JOIN finance_advance_funds f ON f.id=c.fund_id LEFT JOIN users u ON u.id=c.performed_by
             WHERE c.school_id=:s AND c.business_date=:d AND c.closure_type IN ('ANNULATION','REMBOURSEMENT')
            ORDER BY 1"""), {"s": school_id, "d": day}).mappings().all()
        return [dict(r) for r in rows]

    def day_by_fee(self, school_id: UUID, day: date) -> list[dict[str, Any]]:
        """Owner, 2026-11-22: « dans le rapport il faut très bien spécifier » the fees: per currency and fee, the money
        received (receipts minus cancellations, attributed through the payment allocations), the money taken out (expenses
        by the fee they name, « Non précisé » otherwise) and the balance. Same movements as the day totals."""
        rows = self.c.execute(text("""
          WITH p AS (SELECT p.id, p.currency, p.amount,
                            EXISTS (SELECT 1 FROM finance_product_sales ps WHERE ps.payment_id=p.id) AS sale,
                            COALESCE((SELECT sum(a.amount) FROM finance_payment_allocations a WHERE a.payment_id=p.id),0) AS allocated
                       FROM finance_payments p JOIN finance_cash_sessions s ON s.id=p.cash_session_id
                      WHERE p.school_id=:s AND s.business_date=:d),
          mv AS (
            SELECT p.currency, COALESCE(ft.label, fc.label) AS fee, a.amount AS entry, 0::numeric AS outflow
              FROM p JOIN finance_payment_allocations a ON a.payment_id=p.id JOIN finance_charges fc ON fc.id=a.charge_id
              LEFT JOIN fee_types ft ON ft.id=fc.fee_type_id
            UNION ALL
            SELECT p.currency, CASE WHEN p.sale THEN 'Ventes d’articles' ELSE 'Avance non encore affectée' END, p.amount-p.allocated, 0 FROM p WHERE p.amount<>p.allocated
            UNION ALL
            SELECT f.currency, 'Fonds anticipés', f.amount, 0 FROM finance_advance_funds f JOIN finance_cash_sessions s ON s.id=f.cash_session_id
             WHERE f.school_id=:s AND f.origin_type='PAYMENT_ADVANCE' AND s.business_date=:d
            UNION ALL
            SELECT r.currency, COALESCE(ft.label, fc.label), -a.amount*r.amount/NULLIF(op.amount,0), 0
              FROM finance_payment_reversals r JOIN finance_payments op ON op.id=r.payment_id
              JOIN finance_payment_allocations a ON a.payment_id=op.id JOIN finance_charges fc ON fc.id=a.charge_id LEFT JOIN fee_types ft ON ft.id=fc.fee_type_id
             WHERE r.school_id=:s AND r.business_date=:d
            UNION ALL
            SELECT r.currency, CASE WHEN EXISTS (SELECT 1 FROM finance_product_sales ps WHERE ps.payment_id=op.id) THEN 'Ventes d’articles' ELSE 'Avance non encore affectée' END,
                   -(op.amount-COALESCE((SELECT sum(a.amount) FROM finance_payment_allocations a WHERE a.payment_id=op.id),0))*r.amount/NULLIF(op.amount,0), 0
              FROM finance_payment_reversals r JOIN finance_payments op ON op.id=r.payment_id
             WHERE r.school_id=:s AND r.business_date=:d
               AND op.amount<>COALESCE((SELECT sum(a.amount) FROM finance_payment_allocations a WHERE a.payment_id=op.id),0)
            UNION ALL
            SELECT e.currency, COALESCE(ft.label, 'Non précisé'), 0, e.amount FROM finance_cash_expenses e
              JOIN finance_cash_sessions s ON s.id=e.cash_session_id LEFT JOIN fee_types ft ON ft.id=e.fee_type_id
             WHERE e.school_id=:s AND s.business_date=:d
            UNION ALL
            SELECT f.currency, 'Fonds anticipés', 0, c.amount FROM finance_advance_fund_closures c JOIN finance_advance_funds f ON f.id=c.fund_id
             WHERE c.school_id=:s AND c.business_date=:d AND c.closure_type IN ('ANNULATION','REMBOURSEMENT'))
          SELECT currency, fee, round(sum(entry),2) AS entries, round(sum(outflow),2) AS outflows FROM mv GROUP BY currency, fee
          HAVING round(sum(entry),2)<>0 OR round(sum(outflow),2)<>0
          ORDER BY currency, sum(entry) DESC, fee"""), {"s": school_id, "d": day}).mappings().all()
        return [{"currency": r["currency"], "fee": r["fee"], "entries": str(money(r["entries"])), "outflows": str(money(r["outflows"])),
                 "balance": str(money(r["entries"]) - money(r["outflows"]))} for r in rows]

    # ---------- session figures (individual sessions keep their own expected cash) ----------
    def supervisor_reversals(self, school_id: UUID, day) -> dict[str, str]:
        rows = self.c.execute(text("""SELECT currency, COALESCE(sum(amount),0) AS amount FROM finance_payment_reversals
            WHERE school_id=:s AND business_date=COALESCE(CAST(:d AS date),CURRENT_DATE) AND cash_session_id IS NULL GROUP BY currency
            UNION ALL
            SELECT f.currency, c.amount FROM finance_advance_fund_closures c JOIN finance_advance_funds f ON f.id=c.fund_id
            WHERE c.school_id=:s AND c.business_date=COALESCE(CAST(:d AS date),CURRENT_DATE) AND c.closure_type IN ('ANNULATION','REMBOURSEMENT')"""),
            {"s": str(school_id), "d": day}).mappings().all()
        out: dict[str, Decimal] = {}
        for r in rows:
            out[str(r["currency"])] = out.get(str(r["currency"]), Decimal("0")) + money(r["amount"])
        return {k: str(v) for k, v in out.items()}
