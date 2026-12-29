from __future__ import annotations

import hashlib
import json
import logging
from decimal import Decimal

from fastapi import APIRouter, Depends, Header, HTTPException, Request

from edusync.adapters.mobile_money import verify_signature
from edusync.adapters.postgres_payment_webhooks import PostgresPaymentWebhookDesk
from edusync.adapters.postgres_subscription_settlement import PostgresSettlementBook
from edusync.bootstrap.dependencies import get_services
from edusync.bootstrap.services import AppServices
from edusync.modules.subscriptions.application.settlement import SettlePaymentHandler

router = APIRouter(tags=["Webhooks de paiement d’abonnement"])
log = logging.getLogger("edusync.subscriptions.webhooks")


@router.post("/{provider}")
async def receive_payment_webhook(provider: str, request: Request,
                                  signature: str | None = Header(None, alias="X-EduSync-Signature"),
                                  services: AppServices = Depends(get_services)):
    raw = await request.body()
    provider = provider.strip().upper()
    digest = hashlib.sha256(raw).hexdigest()
    verified = verify_signature(services.settings.mobile_money_webhook_secret, raw, signature)
    if not verified:
        # Nothing is written for an unsigned request (an open endpoint must not fill the database); a log is enough.
        log.warning("webhook de paiement refusé : signature invalide (fournisseur %s, empreinte %s)", provider[:40], digest[:16])
        raise HTTPException(401, "Signature du fournisseur de paiement invalide")
    # The event identity is taken from the signed body only. The X-Provider-Event-Id header is not covered by the
    # signature: trusting it would let a captured message be replayed under a new identity (review 2026-11-21).
    try:
        signed_event = json.loads(raw).get("event_id")
    except (ValueError, AttributeError):
        signed_event = None
    event_id = (str(signed_event).strip() if signed_event else digest)[:180]
    with services.platform_db.platform_transaction() as conn:
        outcome = _process(conn, provider=provider, event_id=event_id, digest=digest, raw=raw, blocking=services.settings.subscription_blocking)
    # Raised only AFTER the commit: a rejection stays recorded (it was rolled back when raised inside the transaction).
    if outcome[0] != 200:
        raise HTTPException(outcome[0], outcome[1])
    return {"accepted": True, **outcome[1]}


def _reject(conn, *, provider: str, event_id: str, code: str) -> None:
    PostgresPaymentWebhookDesk(conn).update_saas_payment_webhooks({"provider": provider, "event": event_id, "code": code})


def _process(conn, *, provider: str, event_id: str, digest: str, raw: bytes, blocking: bool) -> tuple[int, object]:
    inserted = PostgresPaymentWebhookDesk(conn).insert_saas_payment_webhooks({"provider": provider, "event": event_id, "hash": digest})
    if inserted is None:
        return 200, {"replayed": True}
    try:
        data = json.loads(raw)
        provider_reference = str(data["provider_reference"])
        status = str(data["status"]).upper()
        amount = Decimal(str(data["amount"]))
        currency = str(data["currency"]).upper()
    except (KeyError, TypeError, ValueError, AttributeError, ArithmeticError, json.JSONDecodeError):
        _reject(conn, provider=provider, event_id=event_id, code="INVALID_PAYLOAD")
        return 400, "Événement de paiement invalide"
    payment = PostgresPaymentWebhookDesk(conn).select_saas_payments({"provider": provider, "reference": provider_reference})
    if not payment or Decimal(payment["amount"]) != amount or payment["currency"] != currency:
        _reject(conn, provider=provider, event_id=event_id, code="PAYMENT_MISMATCH")
        return 409, "Le paiement ne correspond pas à la demande enregistrée"
    if status == "SUCCEEDED":
        settled = SettlePaymentHandler(PostgresSettlementBook(conn), blocking).settle(payment["id"])
    elif status in {"FAILED", "CANCELLED", "EXPIRED"}:
        if payment["status"] != "SUCCEEDED":
            PostgresPaymentWebhookDesk(conn).update_saas_payments({"status": status, "code": str(data.get("failure_code") or status)[:80],
                 "message": str(data.get("message") or "Paiement non abouti")[:240], "id": payment["id"]})
        settled = {"replayed": payment["status"] == "SUCCEEDED"}
    else:
        settled = {"replayed": payment["status"] == "PENDING"}
    PostgresPaymentWebhookDesk(conn).update_saas_payment_webhooks_2({"provider": provider, "event": event_id})
    return 200, settled
