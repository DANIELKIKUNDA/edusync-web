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
from decimal import Decimal, ROUND_HALF_UP
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.engine import Connection

CENT = Decimal("0.01")
SOURCE_LABELS = {"PAIEMENT_ELEVE": "Paiement élève", "VENTE_ARTICLE": "Vente article", "DEPENSE_JOURNALIERE": "Dépense",
                 "ANNULATION": "Annulation", "REMBOURSEMENT": "Remboursement", "FONDS_ANTICIPE": "Fonds anticipé",
                 "RESTITUTION_FONDS_ANTICIPE": "Restitution fonds anticipé"}


def money(v) -> Decimal:
    return Decimal(str(v or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


class SupervisorRequired(PermissionError):
    pass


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

    def day_report(self, school_id: UUID, day: date) -> dict[str, Any]:
        ops = self.day_operations(school_id, day)
        buckets: dict[str, dict[str, Decimal]] = {}
        detail: dict[tuple[str, str, str], Decimal] = {}
        for op in ops:
            b = buckets.setdefault(op["currency"], {"entries": Decimal("0"), "outflows": Decimal("0")})
            b["entries" if op["direction"] == "ENTREE" else "outflows"] += money(op["amount"])
            key = (op["source"], op["direction"], op["currency"])
            detail[key] = detail.get(key, Decimal("0")) + money(op["amount"])
        totals = [{"currency": cur, "entries": str(v["entries"]), "outflows": str(v["outflows"]), "net": str(v["entries"] - v["outflows"])}
                  for cur, v in sorted(buckets.items())]
        details = [{"source": s, "label": SOURCE_LABELS.get(s, s), "direction": d, "currency": cur, "amount": str(a)}
                   for (s, d, cur), a in sorted(detail.items())]
        row = self.day_row(school_id, day)
        sessions = self.c.execute(text("""SELECT count(*) FILTER (WHERE status='OPEN') AS open, count(*) AS total FROM finance_cash_sessions
            WHERE school_id=:s AND business_date=:d"""), {"s": school_id, "d": day}).mappings().one()
        snapshots = [dict(r) for r in self.c.execute(text("""SELECT sn.currency, sn.entries, sn.outflows, sn.net, sn.sessions, sn.closed_at, u.full_name AS closed_by_name
            FROM finance_cash_day_snapshots sn JOIN finance_cash_days d ON d.id=sn.cash_day_id LEFT JOIN users u ON u.id=sn.closed_by
            WHERE d.school_id=:s AND d.business_date=:d ORDER BY sn.closed_at, sn.currency"""), {"s": school_id, "d": day}).mappings().all()]
        return {"day": day.isoformat(), "status": row["status"] if row else "OPEN", "closed": bool(row and row["status"] == "CLOSED"),
                "closed_at": row["closed_at"] if row else None, "reopened_at": row["reopened_at"] if row else None,
                "reopen_reason": row["reopen_reason"] if row else None, "open_sessions": int(sessions["open"]), "sessions": int(sessions["total"]),
                "totals": totals, "details": details, "operations": ops, "closure_snapshots": snapshots,
                "by_fee": self.day_by_fee(school_id, day)}

    # ---------- G-CAI-1 expense ----------
    def record_expense(self, school_id: UUID, *, user_id: UUID, membership_id: UUID, category: str, amount: Decimal, currency: str,
                       reason: str, reference: str | None = None, fee_type_id: UUID | None = None) -> dict[str, Any]:
        category = (category or "").strip(); reason = (reason or "").strip(); amount = money(amount)
        fee_label = None
        if fee_type_id is not None:   # « pris dans les frais de l'État » (owner, 2026-11-22): a fee of THIS school
            fee_label = self.c.execute(text("SELECT label FROM fee_types WHERE id=:f AND school_id=:s"), {"f": fee_type_id, "s": school_id}).scalar()
            if fee_label is None:
                raise ValueError("Type de frais introuvable pour cette école")
        if not category or len(reason) < 3:
            raise ValueError("Catégorie et motif de dépense obligatoires")
        if amount <= 0 or currency not in ("CDF", "USD"):
            raise ValueError("Montant ou devise invalide")
        session = self.c.execute(text("""SELECT id, business_date FROM finance_cash_sessions WHERE school_id=:s AND membership_id=:m AND status='OPEN'
            ORDER BY opened_at DESC LIMIT 1 FOR UPDATE"""), {"s": school_id, "m": membership_id}).mappings().first()
        if not session:
            raise ValueError("Aucune caisse ouverte pour cet utilisateur")
        self.require_day_open(school_id, session["business_date"])
        self.require_session_of_today(session["business_date"])
        eid = uuid4()
        self.c.execute(text("""INSERT INTO finance_cash_expenses(id,school_id,cash_session_id,actor_user_id,label,amount,currency,category,reason,reference,fee_type_id)
            VALUES(:id,:s,:cs,:u,:l,:a,:cur,:cat,:r,:ref,:fee)"""), {"id": eid, "s": school_id, "cs": session["id"], "u": user_id, "l": category[:180],
                                                             "a": amount, "cur": currency, "cat": category[:80], "r": reason, "ref": (reference or "").strip()[:80] or None,
                                                             "fee": fee_type_id})
        self.c.execute(text("""INSERT INTO finance_cash_events(school_id,cash_session_id,actor_user_id,event_type,payload)
            VALUES(:s,:cs,:u,'EXPENSE',jsonb_build_object('expense_id',CAST(:e AS text),'amount',CAST(:a AS text),'currency',CAST(:cur AS text)))"""),
            {"s": school_id, "cs": session["id"], "u": user_id, "e": str(eid), "a": str(amount), "cur": currency})
        return {"id": str(eid), "cash_session_id": str(session["id"]), "category": category, "amount": str(amount), "currency": currency,
                "reason": reason, "reference": (reference or "").strip() or None, "fee_type_id": str(fee_type_id) if fee_type_id else None,
                "fee_label": fee_label}

    # ---------- G-REV-1 counter-operation ----------
    def reverse_payment(self, school_id: UUID, payment_id: UUID, *, user_id: UUID, membership_id: UUID, reversal_type: str, reason: str,
                        can_own: bool, can_supervisor: bool) -> dict[str, Any]:
        if reversal_type not in ("ANNULATION", "REMBOURSEMENT"):
            raise ValueError("Type de contre-opération invalide")
        reason = (reason or "").strip()
        if len(reason) < 3:
            raise ValueError("Le motif est obligatoire et doit être explicite")
        p = self.c.execute(text("""SELECT p.*, s.membership_id AS session_membership, s.status AS session_status, s.business_date
            FROM finance_payments p JOIN finance_cash_sessions s ON s.id=p.cash_session_id WHERE p.id=:id AND p.school_id=:s"""),
            {"id": payment_id, "s": school_id}).mappings().first()
        if not p:
            raise LookupError("Paiement introuvable")
        if self.c.execute(text("SELECT 1 FROM finance_payment_reversals WHERE payment_id=:id"), {"id": payment_id}).first():
            raise ValueError("Ce paiement a déjà fait l'objet d'une contre-opération")
        own = str(p["actor_user_id"]) == str(user_id) and str(p["session_membership"]) == str(membership_id) and p["session_status"] == "OPEN"
        if own and can_own:
            authority, session_id, day = "OWN", p["cash_session_id"], p["business_date"]
        elif can_supervisor:
            authority, session_id, day = "SUPERVISOR", None, self.today()
        else:
            raise SupervisorRequired("Paiement d'un autre caissier ou caisse déjà clôturée : la contre-opération relève de l'autorité supérieure")
        self.require_day_open(school_id, day)
        rid = uuid4()
        self.c.execute(text("""INSERT INTO finance_payment_reversals(id,school_id,payment_id,reversal_type,amount,currency,reason,authority,cash_session_id,business_date,performed_by)
            VALUES(:id,:s,:p,:t,:a,:cur,:r,:auth,:cs,:d,:u)"""), {"id": rid, "s": school_id, "p": payment_id, "t": reversal_type, "a": p["amount"],
                                                             "cur": p["currency"], "r": reason, "auth": authority, "cs": session_id, "d": day, "u": user_id})
        # The payment stops counting: what it settled becomes payable again (Desktop balances only count VALIDE payments).
        allocations = self.c.execute(text("SELECT charge_id, amount FROM finance_payment_allocations WHERE payment_id=:p"), {"p": payment_id}).mappings().all()
        for a in allocations:
            self.c.execute(text("UPDATE finance_charges SET paid_amount=paid_amount-:a, updated_at=now() WHERE id=:c AND school_id=:s"),
                           {"a": a["amount"], "c": a["charge_id"], "s": school_id})
        if session_id:
            self.c.execute(text("""INSERT INTO finance_cash_events(school_id,cash_session_id,actor_user_id,event_type,payload)
                VALUES(:s,:cs,:u,'REVERSAL',jsonb_build_object('payment_id',CAST(:p AS text),'type',CAST(:t AS text)))"""),
                {"s": school_id, "cs": session_id, "u": user_id, "p": str(payment_id), "t": reversal_type})
        return {"id": str(rid), "payment_id": str(payment_id), "receipt_number": p["receipt_number"], "reversal_type": reversal_type,
                "status": "ANNULE" if reversal_type == "ANNULATION" else "REMBOURSE", "amount": str(p["amount"]), "currency": p["currency"],
                "authority": authority, "business_date": day.isoformat(), "charges_reopened": len(allocations), "old": dict(p)}

    # ---------- « Corriger l'élève d'un paiement » (owner, 2026-12-12) ----------
    def reassign_payment(self, school_id: UUID, payment_id: UUID, *, user_id: UUID, to_enrollment_id: UUID, charge_ids: list[UUID],
                         reason: str, can_supervisor: bool) -> dict[str, Any]:
        """The money was received for another pupil: a counter-entry REAFFECTATION on the wrong payment and a NEW payment for
        the right pupil in the SAME session, at the SAME time, for the SAME amount — the day's totals never move (the money
        of that day is already handed over). Never a payment dated in the past from nothing: only this exact amount moves."""
        reason = (reason or "").strip()
        if len(reason) < 5:
            raise ValueError("Le motif est obligatoire : écrivez ce qui s'est passé")
        p = self.c.execute(text("""SELECT p.*, s.business_date FROM finance_payments p JOIN finance_cash_sessions s ON s.id=p.cash_session_id
            WHERE p.id=:id AND p.school_id=:s"""), {"id": payment_id, "s": school_id}).mappings().first()   # append-only: the unique counter-entry prevents a double
        if not p:
            raise LookupError("Paiement introuvable")
        if self.c.execute(text("SELECT 1 FROM finance_payment_reversals WHERE payment_id=:id"), {"id": payment_id}).first():
            raise ValueError("Ce paiement a déjà été annulé ou corrigé")
        if str(p["actor_user_id"]) != str(user_id) and not can_supervisor:
            raise SupervisorRequired("Ce paiement a été encaissé par une autre personne : la correction revient au gestionnaire")
        if str(p["enrollment_id"]) == str(to_enrollment_id):
            raise ValueError("Choisissez un autre élève que celui du paiement")
        if self.c.execute(text("SELECT 1 FROM finance_advance_allocations WHERE payment_id=:p"), {"p": payment_id}).first():
            raise ValueError("Ce paiement contient une avance sur les mois futurs : annulez-le, puis encaissez à nouveau")
        target = self.c.execute(text("SELECT id FROM enrollments WHERE id=:e AND school_id=:s"), {"e": to_enrollment_id, "s": school_id}).first()
        if not target:
            raise LookupError("Élève introuvable")
        charges = self.c.execute(text("""SELECT id, effective_net_amount AS net_amount, paid_amount + outside_cash_amount AS paid_amount, currency,
              coalesce(period_order,999) o, coalesce(sequence_order,999) q
            FROM finance_charge_effective WHERE school_id=:s AND enrollment_id=:e AND id = ANY(:ids) ORDER BY 5, 6"""),
            {"s": school_id, "e": to_enrollment_id, "ids": [str(c) for c in charge_ids]}).mappings().all()
        if not charges or len(charges) != len(set(map(str, charge_ids))):
            raise ValueError("Choisissez les frais de l'élève que ce paiement règle")
        if any(c["currency"] != p["currency"] for c in charges):
            raise ValueError("Les frais choisis ne sont pas dans la monnaie du paiement")
        left, plan = Decimal(p["amount"]), []
        for c in charges:
            room = max(Decimal(c["net_amount"]) - Decimal(c["paid_amount"]), Decimal("0"))
            take = min(room, left)
            if take > 0:
                plan.append((c["id"], take)); left -= take
        if left > 0:
            raise ValueError("Le paiement dépasse ce que cet élève doit pour les frais choisis : ajoutez un frais ou choisissez un autre élève")
        authority = "OWN" if str(p["actor_user_id"]) == str(user_id) else "SUPERVISOR"
        # 1. the wrong payment stops counting (no money leaves: REAFFECTATION, same session and day)
        self.c.execute(text("""INSERT INTO finance_payment_reversals(id,school_id,payment_id,reversal_type,amount,currency,reason,authority,cash_session_id,business_date,performed_by)
            VALUES(:id,:s,:p,'REAFFECTATION',:a,:cur,:r,:auth,:cs,:d,:u)"""), {"id": uuid4(), "s": school_id, "p": payment_id, "a": p["amount"], "cur": p["currency"],
            "r": reason, "auth": authority, "cs": p["cash_session_id"], "d": p["business_date"], "u": user_id})
        for a in self.c.execute(text("SELECT charge_id, amount FROM finance_payment_allocations WHERE payment_id=:p"), {"p": payment_id}).mappings().all():
            self.c.execute(text("UPDATE finance_charges SET paid_amount=paid_amount-:a, updated_at=now() WHERE id=:c AND school_id=:s"),
                           {"a": a["amount"], "c": a["charge_id"], "s": school_id})
        # 2. the right pupil's payment: same cash session, same time, same amount, same cashier who received the money
        from edusync.adapters.postgres_finance_checkout import PostgresFinanceCheckoutRepository
        new_id, receipt = uuid4(), PostgresFinanceCheckoutRepository(self.c).next_receipt_number(school_id)
        self.c.execute(text("""INSERT INTO finance_payments(id,school_id,enrollment_id,cash_session_id,actor_user_id,amount,currency,receipt_number,idempotency_key,
              payment_mode,payment_reference,created_at)
            VALUES(:id,:s,:e,:cs,:actor,:a,:cur,:r,:k,:mode,:ref,:at)"""), {"id": new_id, "s": school_id, "e": to_enrollment_id, "cs": p["cash_session_id"],
            "actor": p["actor_user_id"], "a": p["amount"], "cur": p["currency"], "r": receipt, "k": f"reassign:{payment_id}", "mode": p.get("payment_mode") or "CASH",
            "ref": p.get("payment_reference"), "at": p["created_at"]})
        for charge_id, amount in plan:
            self.c.execute(text("INSERT INTO finance_payment_allocations(id,school_id,payment_id,charge_id,amount) VALUES(:id,:s,:p,:c,:a)"),
                           {"id": uuid4(), "s": school_id, "p": new_id, "c": charge_id, "a": amount})
            self.c.execute(text("UPDATE finance_charges SET paid_amount=paid_amount+:a, updated_at=now() WHERE id=:c AND school_id=:s"),
                           {"a": amount, "c": charge_id, "s": school_id})
        self.c.execute(text("""INSERT INTO finance_payment_reassignments(school_id,old_payment_id,new_payment_id,from_enrollment_id,to_enrollment_id,reason,authority,performed_by)
            VALUES(:s,:o,:n,:f,:t,:r,:auth,:u)"""), {"s": school_id, "o": payment_id, "n": new_id, "f": p["enrollment_id"], "t": to_enrollment_id,
            "r": reason, "auth": authority, "u": user_id})
        return {"old_payment_id": str(payment_id), "old_receipt": p["receipt_number"], "new_payment_id": str(new_id), "new_receipt": receipt,
                "amount": str(p["amount"]), "currency": p["currency"], "business_date": p["business_date"].isoformat(), "authority": authority,
                "old": {"enrollment_id": str(p["enrollment_id"]), "receipt_number": p["receipt_number"]}}

    # ---------- G-CAI-4 global day closure / reopening ----------
    def close_day(self, school_id: UUID, *, user_id: UUID, day: date | None = None) -> tuple[dict[str, Any], bool]:
        day = day or self.today()
        row = self.c.execute(text("SELECT * FROM finance_cash_days WHERE school_id=:s AND business_date=:d FOR UPDATE"), {"s": school_id, "d": day}).mappings().first()
        if row and row["status"] == "CLOSED":
            return self.day_report(school_id, day), False          # Desktop: closing a closed day returns its summary
        open_sessions = self.c.execute(text("SELECT count(*) FROM finance_cash_sessions WHERE school_id=:s AND business_date=:d AND status='OPEN'"),
                                       {"s": school_id, "d": day}).scalar_one()
        if open_sessions:
            raise ValueError(f"Clôturez d'abord les caisses individuelles encore ouvertes ({open_sessions}) avant la clôture de la journée de l'école")
        if row is None:
            day_id = self.c.execute(text("INSERT INTO finance_cash_days(school_id,business_date) VALUES(:s,:d) RETURNING id"), {"s": school_id, "d": day}).scalar_one()
        else:
            day_id = row["id"]
        report = self.day_report(school_id, day)
        closed_at = self.c.execute(text("SELECT now()")).scalar_one()
        for t in report["totals"]:
            self.c.execute(text("""INSERT INTO finance_cash_day_snapshots(school_id,cash_day_id,currency,entries,outflows,net,sessions,closed_by,closed_at)
                VALUES(:s,:d,:cur,:e,:o,:n,:k,:u,:at)"""), {"s": school_id, "d": day_id, "cur": t["currency"], "e": t["entries"], "o": t["outflows"],
                                                        "n": t["net"], "k": report["sessions"], "u": user_id, "at": closed_at})
        self.c.execute(text("UPDATE finance_cash_days SET status='CLOSED',closed_at=:at,closed_by=:u WHERE id=:id"), {"at": closed_at, "u": user_id, "id": day_id})
        return self.day_report(school_id, day), True

    def reopen_day(self, school_id: UUID, *, user_id: UUID, reason: str) -> dict[str, Any]:
        reason = (reason or "").strip()
        if len(reason) < 5:
            raise ValueError("Un motif explicite est obligatoire pour rouvrir la caisse")
        day = self.today()
        row = self.c.execute(text("SELECT * FROM finance_cash_days WHERE school_id=:s AND business_date=:d FOR UPDATE"), {"s": school_id, "d": day}).mappings().first()
        if not row or row["status"] != "CLOSED":
            raise ValueError("La caisse du jour n'est pas clôturée")
        self.c.execute(text("UPDATE finance_cash_days SET status='OPEN',reopened_at=now(),reopened_by=:u,reopen_reason=:r WHERE id=:id"),
                       {"u": user_id, "r": reason, "id": row["id"]})
        return self.day_report(school_id, day)

    # ---------- session figures (individual sessions keep their own expected cash) ----------
    def session_reversals(self, session_id) -> dict[str, str]:
        rows = self.c.execute(text("SELECT currency, COALESCE(sum(amount),0) AS amount FROM finance_payment_reversals WHERE cash_session_id=:s GROUP BY currency"),
                              {"s": str(session_id)}).mappings().all()
        return {str(r["currency"]): str(r["amount"]) for r in rows}

    def session_advance_funds(self, session_id) -> dict[str, str]:
        rows = self.c.execute(text("SELECT currency, COALESCE(sum(amount),0) AS amount FROM finance_advance_funds WHERE cash_session_id=:s GROUP BY currency"),
                              {"s": str(session_id)}).mappings().all()
        return {str(r["currency"]): str(r["amount"]) for r in rows}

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
