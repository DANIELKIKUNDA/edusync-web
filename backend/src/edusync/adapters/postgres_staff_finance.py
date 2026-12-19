"""N3-F — staff children finance copied from the Desktop golden master (app/db/staff_finance.py).

  * list_staff_children: per linked child (active year): finance mode, expected, settled, payroll deducted, balance, in order.
  * staff_child_open_charges: the child's charges still owed (link and active enrollment required).
  * confirm_staff_payroll_deduction: only when the child's mode is « retenue à la source »; without explicit lines every
    open charge is settled; each line <= what remains; NO payment, NO receipt, NO cash operation (accounting separation).
  * cancel_staff_noncash_settlement: reason required, only an active settlement; the charge becomes owed again.
Web mapping: the Web finance mode PAYROLL (staff_student_finance_preferences, effective today) is the Desktop
PAYROLL_DEDUCTION mode; the other Web modes (FAMILY, SCHOOL, THIRD_PARTY) are the Desktop SCHOOL_PAYMENT side.
"""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

from edusync.adapters.postgres_finance_checkout import PostgresFinanceCheckoutRepository
from edusync.adapters.charge_balance import outside_cash

CENT = Decimal("0.01")


def money(v) -> Decimal:
    return Decimal(str(v or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


class PostgresStaffFinanceRepository:
    def __init__(self, connection: Connection):
        self.c = connection
        self.checkout = PostgresFinanceCheckoutRepository(connection)

    def _link(self, school_id: UUID, staff_id: UUID, student_id: UUID) -> dict[str, Any]:
        r = self.c.execute(text("""SELECT l.id, p.responsibility_mode, p.effective_from, p.effective_until FROM staff_student_links l
              LEFT JOIN staff_student_finance_preferences p ON p.staff_student_link_id=l.id
             WHERE l.school_id=:s AND l.staff_id=:st AND l.student_id=:p AND l.active"""), {"s": school_id, "st": staff_id, "p": student_id}).mappings().first()
        if not r:
            raise ValueError("Inscription ou lien agent-enfant introuvable")
        return dict(r)

    def _enrollment(self, school_id: UUID, student_id: UUID):
        return self.c.execute(text("""SELECT e.id FROM enrollments e JOIN academic_years y ON y.id=e.academic_year_id
            WHERE e.school_id=:s AND e.student_id=:p AND e.status='VALIDATED' AND y.status='ACTIVE'"""), {"s": school_id, "p": student_id}).scalar_one_or_none()

    def _open_rows(self, school_id: UUID, enrollment_id) -> dict[str, Any]:
        rows = self.c.execute(text("""SELECT * FROM finance_charges WHERE school_id=:s AND enrollment_id=:e AND status='ACTIVE'
            ORDER BY due_date NULLS LAST, period_order NULLS LAST, created_at FOR UPDATE"""), {"s": school_id, "e": enrollment_id}).mappings().all()
        return {str(c.id): {"charge_id": str(c.id), "label": c.period_label or c.label, "currency": c.currency, "balance": c.remaining, "due_date": r.get("due_date")}
                for r, c in zip(rows, self.checkout._cash_payable(school_id, rows)) if c.remaining > 0}

    @staticmethod
    def _payroll_mode(link: dict) -> bool:
        from datetime import date
        today = date.today()
        return (link.get("responsibility_mode") == "PAYROLL" and (not link.get("effective_from") or link["effective_from"] <= today)
                and (not link.get("effective_until") or link["effective_until"] >= today))

    def children(self, school_id: UUID, staff_id: UUID) -> list[dict[str, Any]]:
        links = self.c.execute(text("""SELECT l.id AS link_id, l.student_id, s.matricule, s.last_name, s.middle_name, s.first_name, p.responsibility_mode, p.effective_from, p.effective_until
              FROM staff_student_links l JOIN students s ON s.id=l.student_id LEFT JOIN staff_student_finance_preferences p ON p.staff_student_link_id=l.id
             WHERE l.school_id=:s AND l.staff_id=:st AND l.active ORDER BY s.last_name, s.first_name"""), {"s": school_id, "st": staff_id}).mappings().all()
        out = []
        for link in links:
            enr = self._enrollment(school_id, link["student_id"])
            row = {**dict(link), "enrollment_id": str(enr) if enr else None, "finance_mode": "PAYROLL_DEDUCTION" if self._payroll_mode(dict(link)) else "SCHOOL_PAYMENT",
                   "totals": {}}
            if enr:
                for r in self.c.execute(text(f"""SELECT fc.currency, sum(fc.net_amount - finance_charge_decision_amount(fc.id)) AS expected,
                        sum(fc.paid_amount+{outside_cash('fc')}) AS settled,
                        COALESCE(sum((SELECT sum(ns.amount) FROM finance_noncash_settlements ns WHERE ns.charge_id=fc.id
                          AND NOT EXISTS (SELECT 1 FROM finance_noncash_cancellations nc WHERE nc.settlement_id=ns.id))),0) AS payroll_deducted
                      FROM finance_charges fc WHERE fc.school_id=:s AND fc.enrollment_id=:e AND fc.status='ACTIVE' GROUP BY fc.currency"""),
                        {"s": school_id, "e": enr}).mappings().all():
                    balance = max(Decimal("0"), money(r["expected"]) - money(r["settled"]))
                    row["totals"][r["currency"]] = {"expected": str(money(r["expected"])), "settled": str(money(r["settled"])),
                                                    "payroll_deducted": str(money(r["payroll_deducted"])), "balance": str(balance)}
            row["in_order"] = all(Decimal(t["balance"]) <= 0 for t in row["totals"].values())
            row["settlements"] = [dict(x) for x in self.c.execute(text("""SELECT ns.id, ns.amount, ns.currency, ns.period_label, ns.reference, ns.confirmed_at,
                    coalesce(fc.period_label, fc.label) AS charge_label, (nc.id IS NOT NULL) AS cancelled
                  FROM finance_noncash_settlements ns JOIN finance_charges fc ON fc.id=ns.charge_id
                  LEFT JOIN finance_noncash_cancellations nc ON nc.settlement_id=ns.id
                 WHERE ns.school_id=:s AND ns.staff_id=:st AND ns.student_id=:p ORDER BY ns.confirmed_at DESC"""),
                {"s": school_id, "st": staff_id, "p": link["student_id"]}).mappings().all()]
            out.append(row)
        return out

    def open_charges(self, school_id: UUID, staff_id: UUID, student_id: UUID) -> list[dict[str, Any]]:
        self._link(school_id, staff_id, student_id)
        enr = self._enrollment(school_id, student_id)
        if not enr:
            raise ValueError("Inscription ou lien agent-enfant introuvable")
        return [{**r, "balance": str(r["balance"])} for r in self._open_rows(school_id, enr).values()]

    def confirm(self, school_id: UUID, *, user_id: UUID, staff_id: UUID, student_id: UUID, allocations: list[dict] | None = None,
                reference: str | None = None, period_label: str | None = None) -> dict[str, Any]:
        link = self._link(school_id, staff_id, student_id)
        if not self._payroll_mode(link):
            raise ValueError("Activez d'abord le mode « retenue à la source » pour cet enfant")
        enr = self._enrollment(school_id, student_id)
        if not enr:
            raise ValueError("Inscription annuelle introuvable")
        open_rows = self._open_rows(school_id, enr)
        lines = allocations or [{"charge_id": cid, "amount": r["balance"]} for cid, r in open_rows.items()]
        if not lines:
            return {"settlement_ids": [], "currency_totals": {}, "total": "0"}
        ids, totals = [], {}
        for a in lines:
            cid = str(a.get("charge_id") or ""); amount = money(a.get("amount"))
            r = open_rows.get(cid)
            if not r:
                raise ValueError("Une ligne choisie n'est plus due")
            if amount <= 0 or amount > r["balance"]:
                raise ValueError("Montant de retenue supérieur au reste dû")
            sid = self.c.execute(text("""INSERT INTO finance_noncash_settlements(school_id,staff_id,student_id,enrollment_id,charge_id,amount,currency,period_label,reference,confirmed_by)
                VALUES(:s,:st,:p,:e,:c,:a,:cur,:pl,:ref,:u) RETURNING id"""), {"s": school_id, "st": staff_id, "p": student_id, "e": enr, "c": cid, "a": amount,
                                                                          "cur": r["currency"], "pl": (period_label or "").strip() or None, "ref": (reference or "").strip() or None, "u": user_id}).scalar_one()
            self.c.execute(text("UPDATE finance_charges SET paid_amount=paid_amount+:a, updated_at=now() WHERE id=:c AND school_id=:s"), {"a": amount, "c": cid, "s": school_id})
            ids.append(str(sid)); totals[r["currency"]] = str(money(totals.get(r["currency"], 0)) + amount)
        return {"settlement_ids": ids, "currency_totals": totals, "total": str(sum((Decimal(v) for v in totals.values()), Decimal("0")))}

    def cancel(self, school_id: UUID, settlement_id: UUID, *, user_id: UUID, reason: str) -> dict[str, Any]:
        reason = (reason or "").strip()
        if not reason:
            raise ValueError("Le motif d'annulation est obligatoire")
        row = self.c.execute(text("SELECT * FROM finance_noncash_settlements WHERE id=:id AND school_id=:s"), {"id": settlement_id, "s": school_id}).mappings().first()
        if not row:
            raise LookupError("Régularisation hors caisse introuvable")
        if self.c.execute(text("SELECT 1 FROM finance_noncash_cancellations WHERE settlement_id=:id"), {"id": settlement_id}).first():
            raise ValueError("Cette régularisation n'est plus active")
        self.c.execute(text("INSERT INTO finance_noncash_cancellations(school_id,settlement_id,reason,cancelled_by) VALUES(:s,:id,:r,:u)"),
                       {"s": school_id, "id": settlement_id, "r": reason, "u": user_id})
        self.c.execute(text("UPDATE finance_charges SET paid_amount=paid_amount-:a, updated_at=now() WHERE id=:c AND school_id=:s"),
                       {"a": row["amount"], "c": row["charge_id"], "s": school_id})
        return {"id": str(settlement_id), "status": "CANCELLED", "charge_id": str(row["charge_id"]), "amount": str(row["amount"])}

    # ---- « Retenues du mois » (owner, 2026-12-19): one screen, every child, one confirmation --------------------------
    def month_sheet(self, school_id: UUID, month: int | None = None) -> dict[str, Any]:
        """Every child whose agent is in « retenue à la source », with the fees of ONE month. The proposed month follows the
        last one already deducted; a month that has not started is never proposed nor accepted."""
        from datetime import date
        today = date.today()
        kids = self.c.execute(text("""SELECT DISTINCT ON (e.id) m.id staff_id, m.employee_no, m.last_name staff_last, m.middle_name staff_middle, m.first_name staff_first,
                s.id student_id, s.matricule, s.last_name, s.middle_name, s.first_name, c.label class_label, e.id enrollment_id
              FROM staff_student_links l JOIN staff_student_finance_preferences p ON p.staff_student_link_id=l.id AND p.responsibility_mode='PAYROLL'
                   AND (p.effective_from IS NULL OR p.effective_from<=:d) AND (p.effective_until IS NULL OR p.effective_until>=:d)
              JOIN staff_members m ON m.id=l.staff_id AND m.status<>'LEFT'
              JOIN students s ON s.id=l.student_id
              JOIN enrollments e ON e.student_id=s.id AND e.school_id=l.school_id AND e.status='VALIDATED'
              JOIN academic_years y ON y.id=e.academic_year_id AND y.status='ACTIVE'
              JOIN school_classes c ON c.id=e.class_id
             WHERE l.school_id=:s AND l.active ORDER BY e.id, l.id"""), {"s": school_id, "d": today}).mappings().all()
        family = self.c.execute(text("""SELECT count(DISTINCT l.student_id) FROM staff_student_links l
              JOIN enrollments e ON e.student_id=l.student_id AND e.school_id=l.school_id AND e.status='VALIDATED'
              JOIN academic_years y ON y.id=e.academic_year_id AND y.status='ACTIVE'
             WHERE l.school_id=:s AND l.active"""), {"s": school_id}).scalar_one() - len({k["student_id"] for k in kids})
        by_enrollment = {str(k["enrollment_id"]): k for k in kids}
        rows = self.c.execute(text("""SELECT fc.*, (SELECT coalesce(sum(ns.amount),0) FROM finance_noncash_settlements ns WHERE ns.charge_id=fc.id
                  AND NOT EXISTS (SELECT 1 FROM finance_noncash_cancellations nc WHERE nc.settlement_id=ns.id)) deducted
              FROM finance_charges fc WHERE fc.school_id=:s AND fc.enrollment_id=ANY(CAST(:e AS uuid[])) AND fc.status='ACTIVE'
               AND fc.periodicity='MONTHLY' AND fc.period_order IS NOT NULL ORDER BY fc.period_order, fc.label"""),
            {"s": school_id, "e": list(by_enrollment)}).mappings().all() if kids else []
        due = list(zip(rows, self.checkout._cash_payable(school_id, rows))) if rows else []
        months: dict[int, dict[str, Any]] = {}
        for r, c in due:
            m = months.setdefault(int(r["period_order"]), {"order": int(r["period_order"]), "label": r["period_label"] or r["label"], "open": 0, "deducted": 0, "started": False, "due": None})
            m["open"] += 1 if c.remaining > 0 else 0
            m["deducted"] += 1 if r["deducted"] > 0 else 0
            m["started"] = m["started"] or r["due_date"] is None or r["due_date"] <= today
            if r["due_date"] and (m["due"] is None or r["due_date"] < m["due"]):
                m["due"] = r["due_date"]
        # June asked at the enrollment falls due before the months that precede it: shown, never proposed (owner, 2026-11-16).
        for m in months.values():
            m["advance"] = bool(m["due"] and any(x["order"] < m["order"] and x["due"] and x["due"] > m["due"] for x in months.values()))
        ready = [m for _, m in sorted(months.items()) if m["started"] and m["open"] and not m["advance"]]
        last = max((m["order"] for m in months.values() if m["deducted"] and not m["advance"]), default=0)
        if month is None:
            month = next((m["order"] for m in ready if m["order"] > last), None) or (ready[-1]["order"] if ready else last or None)
        name = lambda *parts: " ".join(x for x in parts if x)  # noqa: E731
        items = []
        for r, c in due:
            if int(r["period_order"]) != month:
                continue
            k = by_enrollment[str(r["enrollment_id"])]
            items.append({"staff_id": str(k["staff_id"]), "staff_name": name(k["staff_last"], k["staff_middle"], k["staff_first"]), "employee_no": k["employee_no"],
                          "student_id": str(k["student_id"]), "student_name": name(k["last_name"], k["middle_name"], k["first_name"]), "matricule": k["matricule"],
                          "class_label": k["class_label"], "charge_id": str(c.id), "label": r["label"], "currency": c.currency,
                          "balance": str(money(max(Decimal("0"), c.remaining))), "deducted": str(money(r["deducted"])),
                          "earlier": [x["period_label"] or x["label"] for x, y in due if x["enrollment_id"] == r["enrollment_id"]
                                      and x["period_order"] < month and y.remaining > 0]})
        items.sort(key=lambda x: (x["staff_name"], x["staff_id"], x["student_name"], x["label"]))
        return {"month": month, "months": [months[k] for k in sorted(months)], "items": items, "children": len(kids), "family_payers": int(family)}

    def confirm_month(self, school_id: UUID, *, user_id: UUID, month: int, items: list[dict]) -> dict[str, Any]:
        """All or nothing (one transaction): every line must belong to the chosen month and still be due."""
        sheet = self.month_sheet(school_id, month)
        chosen = next((m for m in sheet["months"] if m["order"] == month), None)
        if not chosen or not chosen["started"]:
            raise ValueError("Ce mois n’a pas encore commencé : aucune retenue possible")
        known = {i["charge_id"]: i for i in sheet["items"]}
        groups: dict[tuple[str, str], list[dict]] = {}
        seen: set[str] = set()
        for i in items:
            cid = str(i["charge_id"]); row = known.get(cid)
            if cid in seen:
                raise ValueError("Le même frais est présent deux fois dans la liste")
            seen.add(cid)
            if not row:
                raise ValueError("La liste a changé : actualisez la page puis vérifiez les enfants")
            if money(i["amount"]) > Decimal(row["balance"]):
                raise ValueError(f"{row['student_name']} : le montant retenu dépasse le reste dû. Actualisez la page puis vérifiez")
            groups.setdefault((row["staff_id"], row["student_id"]), []).append({"charge_id": cid, "amount": i["amount"]})
        ids: list[str] = []; totals: dict[str, Decimal] = {}; done = []
        for (staff, student), lines in groups.items():
            out = self.confirm(school_id, user_id=user_id, staff_id=UUID(staff), student_id=UUID(student), allocations=lines, period_label=chosen["label"])
            ids += out["settlement_ids"]; done.append({"staff_id": staff, "student_id": student, "settlement_ids": out["settlement_ids"], "currency_totals": out["currency_totals"]})
            for cur, v in out["currency_totals"].items():
                totals[cur] = totals.get(cur, Decimal("0")) + Decimal(v)
        return {"month": month, "month_label": chosen["label"], "children": len({k[1] for k in groups}), "settlement_ids": ids,
                "currency_totals": {k: str(v) for k, v in totals.items()}, "groups": done}
