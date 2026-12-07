"""Mois étalé (propriétaire, 07/12/2026) : un élève arrivé tard paie les parts manquées avec la DERNIÈRE paie."""
from decimal import Decimal
from edusync.adapters.postgres_anticipation import PostgresAnticipationRepository


def _repo(remaining: str, installments: list[tuple[str, str]], enrolled: bool = True):
    r = object.__new__(PostgresAnticipationRepository)
    plan = {"id": "p", "fee_type_id": "f", "contribution_months": ["01", "02", "03", "04", "05"], "target_months": ["06"], "participation_mode": "OPTIONAL"}
    r._context = lambda s, e: {}
    r._plan = lambda s, p: plan
    r._require_effective_active = lambda p, c: None
    r._month_charges = lambda s, e, f, months: [{"balance": Decimal("55000"), "currency": "CDF"}]
    r.status = lambda s, e, p: {"membership": {"status": "ENROLLED", "currency": "CDF"} if enrolled else None,
                                "installments": [{"contribution_month": m, "planned_amount": Decimal(a)} for m, a in installments],
                                "target_rows": [{"currency": "CDF"}], "remaining_target": Decimal(remaining)}
    return r


PARTS = [("01", "11000"), ("02", "11000"), ("03", "11000"), ("04", "11000"), ("05", "11000")]


def test_a_normal_month_proposes_its_part():
    assert _repo("44000", PARTS).preview("s", "e", "p", "03")["suggested_extra"] == Decimal("11000")


def test_the_last_payment_takes_every_missed_part():
    # arrived in March: January and February parts were never paid → May proposes everything left (33 000)
    pv = _repo("33000", PARTS).preview("s", "e", "p", "05")
    assert pv["suggested_extra"] == Decimal("33000") and pv["suggested_total"] == Decimal("88000")


def test_not_yet_joined_last_month_shows_the_whole_rest():
    assert _repo("55000", [], enrolled=False).preview("s", "e", "p", "05")["suggested_extra_if_joined"] == Decimal("55000")
