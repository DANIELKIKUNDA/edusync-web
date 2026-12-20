"""Receipts: reading never writes, and the queue never invents a paper copy. No database, fictitious data only."""
from uuid import UUID, uuid4

import pytest

from edusync.modules.finance_checkout.application.receipt_queries import ReceiptDocuments
from edusync.modules.finance_checkout.application.receipt_queue import ChangeReceiptStatus, ReceiptQueueHandler
from edusync.modules.finance_checkout.domain.receipts import STATES, AlreadyPrinted, ReceiptNotFound, must_write
from edusync.modules.finance_checkout.ports.receipts import QueuedReceipt
from edusync.shared.application.context import ActorContext

SCHOOL, CASHIER, OTHER = uuid4(), uuid4(), uuid4()


def actor(*more):
    return ActorContext(user_id=CASHIER, school_id=SCHOOL, membership_id=uuid4(), permissions=frozenset({"finance.receipts.print", *more}))


class Reader:
    def __init__(self, cashier=CASHIER, copies=0): self.cashier, self.n = cashier, copies
    def cashier_of(self, pid): return self.cashier
    def facts(self, pid): return {"receipt_number": "REC-1", "school_id": SCHOOL, "actor_user_id": self.cashier, "cashier": None} if self.cashier else None
    def copies(self, pid): return self.n
    def settings(self): return {"receipt_format": "80MM", "receipt_copies": 2}
    def letterhead(self): return {"name": "École"}
    def basket(self, basket_id): return None


class Names:
    def find(self, user_id, school_id): return {"full_name": "Caissier Essai", "civility": "M."}


def documents(reader, who):
    seen = []
    return ReceiptDocuments(reader, Names(), who, lambda **kw: seen.append(kw) or b"%PDF"), seen


def test_a_pdf_names_the_cashier_and_the_next_copy_without_writing():
    docs, seen = documents(Reader(), actor())                 # Reader has no writing method at all
    assert docs.one(uuid4(), None) == ("REC-1", b"%PDF")
    assert (seen[0]["fmt"], seen[0]["copies"], seen[0]["receipts"][0]["cashier"], seen[0]["receipts"][0]["copy_no"]) == ("80MM", 2, "Caissier Essai", 1)


def test_a_second_copy_needs_the_reprint_right():
    with pytest.raises(PermissionError):
        documents(Reader(copies=1), actor())[0].one(uuid4(), None)
    docs, seen = documents(Reader(copies=1), actor("finance.receipts.reprint"))
    docs.one(uuid4(), "A5")
    assert seen[0]["receipts"][0]["copy_no"] == 2 and seen[0]["fmt"] == "A5"


def test_a_cashier_prints_a_selection_of_his_own_receipts_only():
    with pytest.raises(ReceiptNotFound):
        documents(Reader(OTHER), actor())[0].selection([uuid4()], None)
    docs, seen = documents(Reader(OTHER), actor("finance.cash.other.read"))
    docs.selection([uuid4()], None, offline_copy=True)
    assert seen[0]["receipts"][0]["offline_copy"] is True
    for ask in (lambda d: d.one(uuid4(), None), lambda d: d.selection([uuid4()], None), lambda d: d.of_basket(uuid4(), None)):
        with pytest.raises(ReceiptNotFound):
            ask(documents(Reader(None), actor("finance.cash.other.read"))[0])


class Queue:
    def __init__(self, status="PENDING", cashier=CASHIER, copies=0): self.status, self.cashier, self.n, self.steps = status, cashier, copies, []
    def for_update(self, pid): return QueuedReceipt(self.status, self.cashier) if self.status else None
    def copies(self, pid): return self.n
    def record_copy(self, pid): self.n += 1; self.steps.append("copy"); return self.n
    def mark(self, pid, status, reason=None): self.steps.append((status, reason)); self.status = status
    def submit_previous_days(self, cashier_id): self.steps.append(cashier_id); return 2
    def record(self, action, entity_type, entity_id, facts): self.steps.append(action)      # the audit trail, in the same order


def change(queue, status, reason=None, who=None):
    return ReceiptQueueHandler(queue, queue, who or actor()).change(ChangeReceiptStatus(UUID(int=1), status, reason))["status"]


def test_paper_is_recorded_once_then_audited():
    q = Queue()
    assert change(q, "PRINTED") == change(q, "PRINTED") == change(q, "SUBMITTED") == "PRINTED"
    assert q.steps == ["copy", "FINANCE_RECEIPT_PRINTED", ("PRINTED", None)]
    again = Queue("FAILED", copies=1)
    with pytest.raises(PermissionError):
        change(again, "PRINTED")
    assert change(again, "PRINTED", who=actor("finance.receipts.reprint")) == "PRINTED" and "FINANCE_RECEIPT_REPRINTED" in again.steps


def test_sending_to_the_printer_is_not_paper_and_is_written_once():
    q = Queue()
    assert change(q, "SUBMITTED") == change(q, "SUBMITTED") == "SUBMITTED"
    assert q.steps == [("SUBMITTED", None)]
    assert change(q, "FAILED") == "FAILED" and q.steps[-1] == ("FAILED", "Impression non confirmée")


def test_the_receipt_of_another_cashier_is_unknown():
    for q in (Queue(cashier=OTHER), Queue(status=None)):
        with pytest.raises(ReceiptNotFound):
            change(q, "PRINTED")
        assert not q.steps
    assert change(Queue(cashier=OTHER), "PRINTED", who=actor("finance.cash.other.read")) == "PRINTED"


def test_a_printed_receipt_never_goes_back():
    for wanted in ("PENDING", "FAILED"):
        with pytest.raises(AlreadyPrinted):
            must_write("PRINTED", wanted)
    assert [(a, b) for a in STATES[:2] + STATES[3:] for b in STATES if not must_write(a, b)] == [("SUBMITTED", "SUBMITTED")]


def test_previous_days_are_put_away_for_the_cashier_or_for_every_desk():
    q = Queue()
    assert ReceiptQueueHandler(q, q, actor()).put_away_previous_days() == 2
    ReceiptQueueHandler(q, q, actor("finance.cash.other.read")).put_away_previous_days()
    assert q.steps == [CASHIER, "FINANCE_RECEIPT_QUEUE_CLEARED", None, "FINANCE_RECEIPT_QUEUE_CLEARED"]
