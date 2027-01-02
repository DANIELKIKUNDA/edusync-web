"""The words of the reminders: polite, administrative, with the name of the school. Pure text."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from edusync.modules.subscriptions.domain.renewal import Period, Step


@dataclass(frozen=True, slots=True)
class Claim:
    """An invoice with something left to pay."""
    number: str
    school: str
    left: Decimal
    currency: str
    period: Period
    due_on: date


def _day(value: date) -> str:
    return value.strftime("%d/%m/%Y")


def _money(amount: Decimal, currency: str) -> str:
    text = f"{amount:,.2f}".replace(",", " ").replace(".", ",")
    return f"{text.removesuffix(',00')} {'FC' if currency == 'CDF' else '$'}"


_TITLES = {Step.ISSUED: "Votre facture EduSync est prête", Step.SOON: "Votre facture EduSync arrive à échéance", Step.DUE: "Votre facture EduSync est à payer aujourd’hui"}


def to_school(claim: Claim, step: Step, today: date) -> tuple[str, str]:
    amount, covers = _money(claim.left, claim.currency), f"du {_day(claim.period.start)} au {_day(claim.period.last_day)}"
    if step.late:
        title = "Rappel : votre facture EduSync est en retard"
        when = f"Elle devait être payée le {_day(claim.due_on)}, il y a {(today - claim.due_on).days} jours."
    else:
        title = _TITLES[step]
        when = "Elle est à payer aujourd’hui." if step is Step.DUE else f"Elle est à payer au plus tard le {_day(claim.due_on)}."
    return title, (f"À la direction de {claim.school}. Reste à payer : {amount}, pour l’abonnement EduSync {covers} (facture {claim.number}). {when} "
                   "Si le paiement est déjà fait, merci de nous envoyer la preuve. Nous vous remercions de votre confiance.")


def to_managers(claim: Claim, today: date, phone: str | None, *, reached: bool = True) -> tuple[str, str]:
    """Late, or a school where nobody could be told: a reminder never disappears in silence."""
    days = (today - claim.due_on).days
    when = f"depuis {days} jours" if days > 0 else f"pour le {_day(claim.due_on)}"
    alone = "" if reached else " Personne dans cette école n’a reçu le message dans EduSync : appelez-la."
    call = f" Téléphone de l’école : {phone}." if phone else ""
    title = f"Facture en retard : {claim.school}" if days > 0 else f"École à appeler pour sa facture : {claim.school}"
    return title[:180], f"{claim.school} doit encore {_money(claim.left, claim.currency)} {when} (facture {claim.number}).{alone}{call}"
