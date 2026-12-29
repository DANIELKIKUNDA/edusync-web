from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.exc import IntegrityError

from edusync.adapters.mobile_money import mobile_money
from edusync.adapters.postgres_school_subscription import PostgresMobilePaymentBook, PostgresSchoolSubscriptionDesk
from edusync.adapters.postgres_idempotency import PostgresIdempotencyRepository
from edusync.adapters.postgres_trials import today_in_congo, trial_queries
from edusync.bootstrap.dependencies import get_services, require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.modules.subscriptions.application.mobile_money import StartMobilePayment, StartMobilePaymentHandler
from edusync.shared.application.context import ActorContext
from edusync.shared.application.idempotency import IdempotentExecutor
from edusync.shared.domain.concurrency import IdempotencyConflict, IdempotencyInProgress

router = APIRouter(tags=["Abonnement EduSync de l’école"])


class MobileMoneyPayment(BaseModel):
    phone: str = Field(min_length=9, max_length=24)
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)

    @field_validator("phone")
    @classmethod
    def normalize_drc_phone(cls, value: str) -> str:
        digits = "".join(c for c in value if c.isdigit())
        if digits.startswith("0"):
            digits = "243" + digits[1:]
        if not (digits.startswith("243") and len(digits) == 12):
            raise ValueError("Numéro Mobile Money congolais invalide")
        return "+" + digits


def _idempotency_key(value: str | None) -> str:
    key = (value or "").strip()
    if not key or len(key) > 180:
        raise HTTPException(400, "En-tête Idempotency-Key obligatoire et limité à 180 caractères")
    return key


def _json(row) -> dict:
    return {key: (format(value, "f") if isinstance(value, Decimal)
                  else value.isoformat() if hasattr(value, "isoformat") else value)
            for key, value in dict(row).items()}


@router.get("/account")
def school_subscription_account(actor: ActorContext = Depends(require_school_actor),
                                services: AppServices = Depends(get_services)):
    """Read model bound to the school in the signed token; never accepts a school_id from the client."""
    actor.require("subscription.account.read")
    if actor.school_id is None:
        raise HTTPException(403, "Espace école requis")
    school_id = actor.school_id
    with services.platform_db.platform_transaction() as conn:
        subscription = PostgresSchoolSubscriptionDesk(conn).select_saas_subscriptions({"school": school_id})
        trial = trial_queries(conn).of(school_id, today_in_congo())
        if subscription is None:
            return {"subscription": None, "trial": trial, "modules": [], "invoices": [], "payments": []}
        subscription_id = subscription["id"]
        modules = PostgresSchoolSubscriptionDesk(conn).select_saas_entitlements({"school": school_id, "subscription": subscription_id})
        invoices = PostgresSchoolSubscriptionDesk(conn).select_saas_invoices({"school": school_id, "subscription": subscription_id})
        payments = PostgresSchoolSubscriptionDesk(conn).select_saas_payments({"school": school_id, "subscription": subscription_id})
    return {"subscription": _json(subscription), "trial": None, "modules": [_json(row) for row in modules],
            "invoices": [_json(row) for row in invoices], "payments": [_json(row) for row in payments]}


@router.post("/invoices/{invoice_id}/mobile-money", status_code=202)
def initiate_school_payment(invoice_id: UUID, body: MobileMoneyPayment, response: Response,
                            idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
                            actor: ActorContext = Depends(require_school_actor),
                            services: AppServices = Depends(get_services)):
    """Initiate only for the token school. Success is never trusted here; only a signed webhook settles money."""
    actor.require("subscription.payment.create")
    if actor.school_id is None:
        raise HTTPException(403, "Espace école requis")
    key = _idempotency_key(idempotency_key)
    payment_id, settings = uuid4(), services.settings
    try:
        with services.platform_db.platform_transaction() as conn:
            def action():
                handler = StartMobilePaymentHandler(PostgresMobilePaymentBook(conn), mobile_money(settings), settings.mobile_money_provider.strip().upper(),
                                                    timedelta(minutes=settings.mobile_money_payment_ttl_minutes))
                asked, initiated = handler.start(StartMobilePayment(payment_id, invoice_id, actor.school_id, body.phone, body.amount),
                                                 today=date.today(), now=datetime.now(UTC))
                return 202, {"id": str(payment_id), "payment_reference": asked.payment_reference,
                             "provider_reference": initiated.provider_reference, "status": "PENDING",
                             "amount": format(body.amount, "f"), "currency": asked.currency,
                             "message": "Confirmez la demande sur votre téléphone. La facture sera mise à jour automatiquement."}
            result = IdempotentExecutor(PostgresIdempotencyRepository(conn)).execute(
                scope_key=str(actor.school_id), idempotency_key=key, operation="SAAS_MOBILE_MONEY_INITIATE",
                payload={"invoice_id": str(invoice_id), "amount": format(body.amount, "f"), "phone": body.phone},
                school_id=str(actor.school_id), actor_user_id=str(actor.user_id), action=action)
        response.status_code = result.status_code
        response.headers["Idempotent-Replayed"] = "true" if result.replayed else "false"
        return result.body
    except (IdempotencyConflict, IdempotencyInProgress, IntegrityError) as exc:
        raise HTTPException(409, "Cette demande de paiement existe déjà ou est en cours") from exc

