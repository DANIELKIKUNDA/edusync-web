"""PostgreSQL side of the command « encaisser », on the connection of one tenant transaction."""
from __future__ import annotations

from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import text

from edusync.adapters.postgres_fee_schedules import PostgresFeeScheduleRepository
from edusync.adapters.postgres_settings import PostgresSettingsRepository
from edusync.modules.finance_checkout.domain.payment import PaymentPolicy, RegistrationDue, RegistrationItem
from edusync.modules.finance_checkout.ports.repositories import PupilAccount, RecordedPayment


def _uuid(value) -> UUID:
    return UUID(str(value))


def registration_due(due) -> RegistrationDue:
    def items(rows):
        return tuple(RegistrationItem(_uuid(i["charge_id"]), i["fee_code"], Decimal(str(i["balance"]))) for i in rows)
    if not due["ready"]:
        return RegistrationDue(False)
    return RegistrationDue(True, RegistrationDue.tuition_codes_of(due["bundle"]), items(due["items"]), items(due.get("deferred", [])))


class PostgresPaymentLedger:
    def __init__(self, checkout, school_id: UUID, user_id: UUID, membership_id: UUID):
        self.checkout, self.conn = checkout, checkout.conn
        self.school_id, self.user_id, self.membership_id = school_id, user_id, membership_id

    def lock_key(self, key):
        self.checkout._lock_idempotency_key(self.school_id, key)

    def recorded(self, key):
        row = self.conn.execute(text("SELECT id,receipt_number,amount,currency,enrollment_id FROM finance_payments WHERE school_id=:sid AND idempotency_key=:k"),
                                {"sid": str(self.school_id), "k": key}).mappings().first()
        return RecordedPayment(row["id"], row["receipt_number"], Decimal(str(row["amount"])), row["currency"], _uuid(row["enrollment_id"])) if row else None

    def open_session(self):
        session = self.conn.execute(text("SELECT id FROM finance_cash_sessions WHERE school_id=:sid AND membership_id=:mid AND status='OPEN' ORDER BY opened_at DESC LIMIT 1 FOR UPDATE"),
                                    {"sid": str(self.school_id), "mid": str(self.membership_id)}).scalar_one_or_none()
        if not session:
            raise ValueError("Aucune caisse ouverte pour cet utilisateur")
        self.checkout._require_day_open(self.school_id, session)
        return _uuid(session)

    def account_for_update(self, enrollment_id):
        rows = self.conn.execute(text("SELECT * FROM finance_charges WHERE school_id=:sid AND enrollment_id=:eid AND status='ACTIVE' FOR UPDATE"),
                                 {"sid": str(self.school_id), "eid": str(enrollment_id)}).mappings().all()
        return PupilAccount(tuple(self.checkout._cash_payable(self.school_id, rows)), {_uuid(r["id"]): r.get("due_date") for r in rows},
                            registration_due(PostgresFeeScheduleRepository(self.conn).registration_bundle_due(self.school_id, enrollment_id)))

    def policy(self):
        p = PostgresSettingsRepository(self.conn).get_payment_policy(self.school_id)
        return PaymentPolicy(frozenset(PostgresSettingsRepository.PAYMENT_MODES), frozenset(p["accepted_modes"]), bool(p["future_charge_payments_enabled"]),
                             bool(p["partial_payments_enabled"]), Decimal(str(p["partial_min_amount"] or 0)))

    def save(self, payment, lines, *, session_id, key):
        sid, payment_id, receipt = str(self.school_id), uuid4(), self.checkout.next_receipt_number(self.school_id)
        self.conn.execute(text("""INSERT INTO finance_payments(id,school_id,enrollment_id,cash_session_id,actor_user_id,amount,currency,receipt_number,idempotency_key,payment_mode,payment_reference)
              VALUES(:id,:sid,:eid,:cs,:uid,:a,:cur,:r,:k,:mode,:ref)"""),
            {"id": str(payment_id), "sid": sid, "eid": str(payment.enrollment_id), "cs": str(session_id), "uid": str(self.user_id), "a": payment.amount,
             "cur": payment.currency, "r": receipt, "k": key, "mode": payment.mode, "ref": (payment.reference or "").strip()[:80] or None})
        for line in lines:
            self.conn.execute(text("INSERT INTO finance_payment_allocations(id,school_id,payment_id,charge_id,amount) VALUES(:id,:sid,:p,:c,:a)"),
                              {"id": str(uuid4()), "sid": sid, "p": str(payment_id), "c": str(line.charge_id), "a": line.amount})
            self.conn.execute(text("UPDATE finance_charges SET paid_amount=paid_amount+:a,updated_at=now() WHERE id=:id"),
                              {"a": line.amount, "id": str(line.charge_id)})
        return payment_id, receipt
