"""The letter of the school to a family (owner, 2026-12-23: « une formulation administrative, la personne doit comprendre que
le message vient de telle école, un message clair et poli »). Pure text: a member reads it again, changes it if he wants and
sends it himself — the agent never sends anything to a parent.

`letter` is for WhatsApp; `sms` says the same in a few lines, the name of the school first. The SMS avoids « ’ » and « ç »: one
such character makes the operators count (and bill) about twice as many messages."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Mapping

MONTHS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre")


@dataclass(frozen=True, slots=True)
class School:
    name: str
    city: str = ""
    phone: str = ""


def _day(d: date) -> str:
    return f"{'1er' if d.day == 1 else d.day} {MONTHS[d.month - 1]} {d.year}"


def _money(amounts: Mapping[str, Decimal]) -> str:
    def one(currency: str, value: Decimal) -> str:
        whole, cents = divmod(int(round(Decimal(value) * 100)), 100)
        return f"{whole:,}".replace(",", " ") + (f",{cents:02d}" if cents else "") + (" FC" if currency == "CDF" else f" {currency}")
    return " et ".join(one(c, amounts[c]) for c in sorted(amounts))


def _and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} et {items[-1]}"


def write(school: School, *, today: date, year_label: str, addressee: str, children: list[Mapping[str, Any]], total: Mapping[str, Decimal],
          broken_promise: date | None = None, disputes: bool = False) -> dict[str, str]:
    """`children`: name, class_label, owes (months and fees in order), amounts per currency."""
    lines = [f"• {c['name']} ({c['class_label']}) : {_and(c['owes'])}, soit {_money(c['amounts'])}" for c in children]
    due = _money(total)
    call = f" au {school.phone}" if school.phone else ""
    if disputes:
        subject = f"Vérification de votre compte, année scolaire {year_label}"
        opening = "Vous avez bien voulu nous signaler un désaccord au sujet des frais scolaires. Selon nos écritures, la situation est la suivante :"
        request = (f"Nous vous prions de bien vouloir passer à l’école avec vos reçus, ou de nous contacter{call}, afin que nous vérifiions ensemble votre compte.")
        brief = f"au sujet de votre désaccord sur les frais scolaires ({due}), nous vous prions de passer à l’école avec vos preuves de paiement, ou de nous contacter{call}, afin de vérifier ensemble votre compte."
    else:
        subject = f"Rappel des frais scolaires, année scolaire {year_label}"
        opening = "Sauf erreur ou omission de notre part, les frais scolaires suivants restent à régler :"
        brief = f"sauf erreur de notre part, {due} de frais scolaires restent à régler pour {_and([c['name'] for c in children])}."
        if broken_promise:
            opening = f"Vous aviez bien voulu nous annoncer un paiement pour le {_day(broken_promise)}. {opening}"
            brief = f"vous aviez annoncé un paiement pour le {_day(broken_promise)}. S{brief[1:]}"
        request = f"Nous vous prions de bien vouloir passer à la caisse de l’école. En cas de difficulté, n’hésitez pas à nous contacter{call} : nous chercherons une solution avec vous."
        brief += f" Nous vous prions de passer à la caisse de l’école ou de nous contacter{call}. Si vous avez déjà payé, veuillez nous présenter votre preuve de paiement."
    blocks = [school.name.upper(), f"{school.city + ', le' if school.city else 'Le'} {_day(today)}", f"Objet : {subject}"]
    if addressee:
        blocks.append(f"À l’attention de : {addressee}")
    blocks += ["Madame, Monsieur,", opening, "\n".join(lines)]
    if len(children) > 1:
        blocks.append(f"Total : {due}")
    blocks.append(request)
    if not disputes:
        blocks.append("Si vous avez déjà payé, nous vous prions de nous excuser et de nous présenter votre reçu afin de mettre votre compte à jour.")
    blocks += ["Nous vous remercions de votre confiance et vous prions d’agréer, Madame, Monsieur, l’expression de nos sentiments distingués.",
               f"La Direction\n{school.name}" + (f"\nTél. : {school.phone}" if school.phone else "")]
    return {"letter": "\n\n".join(blocks), "sms": f"{school.name.upper()} : Madame, Monsieur, {brief} Merci. La Direction".replace("’", "'")}
