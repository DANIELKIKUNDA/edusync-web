"""Advice to the cashier and print settings: rules without a database. Fictitious data only."""
from datetime import date
from decimal import Decimal as D

import pytest

from edusync.modules.finance_checkout.domain.guidance import OpenFee, bundle, recommend, share
from edusync.modules.finance_checkout.domain.print_settings import PrintSettings, PrintSettingsChange

TODAY = date(2026, 12, 20)
NO_BUNDLE = {"ready": False, "items": []}


def fee(name, amount, code="MINERVAL", due=date(2026, 11, 1), currency="CDF"):
    return OpenFee(name, name, currency, D(amount), code, due)


def test_enrollment_first_then_the_whole_month_then_nothing_future():
    november, practice, january = fee("nov", 63000), fee("pratique", 20000, "SCOLARITE"), fee("janv", 63000, due=date(2027, 1, 1))
    fees = [november, practice, fee("divers", 5000, "JOURNAL_CLASSE"), january]
    month = recommend(fees, NO_BUNDLE, TODAY)
    assert (month["kind"], month["total"], [a["charge_id"] for a in month["allocations"]]) == ("ECHEANCE", "83000", ["nov", "pratique"])
    first = recommend(fees, {"ready": True, "items": [{"charge_id": "janv", "balance": "63000"}, {"charge_id": "payé", "balance": "0"}]}, TODAY)
    assert (first["kind"], first["total"]) == ("INSCRIPTION", "63000")
    later = recommend([january], NO_BUNDLE, TODAY)
    assert later["ready"] is False and later["next"]["charge_id"] == "janv" and not later["allocations"]
    assert recommend([], NO_BUNDLE, TODAY)["reason"] == "Aucun frais impayé"


def test_the_money_goes_to_the_oldest_fee_and_never_beyond_what_is_due():
    fees = [fee("oct", 100), fee("usd", 10, currency="USD"), fee("nov", 100), fee("janv", 100, due=date(2027, 1, 1))]
    assert [(x["charge_id"], x["amount"]) for x in share(fees, D(150), "CDF", TODAY)] == [("oct", "100"), ("nov", "50.00")]
    with pytest.raises(ValueError, match="dépasse"):
        share(fees, D(250), "CDF", TODAY)
    assert len(share(fees, D(250), "CDF", TODAY, include_future=True)) == 3


def test_a_bundle_is_ready_only_when_each_fee_is_billed():
    fees = [fee("journal", 3000, "JOURNAL_CLASSE"), fee("nov", 100)]
    codes = ["JOURNAL_CLASSE", "ECUSSON"]
    assert bundle(fees, codes, {"JOURNAL_CLASSE"}, TODAY)["ready"] is False
    ready = bundle(fees, codes, set(codes), TODAY)
    assert ready["ready"] is True and ready["totals"] == {"CDF": "3000"} and [i["id"] for i in ready["items"]] == ["journal"]


def test_what_the_screen_leaves_out_is_kept_and_an_empty_text_clears():
    current = PrintSettings(signatory_name="Mme Essai", signatory_title="Préfète", show_school_logo=False)
    kept = PrintSettingsChange("NONE", "A5", "abc", 2, "rap").applied_to(current)
    assert (kept.signatory_name, kept.show_school_logo, kept.receipt_prefix, kept.report_prefix) == ("Mme Essai", False, "ABC", "RAP")
    changed = PrintSettingsChange("NONE", "A5", "ABC", 2, "RAP", signatory_name=" ", show_school_logo=True).applied_to(current)
    assert (changed.signatory_name, changed.signatory_title, changed.show_school_logo) == (None, "Préfète", True)
