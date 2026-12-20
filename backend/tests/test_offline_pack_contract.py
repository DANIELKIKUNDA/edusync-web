"""Owner decision 2026-10-25: the school works without internet, then synchronises. The offline pack gives the cash desk
what it needs without network (pupils of the active year + payable charges with the SAME eligibility as balance());
payments recorded offline are replayed with their Idempotency-Key and re-checked by the server."""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

from edusync.modules.finance_checkout.application.account_queries import PupilAccounts
from edusync.modules.finance_checkout.domain.models import DueCharge

ROOT = Path(__file__).resolve().parents[2]
ROUTER = (ROOT / "backend/src/edusync/modules/finance_checkout/api/router.py").read_text(encoding="utf-8")
READER = (ROOT / "backend/src/edusync/adapters/postgres_pupil_accounts.py").read_text(encoding="utf-8")
OUTBOX = (ROOT / "frontend/src/offline/outbox.ts").read_text(encoding="utf-8")
CONN = (ROOT / "frontend/src/platform/connectivity.ts").read_text(encoding="utf-8")


def test_offline_pack_is_permissioned_and_read_only():
    body = ROUTER.split("@router.get('/offline-pack')", 1)[1].split("@router.", 1)[0]
    assert "need(actor,'finance.checkout.offline_cash')" in body and "need(actor,'finance.checkout.balance.read')" in body
    assert "INSERT" not in body.upper() and "UPDATE" not in body.upper()


class Reader:
    """Two pupils in memory; counts the reads: the whole school must not cost one read per pupil."""
    def __init__(self, charges): self.by, self.reads = charges, 0
    def pupils_of_the_year(self, limit): return [{"enrollment_id": e} for e in self.by]
    def charges(self, ids): self.reads += 1; return {e: [({"id": c.id}, c) for c in self.by[e]] for e in ids}
    def required_at_enrollment(self, ids): self.reads += 1; return {}
    def payment_plans(self): return {}


def test_pack_reuses_the_cash_desk_eligibility():
    month = lambda label, order, paid=0: DueCharge(uuid4(), label, "CDF", Decimal(100), Decimal(paid), "MONTHLY", label, order, "MONTHLY:SCOLARITE")
    one, two = uuid4(), uuid4()
    reader = Reader({one: [month("Septembre", 1, 100), month("Octobre", 2), month("Novembre", 3)], two: [month("Septembre", 1)]})
    pack = PupilAccounts(reader).without_network()
    assert reader.reads == 2
    assert [x["eligible"] for x in pack["balances"][str(one)]] == [True, False] and pack["balances"][str(one)][1]["lock_reason"] == "Octobre doit être soldé d’abord"
    assert {e: PupilAccounts(reader).balance(e) for e in (one, two)} == {UUID(k): v for k, v in pack["balances"].items()}
    assert "y.status='ACTIVE'" in READER


def test_outbox_replays_with_the_same_idempotency_key_and_keeps_refusals():
    assert "'Idempotency-Key': r.idempotencyKey" in OUTBOX and "status: 'CONFLICT'" in OUTBOX
    assert "store.add(req)" in OUTBOX and "db.transaction(REQ, 'readwrite')" in OUTBOX                                     # never overwrite an operation
    assert "Authorization" not in OUTBOX.split("const req: OutboxRequest", 1)[1].split(";", 1)[0]
    for path in ("enrollments\\/family", "checkout\\/collect$", "checkout\\/family-collect", "cash\\/expenses"):
        assert path in OUTBOX
    assert "queueable=school && !read && !replay" in CONN             # the platform stays read-only offline
