"""Caisse qui répartit seule (propriétaire, 07/12/2026). Données entièrement fictives.

Un parent donne plus que le mois : le surplus paie le mois suivant, qui peut rester partiel même si l'école refuse les
paiements partiels (le parent a payé PLUS, jamais moins). Un premier mois partiel garde, lui, les règles de l'école.
"""
from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

import pytest

from edusync.adapters.postgres_finance_checkout import PostgresFinanceCheckoutRepository
from edusync.adapters.postgres_settings import PostgresSettingsRepository
from edusync.modules.finance_checkout.domain.models import DueCharge

POLICY = {"accepted_modes": ["CASH"], "advance_payments_enabled": False, "future_charge_payments_enabled": True,
          "partial_payments_enabled": False, "partial_min_amount": "30000"}


@pytest.fixture(autouse=True)
def strict_school(monkeypatch):
    monkeypatch.setattr(PostgresSettingsRepository, "__init__", lambda self, conn: None)
    monkeypatch.setattr(PostgresSettingsRepository, "get_payment_policy", lambda self, school_id: dict(POLICY))


def month(label, order, net, paid=0, label_fee="Minerval"):
    return DueCharge(uuid4(), label_fee, "CDF", Decimal(net), Decimal(paid), periodicity="MONTHLY", period_label=label, period_order=order)


def check(charges, amount):
    repo = object.__new__(PostgresFinanceCheckoutRepository); repo.conn = None
    repo._apply_payment_policy(uuid4(), [{"id": c.id, "due_date": None} for c in charges], charges, [c.id for c in charges],
                               Decimal(amount), "CASH", False)


def test_surplus_spills_onto_the_next_month_even_when_partial_payments_are_refused():
    nov, dec = month("Novembre", 3, 55000, 28000), month("Décembre", 4, 55000)
    check([nov, dec], 69000)                                   # novembre soldé (27 000), décembre 42 000 : accepté


def test_a_first_month_paid_in_part_keeps_the_school_rule():
    with pytest.raises(ValueError, match="partiels"):
        check([month("Novembre", 3, 55000)], 20000)


def test_a_month_cut_into_two_fees_is_not_a_spillover():
    nov_min, nov_pra = month("Novembre", 3, 63000), month("Novembre", 3, 20000, label_fee="Frais de pratique")
    with pytest.raises(ValueError, match="partiels"):
        check([nov_min, nov_pra], 70000)                       # même mois : jamais « mois suivant »
