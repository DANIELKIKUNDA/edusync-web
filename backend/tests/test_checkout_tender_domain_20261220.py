"""The rules of « encaisser avec fonds anticipé », without a server or a database."""
from dataclasses import replace
from decimal import Decimal
from uuid import uuid4

import pytest

from edusync.modules.finance_checkout.domain.tender import (PayableCharge, RecordedLine, RecordedTender, Tender, TenderSplit, replayed_split,
                                                            split_tender)

PUPIL, SEPT, OCT, USD = (uuid4() for _ in range(4))
PAYABLE = [PayableCharge(SEPT, "CDF", Decimal("100.00")), PayableCharge(OCT, "CDF", Decimal("50.50")), PayableCharge(USD, "USD", Decimal("10"))]
TENDER = Tender(PUPIL, (SEPT, OCT), Decimal("200"), "CDF", "MOBILE_MONEY", " MP-12 ")
LINE = RecordedLine(PUPIL, Decimal("150.50"), "CDF", "MOBILE_MONEY", "MP-12")
RECORDED = RecordedTender(LINE, frozenset({SEPT, OCT}), replace(LINE, amount=Decimal("49.50")))


def test_the_fees_are_settled_in_full_and_the_rest_goes_to_the_fund():
    split = split_tender(TENDER, PAYABLE)
    assert split == TenderSplit(Decimal("150.50"), Decimal("49.50")) and split.payment + split.fund == TENDER.amount


@pytest.mark.parametrize(("change", "message"), [
    ({"charge_ids": (SEPT, SEPT)}, "Sélection des frais invalide"),
    ({"charge_ids": (uuid4(),)}, "Sélection des frais invalide"),
    ({"charge_ids": (SEPT, USD)}, "une seule devise"),
    ({"amount": Decimal("150.50")}, "Aucun excédent"),
    ({"amount": Decimal("20")}, "Aucun excédent"),
])
def test_refused_tenders(change, message):
    with pytest.raises(ValueError, match=message):
        split_tender(replace(TENDER, **change), PAYABLE)


def test_the_same_key_gives_back_the_same_split():
    assert replayed_split(TENDER, RECORDED) == TenderSplit(Decimal("150.50"), Decimal("49.50"))


@pytest.mark.parametrize("tender", [replace(TENDER, **c) for c in (
    {"amount": Decimal("201")}, {"currency": "USD"}, {"mode": "CASH"}, {"reference": None}, {"enrollment_id": uuid4()}, {"charge_ids": (SEPT,)})])
def test_the_same_key_for_another_tender_is_refused(tender):
    with pytest.raises(ValueError, match="déjà utilisée"):
        replayed_split(tender, RECORDED)


def test_a_key_that_served_an_ordinary_payment_is_refused():
    with pytest.raises(ValueError, match="déjà utilisée"):
        replayed_split(TENDER, replace(RECORDED, fund=None))
