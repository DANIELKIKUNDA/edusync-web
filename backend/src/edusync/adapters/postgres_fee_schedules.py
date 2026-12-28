"""Fee schedules and due charges — parity lot L2, copied from the Desktop golden master.

Desktop references (EduSync École Offline 0.11.0-rc.1):
  * app/db/configuration.py::apply_tariff_rules_to_classes — per class and fee type: MONTHLY = one line per billed
    month (due on the 1st, rule resolved at that date), TERM = tranches September / January / April, otherwise one
    line resolved at the end of the year (due on the rule's effective date); a rule not ACTIVE or without amount is
    skipped ("pendingSkipped"), never replaced by a less precise rule;
  * app/db/database.py::create_fee_schedule — a line that already received money cannot change amount or currency
    ("Créez une nouvelle règle avec une date d'effet postérieure"); every validated enrollment of the class is updated;
  * app/db/database.py::generate_charges_for_enrollment — one charge per line (gross, discount, net); a regeneration
    never sets a charge below what has been paid.
Web mapping: Desktop TERM = Web fee periodicity PERIODIC. Web OPTIONAL fees (no Desktop equivalent) are not generated
automatically.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.engine import Connection

from edusync.adapters.postgres_settings import PostgresSettingsRepository
from edusync.shared.domain.fee_codes import canonical_fee_code, is_tuition_code, same_fee
from edusync.adapters.postgres_annual_exigibility import PostgresAnnualExigibilityRepository
from edusync.modules.finance_fee_tracking.domain.annual_charge_application import plan_charge_application
from edusync.modules.finance_fee_tracking.domain.class_change import Moves
from edusync.modules.finance_fee_tracking.domain.price_day import price_day
from edusync.modules.finance_fee_tracking.domain.annual_exigibility import Obligation, ObligationStatus
from edusync.adapters.charge_balance import outside_cash

MONTH_LABELS = {"01": "Janvier", "02": "Février", "03": "Mars", "04": "Avril", "05": "Mai", "06": "Juin", "07": "Juillet",
                "08": "Août", "09": "Septembre", "10": "Octobre", "11": "Novembre", "12": "Décembre"}
TERMS = (("T1", "1re tranche", 9), ("T2", "2e tranche", 1), ("T3", "3e tranche", 4))
CENT = Decimal("0.01")


def _money(value) -> Decimal:
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def apply_discount(gross: Decimal, percent: Decimal) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    """Desktop app/domain/benefits.py::apply_discount (percent clamped to 0..100, cent rounding half-up)."""
    gross = _money(gross)
    pct = max(Decimal("0"), min(Decimal("100"), Decimal(str(percent or 0))))
    discount = _money(gross * pct / Decimal("100"))
    return gross, pct, discount, _money(gross - discount)


class PostgresFeeScheduleRepository:
    def __init__(self, connection: Connection):
        self.connection = connection
        self.settings = PostgresSettingsRepository(connection)

    # ---------- materialisation ----------
    def apply_tariffs(self, school_id: UUID, academic_year_id: UUID) -> dict[str, Any]:
        year = self.settings._editable_year(school_id, academic_year_id)
        months = self.settings.get_billing_policy(school_id)["billing_months"]
        start: date = year["start_date"]
        fees = [dict(r._mapping) for r in self.connection.execute(text(
            "SELECT id,code,label,periodicity FROM fee_types WHERE school_id=:sid AND enabled ORDER BY code"), {"sid": school_id}).all()]
        classes = [r[0] for r in self.connection.execute(text(
            "SELECT id FROM school_classes WHERE school_id=:sid AND academic_year_id=:y AND status<>'ARCHIVED' ORDER BY code"),
            {"sid": school_id, "y": academic_year_id}).all()]
        out = {"materialized": 0, "monthly": 0, "tranches": 0, "single": 0, "pending_skipped": 0, "charges_created": 0, "charges_updated": 0}
        for class_id in classes:
            for fee in fees:
                if fee["periodicity"] == "OPTIONAL":
                    continue
                if fee["periodicity"] == "MONTHLY":
                    lines = []
                    for order, mm in enumerate(months, 1):
                        due = date(start.year if int(mm) >= start.month else start.year + 1, int(mm), 1)
                        lines.append((mm, MONTH_LABELS[mm], order, due, price_day(due, start)))
                    kind = "monthly"
                elif fee["periodicity"] == "PERIODIC":
                    lines = []
                    for order, (code, label, month) in enumerate(TERMS, 1):
                        due = date(start.year if month >= start.month else start.year + 1, month, 1)
                        lines.append((code, label, order, due, price_day(due, start)))
                    kind = "tranches"
                else:
                    lines = [("*", None, None, None, year["end_date"])]
                    kind = "single"
                for code, label, order, due, as_of in lines:
                    rule = self.settings.resolve_tariff(school_id, class_id=class_id, fee_type_id=fee["id"], as_of=as_of)
                    if rule is None:
                        continue
                    if rule["status"] != "ACTIVE" or rule["amount"] is None:
                        out["pending_skipped"] += 1
                        continue
                    created, updated = self._upsert_schedule(
                        school_id, academic_year_id, class_id, fee, code, label, order,
                        due if due is not None else date.fromisoformat(str(rule["effective_from"])),
                        _money(rule["amount"]), rule["currency"], UUID(str(rule["id"])))
                    out["materialized"] += 1; out[kind] += 1
                    out["charges_created"] += created; out["charges_updated"] += updated
        return out

    def _upsert_schedule(self, school_id, year_id, class_id, fee, code, label, order, due, amount, currency, tariff_id) -> tuple[int, int]:
        old = self.connection.execute(text("""SELECT id,amount,currency FROM fee_schedules WHERE school_id=:sid AND academic_year_id=:y
            AND class_id=:c AND fee_type_id=:f AND period_code=:p FOR UPDATE"""),
            {"sid": school_id, "y": year_id, "c": class_id, "f": fee["id"], "p": code}).first()
        if old is not None:
            o = old._mapping
            if _money(o["amount"]) != amount or o["currency"] != currency:
                touched = self.connection.execute(text(
                    "SELECT count(*) FROM finance_charges WHERE school_id=:sid AND schedule_id=:s AND paid_amount>0"),
                    {"sid": school_id, "s": o["id"]}).scalar_one()
                if touched:
                    name = f"{fee['label']} — {label}" if label else fee["label"]
                    raise ValueError(f"Impossible de modifier {name} : cette échéance contient déjà un paiement. "
                                     "Créez une nouvelle règle avec une date d'effet postérieure.")
            schedule_id = o["id"]
            self.connection.execute(text("""UPDATE fee_schedules SET amount=:a,currency=:cur,due_date=:d,period_label=:l,period_order=:o,
                tariff_id=:t,active=true WHERE id=:id"""),
                {"a": amount, "cur": currency, "d": due, "l": label, "o": order, "t": tariff_id, "id": schedule_id})
        else:
            schedule_id = uuid4()
            self.connection.execute(text("""INSERT INTO fee_schedules(id,school_id,academic_year_id,class_id,fee_type_id,period_code,period_label,
                period_order,due_date,amount,currency,tariff_id) VALUES (:id,:sid,:y,:c,:f,:p,:l,:o,:d,:a,:cur,:t)"""),
                {"id": schedule_id, "sid": school_id, "y": year_id, "c": class_id, "f": fee["id"], "p": code, "l": label, "o": order,
                 "d": due, "a": amount, "cur": currency, "t": tariff_id})
        created = updated = 0
        for (enrollment_id,) in self.connection.execute(text("""SELECT id FROM enrollments e WHERE school_id=:sid AND academic_year_id=:y
                AND status='VALIDATED' AND (class_id=:c OR EXISTS(SELECT 1 FROM class_assignments a WHERE a.enrollment_id=e.id AND a.class_id=:c))"""), {"sid": school_id, "y": year_id, "c": class_id}).all():
            c, u = self.generate_charges_for_enrollment(school_id, enrollment_id, only_schedule_id=schedule_id, replace=True)
            created += c; updated += u
        return created, updated

    # ---------- due charges ----------
    def benefit_percent(self, school_id: UUID, enrollment: dict[str, Any], fee_code: str) -> Decimal:
        """Desktop generate_charges_for_enrollment: the student's first active benefit of the year (ordered by type) applies
        when one of its fee codes matches the charge's fee code (exactly or as prefix CODE_); rate frozen at selection.
        Settings parity 2026-10-24: a benefit may cover several fees (applies_to_fee_codes); no code = every fee."""
        b = self.connection.execute(text("""SELECT kind,configured_percent,applies_to_fee_code,applies_to_fee_codes FROM student_benefits
            WHERE school_id=:sid AND student_id=:st AND academic_year_id=:y AND active ORDER BY kind LIMIT 1"""),
            {"sid": school_id, "st": enrollment["student_id"], "y": enrollment["academic_year_id"]}).first()
        if b is None:
            return Decimal("0")
        codes = [c for c in (b._mapping["applies_to_fee_codes"] or [b._mapping["applies_to_fee_code"]]) if c]
        if codes and not any(same_fee(c, fee_code) for c in codes):
            return Decimal("0")
        return Decimal(str(b._mapping["configured_percent"] or 0))

    def _enrollment(self, school_id: UUID, enrollment_id: UUID) -> dict[str, Any] | None:
        e = self.connection.execute(text("""SELECT e.id,e.student_id,e.academic_year_id,e.class_id,e.status,
                   COALESCE(fd.financial_entry_date,e.enrolled_on) AS financial_entry_date
              FROM enrollments e LEFT JOIN finance_enrollment_entry_dates fd
                ON fd.enrollment_id=e.id AND fd.school_id=e.school_id
             WHERE e.school_id=:sid AND e.id=:id"""), {"sid": school_id, "id": enrollment_id}).first()
        if e is None or e._mapping["status"] != "VALIDATED" or e._mapping["class_id"] is None:
            return None
        return dict(e._mapping)

    def _moves(self, school_id: UUID, enrollment: dict[str, Any]) -> Moves:
        """After a change of class, each month follows the class of that month, even when the tariffs are applied later."""
        rows = [(r[1], str(r[0])) for r in self.connection.execute(text("""SELECT class_id,effective_from FROM class_assignments
            WHERE school_id=:sid AND enrollment_id=:e ORDER BY effective_from,created_at"""), {"sid": school_id, "e": enrollment["id"]}).all()]
        now = str(enrollment["class_id"])
        if not rows or rows[-1][1] != now:
            return Moves(now)
        return Moves(rows[0][1], tuple(new for old, new in zip(rows, rows[1:]) if new[1] != old[1]))

    def _schedules(self, school_id: UUID, enrollment: dict[str, Any], classes: list[str], only_schedule_id: UUID | None = None) -> list[dict[str, Any]]:
        return [dict(r._mapping) for r in self.connection.execute(text("""SELECT s.id,s.class_id,s.period_code,s.period_label,s.period_order,s.due_date,s.amount,s.currency,s.tariff_id,
                   f.id AS fee_type_id,f.code AS fee_code,f.label AS fee_label,f.periodicity
              FROM fee_schedules s JOIN fee_types f ON f.id=s.fee_type_id
             WHERE s.school_id=:sid AND s.academic_year_id=:y AND s.class_id=ANY(CAST(:c AS uuid[])) AND s.active
               AND (CAST(:only AS uuid) IS NULL OR s.id=:only)"""),
            {"sid": school_id, "y": enrollment["academic_year_id"], "c": classes, "only": only_schedule_id}).all()]

    def _price(self, school_id: UUID, enrollment: dict[str, Any], s: dict[str, Any], annual) -> dict[str, Any]:
        """What this line of the schedule costs this pupil: the school's policy for the month, then his benefit."""
        assessment, assessed_gross = None, _money(s["amount"])
        if s["periodicity"] == "MONTHLY":
            assessment = annual.preview_month(
                school_id=school_id, academic_year_id=enrollment["academic_year_id"], fee_type_id=s["fee_type_id"],
                financial_entry_date=enrollment["financial_entry_date"], period_year=s["due_date"].year,
                period_month=s["due_date"].month, tariff=assessed_gross,
            )
            assessed_gross = assessment["exigible"]
        gross, pct, discount, net = apply_discount(assessed_gross, self.benefit_percent(school_id, enrollment, s["fee_code"]))
        label = f"{s['fee_label']} — {s['period_label']}" if s["period_label"] else s["fee_label"]
        # N3-E / G-FIN-1 — Desktop: only the monthly tuition (SCOLARITE family, Web code MINERVAL) and the tranches are sequential.
        scolarite = is_tuition_code(s["fee_code"])
        group = {"MONTHLY": "MONTHLY:SCOLARITE" if scolarite else "NONE", "PERIODIC": f"TERM:{s['fee_code']}"}.get(s["periodicity"])
        return {"assessment": assessment, "periodicity": {"MONTHLY": "MONTHLY", "PERIODIC": "PERIODIC"}.get(s["periodicity"], "ONE_OFF"),
                "label": label[:180], "cur": s["currency"], "net": net, "gross": gross, "pct": pct, "disc": discount, "due": s["due_date"],
                "pl": s["period_label"], "po": s["period_order"], "sg": group, "so": s["period_order"], "t": s["tariff_id"]}

    @staticmethod
    def terms_of(price: dict[str, Any]) -> dict[str, Any]:
        return {k: price[k] for k in ("label", "cur", "net", "gross", "pct", "disc", "due", "pl", "po", "sg", "so", "t")}

    def priced_schedules(self, school_id: UUID, enrollment_id: UUID) -> list[dict[str, Any]]:
        """Every line of the pupil's class at his own price; `claimed` is false for a month the school does not claim from him."""
        enrollment = self._enrollment(school_id, enrollment_id)
        if enrollment is None:
            return []
        annual, out = PostgresAnnualExigibilityRepository(self.connection), []
        for s in self._schedules(school_id, enrollment, [str(enrollment["class_id"])]):
            price = self._price(school_id, enrollment, s, annual)
            status = price["assessment"] and ObligationStatus(price["assessment"]["status"])
            out.append({**price, "schedule_id": s["id"], "fee_type_id": s["fee_type_id"], "period_code": s["period_code"],
                        "claimed": status not in (ObligationStatus.NOT_APPLICABLE, ObligationStatus.NOT_EXIGIBLE)})
        return out

    def _already_owed(self, school_id: UUID, enrollment: dict[str, Any]) -> set[tuple[Any, Any]]:
        """The fees he owes already: after a change of class, none is asked a second time at the price of the other class."""
        return {(r[0], r[1]) for r in self.connection.execute(text("""SELECT s.fee_type_id,s.period_code FROM finance_charges c JOIN fee_schedules s ON s.id=c.schedule_id
            WHERE c.school_id=:sid AND c.enrollment_id=:e AND c.status='ACTIVE'"""),
            {"sid": school_id, "e": enrollment["id"]}).all()}

    def generate_charges_for_enrollment(self, school_id: UUID, enrollment_id: UUID, *, only_schedule_id: UUID | None = None,
                                        replace: bool = False) -> tuple[int, int]:
        enrollment = self._enrollment(school_id, enrollment_id)
        if enrollment is None:
            return 0, 0
        moves = self._moves(school_id, enrollment)
        owed = self._already_owed(school_id, enrollment) if moves.changes else set()
        created = updated = 0
        annual = PostgresAnnualExigibilityRepository(self.connection)
        for s in self._schedules(school_id, enrollment, moves.classes, only_schedule_id):
            price = self._price(school_id, enrollment, s, annual)
            assessment, net = price["assessment"], price["net"]
            existing = self.connection.execute(text("""SELECT id,paid_amount,net_amount FROM finance_charges WHERE school_id=:sid AND enrollment_id=:e
                AND schedule_id=:s FOR UPDATE"""), {"sid": school_id, "e": enrollment_id, "s": s["id"]}).first()
            if existing is None and (str(s["class_id"]) != moves.class_for(s["due_date"]) or (s["fee_type_id"], s["period_code"]) in owed):
                continue
            if assessment is not None:
                self.connection.execute(text("""INSERT INTO finance_exigibility_assessments
                    (school_id,enrollment_id,schedule_id,policy_id,status,tariff_amount,exigible_amount)
                    VALUES (:sid,:e,:s,:p,:status,:tariff,:amount)
                    ON CONFLICT (school_id,enrollment_id,schedule_id,policy_id) DO NOTHING"""),
                    {"sid": school_id, "e": enrollment_id, "s": s["id"], "p": assessment["policy_id"],
                     "status": assessment["status"], "tariff": assessment["tariff"], "amount": assessment["exigible"]})
                planned = plan_charge_application(
                    Obligation(ObligationStatus(assessment["status"]), assessment["tariff"], net, assessment["percent"]),
                    existing_charge=existing is not None,
                    paid_amount=existing._mapping["paid_amount"] if existing else Decimal("0"),
                    existing_net_amount=existing._mapping["net_amount"] if existing else None,
                )
                if planned.action in ("SKIP", "REVIEW_REQUIRED"):
                    # Policy changes never rewrite historical obligations; differences require explicit regularisation.
                    continue
            values = self.terms_of(price)
            if existing is not None and replace:
                if _money(existing._mapping["paid_amount"]) > net:
                    if moves.changes:                                      # paid at the price of the old class: already an advance
                        continue
                    raise ValueError("Impossible de réduire ce barème sous le montant déjà payé. Une correction financière explicite est requise.")
                self.connection.execute(text("""UPDATE finance_charges SET label=:label,currency=:cur,net_amount=:net,gross_amount=:gross,
                    discount_percent=:pct,discount_amount=:disc,due_date=:due,period_label=:pl,period_order=:po,sequence_group=:sg,
                    sequence_order=:so,tariff_id=:t,updated_at=now() WHERE id=:id"""), {**values, "id": existing._mapping["id"]})
                updated += 1
            elif existing is None:
                self.connection.execute(text("""INSERT INTO finance_charges(id,school_id,enrollment_id,schedule_id,fee_type_id,label,currency,
                    net_amount,gross_amount,discount_percent,discount_amount,periodicity,period_label,period_order,due_date,sequence_group,
                    sequence_order,tariff_id) VALUES (:id,:sid,:e,:s,:f,:label,:cur,:net,:gross,:pct,:disc,:per,:pl,:po,:due,:sg,:so,:t)"""),
                    {**values, "id": uuid4(), "sid": school_id, "e": enrollment_id, "s": s["id"], "f": s["fee_type_id"], "per": price["periodicity"]})
                created += 1
        if (created or updated) and self.connection.execute(text("""SELECT 1 FROM finance_decisions WHERE school_id=:sid AND enrollment_id=:e
                AND status='ACTIVE' LIMIT 1"""), {"sid": school_id, "e": enrollment_id}).first():
            # Desktop generate_charges_for_enrollment ends with recalculate_enrollment_financial_decisions (N3-C).
            from edusync.adapters.postgres_financial_decisions import PostgresFinancialDecisionsRepository
            PostgresFinancialDecisionsRepository(self.connection).recalculate(school_id, enrollment_id)
        return created, updated

    # ---------- registration bundle (Desktop terrain.py::registration_bundle_codes, parity lot L4) ----------
    LEGACY_BUNDLE = (("INSCRIPTION", None), ("SCOLARITE", "06"))

    def registration_bundle(self, school_id: UUID, enrollment_id: UUID) -> list[tuple[str, str | None]]:
        return self._bundles(school_id, [enrollment_id]).get(str(enrollment_id), (None, []))[1]

    def _bundles(self, school_id: UUID, enrollment_ids: list[UUID]) -> dict[str, tuple[Any, list[tuple[str, str | None]]]]:
        """Per enrollment: its school year and the (fee code, month code or None) of the required AT_ENROLLMENT conditions
        that target it, in order; only validated enrollments of the active year.
        SCOLARITE stands for the month required at enrollment (billing policy). Without any matching condition, a school
        that never validated the rubric keeps the Desktop historical bundle INSCRIPTION + June school fees."""
        pupils = [r._mapping for r in self.connection.execute(text("""SELECT e.id,e.academic_year_id,e.class_id,c.section_id,upper(coalesce(c.reference_code,'')) AS level
              FROM enrollments e JOIN school_classes c ON c.id=e.class_id JOIN academic_years y ON y.id=e.academic_year_id AND y.status='ACTIVE'
             WHERE e.school_id=:sid AND e.id=ANY(CAST(:ids AS uuid[])) AND e.status='VALIDATED'"""),
            {"sid": school_id, "ids": [str(e) for e in enrollment_ids]}).all()]
        if not pupils:
            return {}
        conditions: dict[Any, list[Any]] = {}
        for r in self.connection.execute(text("""SELECT a.academic_year_id,a.scope_type,a.scope_ref,a.scope_refs,f.code AS fee_code FROM school_admission_conditions a
              LEFT JOIN fee_types f ON f.id=a.fee_type_id
             WHERE a.school_id=:sid AND a.academic_year_id=ANY(CAST(:years AS uuid[])) AND a.active AND a.required AND a.payment_timing='AT_ENROLLMENT'
             ORDER BY a.sort_order,a.label"""), {"sid": school_id, "years": sorted({str(p["academic_year_id"]) for p in pupils})}).all():
            conditions.setdefault(r._mapping["academic_year_id"], []).append(r._mapping)
        month = self.settings.get_billing_policy(school_id).get("month_due_at_enrollment")
        # The school has its own conditions: a class none of them targets has nothing to pay at enrollment. The Desktop
        # historical bundle only stands in for a school that never set any condition (owner report 2026-11-08).
        legacy: list[tuple[str, str | None]] = []
        if any(p["academic_year_id"] not in conditions for p in pupils) and self.settings.admission_review(school_id)["reviewed_at"] is None:
            legacy = list(self.LEGACY_BUNDLE)
        found = {}
        for p in pupils:
            rows = conditions.get(p["academic_year_id"])
            found[str(p["id"])] = (p["academic_year_id"], self._targets(p, rows, month) if rows else list(legacy))
        return found

    @staticmethod
    def _targets(pupil, conditions, month) -> list[tuple[str, str | None]]:
        out: list[tuple[str, str | None]] = []
        for r in conditions:
            scope, code = r["scope_type"], r["fee_code"]
            refs = set(r["scope_refs"] or [r["scope_ref"]])   # several targets since 0109 (2026-11-08)
            hit = (scope == "SCHOOL" or (scope == "SECTION" and str(pupil["section_id"]) in refs) or (scope == "ACADEMIC_CLASS" and pupil["level"] in refs)
                   or (scope == "CLASS" and str(pupil["class_id"]) in refs))
            if not hit or not code:
                continue
            item = (code, month) if is_tuition_code(code) and month else (code, None)
            if item not in out:
                out.append(item)
        return out

    def registration_bundle_due(self, school_id: UUID, enrollment_id: UUID) -> dict[str, Any]:
        """Desktop registration_bundle_due: outstanding balance of the bundle per currency; ready = every bundle item exists."""
        return self.registration_bundles_due(school_id, [enrollment_id])[str(enrollment_id)]

    def registration_bundles_due(self, school_id: UUID, enrollment_ids: list[UUID]) -> dict[str, dict[str, Any]]:
        """registration_bundle_due of many pupils, read together (the same rule: one pupil is a list of one)."""
        found = {e: v for e, v in self._bundles(school_id, enrollment_ids).items() if v[1]}
        charges: dict[str, list[Any]] = {}
        deferrals: dict[str, Any] = {}
        if found:
            for r in self.connection.execute(text(f"""SELECT fc.enrollment_id,fc.id,f.code AS fee_code,s.period_code,fc.label,fc.currency,fc.net_amount,fc.paid_amount+{outside_cash('fc')} AS paid_amount
                  FROM finance_charges fc JOIN fee_types f ON f.id=fc.fee_type_id LEFT JOIN fee_schedules s ON s.id=fc.schedule_id
                 WHERE fc.school_id=:sid AND fc.enrollment_id=ANY(CAST(:ids AS uuid[])) AND fc.status='ACTIVE'"""), {"sid": school_id, "ids": list(found)}).all():
                charges.setdefault(str(r._mapping["enrollment_id"]), []).append(r._mapping)
            # Report décidé par la direction (owner 2026-11-29): the deferred obligation stays owed and payable, but no longer
            # blocks the other months until its deadline (or until the direction ends the deferral).
            deferrals = {str(r._mapping["charge_id"]): r._mapping for r in self.connection.execute(text("""SELECT d.charge_id,d.until_date,d.reason
                  FROM finance_charge_deferrals d JOIN finance_charges fc ON fc.id=d.charge_id AND fc.school_id=d.school_id
                 WHERE d.school_id=:sid AND d.ended_at IS NULL AND d.until_date>=CURRENT_DATE AND fc.enrollment_id=ANY(CAST(:ids AS uuid[]))"""),
                {"sid": school_id, "ids": list(found)}).all()}
        billed: dict[Any, list[str]] = {}
        nothing = {"bundle": [], "items": [], "totals": {}, "ready": False}
        return {str(e): self._bundle_due(school_id, *found[str(e)], charges.get(str(e), []), deferrals, billed) if str(e) in found else dict(nothing)
                for e in enrollment_ids}

    def _billed_codes(self, school_id, year_id, known: dict[Any, list[str]]) -> list[str]:
        if year_id not in known:
            known[year_id] = [r._mapping["code"] for r in self.connection.execute(text("""SELECT DISTINCT f.code FROM fee_schedules s JOIN fee_types f ON f.id=s.fee_type_id
                 WHERE s.school_id=:sid AND s.academic_year_id=:y AND s.active AND s.amount>0"""), {"sid": school_id, "y": year_id}).all()]
        return known[year_id]

    def _fee_label(self, school_id, code, known: dict[Any, Any]) -> str:
        if "fees" not in known:
            known["fees"] = [r._mapping for r in self.connection.execute(text("SELECT code,label FROM fee_types WHERE school_id=:sid ORDER BY code"), {"sid": school_id}).all()]
        return next((f["label"] for f in known["fees"] if canonical_fee_code(f["code"]) == canonical_fee_code(code)), None) \
            or next((f["label"] for f in known["fees"] if same_fee(code, f["code"])), None) or code.title()

    def _bundle_due(self, school_id, year_id, bundle, rows, deferrals, known) -> dict[str, Any]:
        items, missing, absent = [], [], 0
        for code, month in bundle:
            found = False
            for rm in rows:
                # same_fee: a class may bill the tuition under « MINERVAL_SECONDAIRE » etc. (owner report 2026-11-08).
                if same_fee(code, rm["fee_code"]) and (month is None or rm["period_code"] == month):
                    found = True
                    items.append({"charge_id": str(rm["id"]), "fee_code": code, "label": rm["label"], "currency": rm["currency"],
                                  "balance": str(max(Decimal("0"), _money(rm["net_amount"]) - _money(rm["paid_amount"])))})
            if not found:
                absent += 1
                # Required at enrollment, billed by the school for other classes, but not for this class: never read as
                # « nothing to pay ». A school that bills this fee nowhere (nothing configured yet) is not blocked.
                if not any(same_fee(code, b) for b in self._billed_codes(school_id, year_id, known)):
                    continue
                label = self._fee_label(school_id, code, known)
                missing.append({"fee_code": code, "month": month, "label": f"{label} — {MONTH_LABELS.get(month or '', month)}" if month else label})
        deferred = [{**i, "deferred_until": str(deferrals[i["charge_id"]]["until_date"]), "deferral_reason": deferrals[i["charge_id"]]["reason"]}
                    for i in items if i["charge_id"] in deferrals]
        items = [i for i in items if i["charge_id"] not in deferrals]
        totals: dict[str, Decimal] = {}
        for i in items:
            totals[i["currency"]] = totals.get(i["currency"], Decimal("0")) + Decimal(i["balance"])
        return {"bundle": [{"fee_code": c, "month": mo} for c, mo in bundle], "items": items, "missing": missing, "deferred": deferred,
                "totals": {k: str(v) for k, v in totals.items()}, "ready": bool(bundle) and absent == 0}

    def list_schedules(self, school_id: UUID, academic_year_id: UUID) -> list[dict[str, Any]]:
        rows = self.connection.execute(text("""SELECT s.id,s.class_id,c.label AS class_label,s.fee_type_id,f.label AS fee_label,s.period_code,
                   s.period_label,s.period_order,s.due_date,s.amount,s.currency,s.tariff_id,
                   (SELECT count(*) FROM finance_charges fc WHERE fc.school_id=s.school_id AND fc.schedule_id=s.id) AS charge_count
              FROM fee_schedules s JOIN school_classes c ON c.id=s.class_id JOIN fee_types f ON f.id=s.fee_type_id
             WHERE s.school_id=:sid AND s.academic_year_id=:y AND s.active
             ORDER BY c.label,f.label,coalesce(s.period_order,0)"""), {"sid": school_id, "y": academic_year_id}).all()
        return [{**dict(r._mapping), "amount": str(r._mapping["amount"])} for r in rows]

