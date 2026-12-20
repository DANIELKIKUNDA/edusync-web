"""Sale of an article: rules and command, without a database. Fictitious data only."""
from dataclasses import replace
from decimal import Decimal as D
from uuid import uuid4

import pytest

from edusync.modules.finance_checkout.application.sell_product import SellProduct, SellProductHandler
from edusync.modules.finance_checkout.domain.sale import Article, Sale
from edusync.modules.finance_checkout.ports.sales import RecordedSale


class Ledger:
    def __init__(self, article): self.article, self.saved, self.totals = article, None, []
    def lock_key(self, key): ...
    def recorded(self, key): return self.saved
    def open_session(self): return uuid4()
    def article_for_update(self, product_id): return self.article

    def save(self, sale, article, total, *, session_id, key):
        self.totals.append(total)
        receipt = {"id": "s", "payment_id": "p", "receipt_number": "REC-1"}
        self.saved = RecordedSale(sale, receipt)
        return receipt


def test_a_sale_is_paid_once_and_the_same_key_gives_the_same_receipt():
    ledger = Ledger(Article("Cahier", "CDF", D(500), D(3)))
    sale = Sale(uuid4(), D(3), uuid4(), uuid4())
    first, again = (SellProductHandler(ledger)(SellProduct(sale, "k")) for _ in range(2))
    assert (first["amount"], first["product_label"], first["replayed"], again["replayed"], again["receipt_number"]) == ("1500", "Cahier", False, True, "REC-1")
    assert ledger.totals == [1500]
    for other in (replace(sale, quantity=D(2)), replace(sale, product_id=uuid4()), replace(sale, student_id=None)):
        with pytest.raises(ValueError, match="autre vente"):
            SellProductHandler(ledger)(SellProduct(other, "k"))
    SellProductHandler(ledger)(SellProduct(replace(sale, quantity=D("3.000")), "k"))        # same quantity, written by the database


def test_refusals_write_nothing():
    for article, quantity, message in ((None, 1, "indisponible"), (Article("Cahier", "CDF", D(500), D(0)), 1, "Stock insuffisant : 0")):
        ledger = Ledger(article)
        with pytest.raises(ValueError, match=message):
            SellProductHandler(ledger)(SellProduct(Sale(uuid4(), D(quantity)), "k"))
        assert not ledger.totals
    for quantity in (0, -1):
        with pytest.raises(ValueError, match="Quantité"):
            Sale(uuid4(), D(quantity))


def test_an_article_without_stock_follow_up_is_never_short():
    assert Article("Photocopie", "CDF", D(100)).price_of(D(10000)) == 1000000
