from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest

from edusync.adapters.mobile_money import HttpMobileMoney, mobile_money, sign_payload, verify_signature
from edusync.modules.subscriptions.application.mobile_money import StartMobilePayment, StartMobilePaymentHandler
from edusync.modules.subscriptions.domain.mobile_money import PaymentProviderUnavailable, provider_status
from edusync.shared.application.errors import NotFound
from edusync.shared.domain.errors import RuleViolation

_ADAPTERS = ('postgres_payment_webhooks', 'postgres_school_subscription')

def _adapters() -> str:
    """The SQL moved to adapters (architecture of 20/12/2026): the checks look there too."""
    return "".join((Path(__file__).resolve().parents[1] / "src/edusync/adapters" / f"{n}.py").read_text(encoding="utf-8")
                   for n in _ADAPTERS)


ROOT = Path(__file__).resolve().parents[2]
MIGRATION = (ROOT / "backend/migrations/0121_saas_mobile_money_checkout.sql").read_text()
SCHOOL = (ROOT / "backend/src/edusync/modules/subscriptions/api/school_router.py").read_text()
WEBHOOK = (ROOT / "backend/src/edusync/modules/subscriptions/api/payment_webhooks.py").read_text()


def test_webhook_hmac_is_exact_and_rejects_tampering():
    body = b'{"provider_reference":"P-1","status":"SUCCEEDED"}'
    signature = sign_payload("secret", body)
    assert verify_signature("secret", body, signature)
    assert verify_signature("secret", body, "sha256=" + signature)
    assert not verify_signature("secret", body + b" ", signature)
    assert not verify_signature("", body, signature)


SCHOOL_ID, INVOICE, PAYMENT = UUID(int=1), UUID(int=2), UUID(int=0xABCDEF12 << 96)
NOW = datetime(2026, 12, 26, 9, tzinfo=timezone.utc)


class Book:
    def __init__(self, **invoice):
        self.row = {"status": "ISSUED", "total": Decimal("50.00"), "paid_total": Decimal("20.00"), "currency": "USD", **invoice}
        self.written = []

    def invoice(self, invoice_id, school_id):
        return self.row if (invoice_id, school_id) == (INVOICE, SCHOOL_ID) else None

    def open_payment(self, payment_id, invoice_id, school_id, request, *, provider, expires):
        self.written.append(("open", request.payment_reference, request.masked_phone, provider, expires))

    def provider_unavailable(self, payment_id, message):
        self.written.append(("unavailable", message))

    def asked(self, payment_id, initiation):
        self.written.append(("asked", initiation.provider_reference))


def start(book, mode="sandbox", *, amount="30.00", school=SCHOOL_ID):
    settings = SimpleNamespace(mobile_money_mode=mode, mobile_money_callback_url="https://x.example/cb", mobile_money_api_base="",
                               mobile_money_api_key="", mobile_money_timeout_seconds=1)
    handler = StartMobilePaymentHandler(book, mobile_money(settings), "GENERIC", timedelta(minutes=15))
    return handler.start(StartMobilePayment(PAYMENT, INVOICE, school, "+243812345678", Decimal(amount)), today=NOW.date(), now=NOW)


def test_a_payment_asks_the_provider_and_never_writes_the_whole_number():
    book = Book()
    request, initiation = start(book)
    assert request.payment_reference == "MOB-20261226-ABCDEF12" and initiation.status == "PENDING"
    assert book.written == [("open", "MOB-20261226-ABCDEF12", "+243•••••678", "GENERIC", NOW + timedelta(minutes=15)),
                            ("asked", initiation.provider_reference)]
    assert "body.phone" not in SCHOOL.replace("actor.school_id, body.phone, body.amount", "").replace('"phone": body.phone},', "")
    assert "WHERE id=:id AND school_id=:school FOR UPDATE" in _adapters() and "payer_phone_masked" in _adapters()
    assert 'actor.require("subscription.payment.create")' in SCHOOL


def test_only_a_payable_invoice_of_the_school_within_what_is_left():
    with pytest.raises(NotFound):
        start(Book(), school=UUID(int=9))
    for status in ("DRAFT", "VOID", "REFUNDED", "PAID"):
        with pytest.raises(NotFound):
            start(Book(status=status))
    book = Book()
    with pytest.raises(RuleViolation, match="dépasse le solde de 30.00 USD") as refused:
        start(book, amount="30.01")
    assert refused.value.status == 409 and book.written == []


def test_a_closed_or_badly_configured_provider_is_said_and_noted():
    for mode, words in (("disabled", "pas encore activé"), ("live", "incomplète")):
        book = Book()
        with pytest.raises(PaymentProviderUnavailable, match=words) as refused:
            start(book, mode)
        assert refused.value.status == 503 and [w[0] for w in book.written] == ["open", "unavailable"]


def test_live_calls_and_answers(monkeypatch):
    import edusync.adapters.mobile_money as adapter
    seen = {}

    class Answer:
        def __init__(self, raw): self.raw = raw
        def __enter__(self): return self
        def __exit__(self, *_): return False
        def read(self, _): return self.raw

    provider = HttpMobileMoney("https://pay.example/", "key", "https://x.example/cb", 5)
    request = start(Book())[0]

    def answers(raw):
        def call(sent, timeout):
            seen.update(url=sent.full_url, key=sent.get_header("Idempotency-key"), body=sent.data, timeout=timeout)
            return Answer(raw)
        monkeypatch.setattr(adapter, "urlopen", call)
    answers(b'{"provider_reference":"P-1","status":"weird"}')
    done = provider.ask(request)
    assert (done.provider_reference, done.status) == ("P-1", "PENDING")
    assert seen["url"] == "https://pay.example/payments" and seen["key"] == request.payment_reference and b'"amount":"30.00"' in seen["body"]
    for raw in (b"not json", b"[]", b"{}"):
        answers(raw)
        with pytest.raises(PaymentProviderUnavailable, match="Réponse invalide"):
            provider.ask(request)

    def down(*_, **__):
        raise TimeoutError
    monkeypatch.setattr(adapter, "urlopen", down)
    with pytest.raises(PaymentProviderUnavailable, match="momentanément"):
        provider.ask(request)
    assert provider_status("succeeded") == "SUCCEEDED"


def test_only_signed_exact_webhook_settles_and_replays_are_ignored():
    assert "verify_signature" in WEBHOOK
    assert "ON CONFLICT(provider,provider_event_id) DO NOTHING" in (WEBHOOK + _adapters())
    assert "Decimal(payment[\"amount\"]) != amount" in WEBHOOK
    assert "SettlePaymentHandler(PostgresSettlementBook(conn), blocking).settle(payment[\"id\"])" in WEBHOOK
    assert "signature_verified" in (WEBHOOK + _adapters())


def test_migration_is_least_privilege_reversible_and_provisioned():
    assert "subscription.payment.create" in MIGRATION
    assert "GRANT UPDATE ON saas_payment_webhooks TO edusync_platform" in MIGRATION
    assert "0121_saas_mobile_money_checkout.sql" in (ROOT / "backend/scripts/provision_database.py").read_text()
    assert (ROOT / "backend/migrations/rollback/0121_saas_mobile_money_checkout.sql").exists()
