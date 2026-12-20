"""Rules of a normal payment at the cash desk: what the school accepts, what must be paid first, where the money goes."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Iterable, Mapping
from uuid import UUID

from edusync.modules.finance_checkout.domain.models import DueCharge, allocate, month_siblings, split_payment, validate_selection
from edusync.shared.domain.fee_codes import canonical_fee_code, is_tuition_code

ZERO = Decimal("0")


@dataclass(frozen=True, slots=True)
class Payment:
    enrollment_id: UUID
    charge_ids: tuple[UUID, ...]
    amount: Decimal
    currency: str
    mode: str = "CASH"
    reference: str | None = None


@dataclass(frozen=True, slots=True)
class PaymentPolicy:
    known_modes: frozenset[str]
    accepted_modes: frozenset[str]
    future_months: bool
    partial_payments: bool
    minimum_deposit: Decimal


@dataclass(frozen=True, slots=True)
class RegistrationItem:
    charge_id: UUID
    fee_code: str
    balance: Decimal


@dataclass(frozen=True, slots=True)
class RegistrationDue:
    """What the school requires at enrollment; `deferred` is what the direction put off."""
    ready: bool
    tuition_codes: frozenset[str] = frozenset()      # only the tuition of the exact month named by the school
    items: tuple[RegistrationItem, ...] = ()
    deferred: tuple[RegistrationItem, ...] = ()

    @property
    def month_exceptions(self) -> set[UUID]:
        """Only the tuition month required at enrollment may bypass older months. A deferred June stays payable whenever the
        family brings the money (never queued behind September…May)."""
        if not self.ready:
            return set()
        return {i.charge_id for i in (*self.items, *self.deferred) if canonical_fee_code(i.fee_code) in self.tuition_codes and i.balance > 0}

    @staticmethod
    def tuition_codes_of(bundle: Iterable[Mapping]) -> frozenset[str]:
        return frozenset(canonical_fee_code(i["fee_code"]) for i in bundle if i["month"] and is_tuition_code(i["fee_code"]))


@dataclass(frozen=True, slots=True)
class PaymentLine:
    charge_id: UUID
    label: str
    amount: Decimal


def _in_order(charges: Iterable[DueCharge], selected: Iterable[UUID]) -> list[DueCharge]:
    chosen = set(selected)
    return sorted((c for c in charges if c.id in chosen), key=lambda c: (c.chain or "", c.order, str(c.id)))


def require_registration_first(payment: Payment, charges: Iterable[DueCharge], due: RegistrationDue) -> None:
    """While the registration bundle is due, no unrelated fee may leapfrog it; one payment may settle the whole bundle plus other fees."""
    outstanding = [i for i in due.items if i.balance > 0]
    selected = _in_order(charges, payment.charge_ids)
    bundle = {i.charge_id for i in due.items}
    if not due.ready or not outstanding or all(c.id in bundle for c in selected):
        return
    left, covered = payment.amount, {}
    for c in selected:
        covered[c.id] = min(left, c.remaining)
        left -= covered[c.id]
    if any(covered.get(i.charge_id, ZERO) < i.balance for i in outstanding):
        raise ValueError("Les obligations exigées à l'inscription doivent être soldées avant les autres frais. Si la famille paiera plus tard, la direction peut les reporter depuis la fiche de l'élève.")


def require_policy(payment: Payment, charges: Iterable[DueCharge], due_dates: Mapping[UUID, date | None], policy: PaymentPolicy, today: date,
                   exceptions: Iterable[UUID] = ()) -> None:
    """Accepted modes, future months, partial payments and minimum deposit."""
    if payment.mode not in policy.known_modes:
        raise ValueError("Mode de paiement invalide")
    if payment.mode not in policy.accepted_modes:
        raise ValueError("Ce mode de paiement n'est pas autorisé par la configuration de l'école")
    dates = [due_dates.get(i) for i in set(payment.charge_ids) - set(exceptions)]
    if not policy.future_months and any(d and d > today for d in dates):
        raise ValueError("Le paiement d'un mois futur est désactivé par la politique de l'école")
    # Owner 2026-12-07: money beyond the months paid in full spills onto the next month of the same sequence, which may stay
    # partly paid even where the school refuses partial payments or sets a minimum deposit: the parent paid MORE than the
    # month, never less. A partial first month keeps the school's rules.
    left, settled_before = payment.amount, {}
    for c in _in_order(charges, payment.charge_ids):
        if left <= 0:
            break
        part = min(left, c.remaining)
        left -= part
        if part >= c.remaining:
            if c.chain:
                settled_before[c.chain] = min(settled_before.get(c.chain, c.order), c.order)
            continue
        if c.chain and settled_before.get(c.chain, c.order) < c.order:
            continue
        if not policy.partial_payments:
            raise ValueError("Les paiements partiels ne sont pas autorisés par la politique de l'école")
        if 0 < policy.minimum_deposit and part < policy.minimum_deposit:
            raise ValueError(f"L'acompte minimum autorisé est de {policy.minimum_deposit:,.2f}".replace(",", " "))


def payment_lines(payment: Payment, charges: Iterable[DueCharge], due_dates: Mapping[UUID, date | None], registration: RegistrationDue,
                  policy: PaymentPolicy, today: date) -> list[PaymentLine]:
    """Every rule in the order the cashier reads the refusals, then the money on each fee."""
    rows = list(charges)
    if len(set(payment.charge_ids)) != len(payment.charge_ids):
        # counted twice in what is due, it let more money in than the fees could receive (found on 2026-12-20)
        raise ValueError("Le même frais est sélectionné deux fois")
    exceptions = registration.month_exceptions
    expected = validate_selection(rows, payment.charge_ids, exempt_predecessors=exceptions)
    # Only the selected charges must match: a pupil may owe CDF and USD fees, paid separately.
    if payment.currency not in {"CDF", "USD"} or any(c.currency != payment.currency for c in _in_order(rows, payment.charge_ids)):
        raise ValueError("Devise incohérente")
    require_registration_first(payment, rows, registration)
    require_policy(payment, rows, due_dates, policy, today, exceptions)
    split_payment(payment.amount, expected, False)          # a surplus goes to an advance fund or a plan, never here
    linked = month_siblings(rows)
    chosen = set(payment.charge_ids)
    return [PaymentLine(c.id, c.label if linked.get(c.id) else (c.period_label or c.label), part)
            for c, part in allocate((c for c in rows if c.id in chosen), payment.amount) if part > 0]
