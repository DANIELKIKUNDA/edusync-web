"""What is told to a parent, and how it is said. Pure. A lock screen may be read by anybody: it never shows a name or an amount."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, time
from decimal import Decimal

PAYMENT, CANCELLED, ABSENCE, LATE, RESULTS, MESSAGE, SUMMONS, FEES = "PAYMENT", "PAYMENT_CANCELLED", "ABSENCE", "LATE", "RESULTS", "MESSAGE", "SUMMONS", "FEES"
ANNOUNCEMENT = "Communiqué de l’école"
REPEATED = 3                    # in 30 days: the notice then asks the parent to act
LONGEST = 600
DAYS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
MONTHS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre")
ON_LOCK_SCREEN = {PAYMENT: "Paiement reçu par l’école", CANCELLED: "Un reçu a été annulé", ABSENCE: "Votre enfant est noté absent", LATE: "Votre enfant est arrivé en retard", RESULTS: "Résultats disponibles",
                  MESSAGE: "Message de l’école", SUMMONS: "L’école vous invite", FEES: "Rappel de l’école"}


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


def absence(child: str, day: date, times: int = 1) -> Words:
    said = f"{child} est noté(e) absent(e) ce {day_text(day)}, sans motif connu de l’école."
    if times >= REPEATED:
        return Words("Absences répétées", f"{said} C’est la {times}e absence sans motif en 30 jours. Merci de passer à l’école pour en parler.")
    return Words("Absence", f"{said} Si vous ne le saviez pas, contactez l’école.")


def late(child: str, day: date, times: int = 1) -> Words:
    said = f"{child} est arrivé(e) en retard à l’école ce {day_text(day)}."
    if times >= REPEATED:
        return Words("Retards répétés", f"{said} C’est le {times}e retard en 30 jours. Merci d’aider l’enfant à partir plus tôt de la maison.")
    return Words("Retard", said)


def results(child: str, period: str) -> Words:
    return Words("Résultats", f"Les résultats de {child} sont sortis : {period}.")


def message(text: str) -> Words:
    return Words("Message de l’école", _clean(text, "Écrivez le message."))


def announcement(text: str) -> Words:
    return Words(ANNOUNCEMENT, _clean(text, "Écrivez le communiqué."))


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
