"""What is told to a parent, and how it is said. Pure. A lock screen may be read by anybody: it never shows a name or an amount."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, time
from decimal import Decimal

PAYMENT, CANCELLED, ABSENCE, RESULTS, MESSAGE, SUMMONS = "PAYMENT", "PAYMENT_CANCELLED", "ABSENCE", "RESULTS", "MESSAGE", "SUMMONS"
LONGEST = 600
DAYS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
MONTHS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre")
ON_LOCK_SCREEN = {PAYMENT: "Paiement reçu par l’école", CANCELLED: "Un reçu a été annulé", ABSENCE: "Votre enfant est noté absent", RESULTS: "Résultats disponibles",
                  MESSAGE: "Message de l’école", SUMMONS: "L’école vous invite"}


@dataclass(frozen=True, slots=True)
class Words:
    title: str
    body: str


def day_text(day: date) -> str:
    return f"{DAYS[day.weekday()]} {day.day}{'er' if day.day == 1 else ''} {MONTHS[day.month - 1]}"


def money(amount: Decimal, currency: str) -> str:
    whole = amount.quantize(Decimal(1)) if amount == amount.to_integral_value() else amount.quantize(Decimal("0.01"))
    return f"{whole:,}".replace(",", " ").replace(".", ",") + (" FC" if currency == "CDF" else f" {currency}")


def payment(child: str, amount: Decimal, currency: str, receipt: str) -> Words:
    return Words("Paiement reçu", f"L’école a reçu {money(amount, currency)} pour {child}. Reçu {receipt}.")


def cancelled(child: str, amount: Decimal, currency: str, receipt: str) -> Words:
    return Words("Reçu annulé", f"Le reçu {receipt} de {money(amount, currency)} pour {child} a été annulé par l’école. Si vous ne savez pas pourquoi, passez à la caisse.")


def absence(child: str, day: date) -> Words:
    return Words("Absence", f"{child} est noté(e) absent(e) ce {day_text(day)}. Si vous ne le saviez pas, contactez l’école.")


def results(child: str, period: str) -> Words:
    return Words("Résultats", f"Les résultats de {child} sont sortis : {period}.")


def message(text: str) -> Words:
    return Words("Message de l’école", _clean(text, "Écrivez le message."))


def summons(child: str, day: date, at: time, about: str, today: date) -> Words:
    if day < today:
        raise ValueError("Choisissez une date à venir.")
    return Words("Invitation à l’école", f"Nous vous prions de passer à l’école le {day_text(day)} à {at.hour} h {at.minute:02d}, au sujet de {child}. "
                 f"Motif : {_clean(about, 'Écrivez le motif.').rstrip('.')}. Merci de votre présence.")


def _clean(text: str, empty: str) -> str:
    lines = [" ".join(line.split()) for line in (text or "").strip().splitlines()]
    said = "\n".join(lines).strip()
    if len(said) < 3:
        raise ValueError(empty)
    if len(said) > LONGEST:
        raise ValueError(f"Le message est trop long : {LONGEST} caractères au plus.")
    return said
