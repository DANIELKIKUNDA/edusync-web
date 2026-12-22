from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from edusync.adapters.postgres_subscription_settlement import PostgresSubscriptionSettlementDesk


def settle_payment(conn, *, payment_id, actor_user_id=None, reason="Paiement Mobile Money confirmé") -> dict:
    """Exactly-once settlement. The payment and invoice are locked before any balance changes."""
    payment = PostgresSubscriptionSettlementDesk(conn).select_saas_payments({"id": payment_id})
    if not payment:
        raise ValueError("Paiement introuvable")
    invoice = PostgresSubscriptionSettlementDesk(conn).select_saas_invoices({"id": payment["invoice_id"]})
    if payment["status"] == "SUCCEEDED":
        return {"replayed": True, "invoice_status": invoice["status"], "paid_total": invoice["paid_total"]}
    remaining = Decimal(invoice["total"]) - Decimal(invoice["paid_total"])
    amount = Decimal(payment["amount"])
    if payment["currency"] != invoice["currency"] or amount <= 0 or amount > remaining:
        raise ValueError("Montant ou devise incompatible avec la facture")
    PostgresSubscriptionSettlementDesk(conn).update_saas_payments({"id": payment_id})
    paid = Decimal(invoice["paid_total"]) + amount
    state = "PAID" if paid == Decimal(invoice["total"]) else "PARTIALLY_PAID"
    PostgresSubscriptionSettlementDesk(conn).update_saas_invoices({"paid": paid, "status": state, "id": invoice["id"]})
    if state == "PAID" and invoice["subscription_id"]:
        subscription = PostgresSubscriptionSettlementDesk(conn).select_saas_subscriptions({"id": invoice["subscription_id"]})
        if subscription and subscription["status"] != "CANCELLED":
            new_start = max(subscription["current_period_start"], invoice["period_start"])
            new_end = max(subscription["current_period_end"], invoice["period_end"])
            PostgresSubscriptionSettlementDesk(conn).update_saas_subscriptions({"start": new_start, "end": new_end, "id": subscription["id"]})
            entitlement_end = new_end + timedelta(days=int(subscription["grace_days"]))
            PostgresSubscriptionSettlementDesk(conn).update_saas_entitlements({"end": entitlement_end, "reason": reason, "id": subscription["id"]})
            if subscription["status"] != "ACTIVE":
                PostgresSubscriptionSettlementDesk(conn).insert_saas_subscription_events({"id": subscription["id"], "school": subscription["school_id"], "actor": actor_user_id,
                              "old": subscription["status"], "reason": reason})
    return {"replayed": False, "invoice_status": state, "paid_total": paid}
