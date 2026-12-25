"""What the school writes to the family of a pupil who misses school: administrative, clear and polite (owner, 2026-12-23).

A member reads it again and sends it himself. `letter` is for WhatsApp, `sms` says the same in few words with the name of the
school first and without « ’ » (which would double the price), `portal` is read by the parent inside the application.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from edusync.modules.attendance.domain.watch import Sign, Watched

MONTHS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre")


@dataclass(frozen=True, slots=True)
class School:
    name: str
    city: str = ""
    phone: str = ""


def _day(d: date) -> str:
    return f"{'1er' if d.day == 1 else d.day} {MONTHS[d.month - 1]} {d.year}"


def _fact(s: Sign) -> str:
    if s.code == "IN_A_ROW":
        return f"{s.count} jours d’absence de suite, depuis le {_day(s.since)}"
    if s.code == "UNJUSTIFIED":
        return f"{s.count} absences sans motif connu depuis le {_day(s.since)}"
    if s.code == "OFTEN":
        return f"{s.count} jours d’absence sur {s.out_of} jours de classe depuis la rentrée"
    return f"{s.count} retards depuis le {_day(s.since)}"


def write(school: School, *, today: date, addressee: str, child: str, class_label: str, watched: Watched) -> dict[str, str]:
    facts = [_fact(s) for s in watched.signs]
    only_late = all(s.code == "LATE" for s in watched.signs)
    call = f" au {school.phone}" if school.phone else ""
    subject = "Retards de votre enfant" if only_late else "Absences de votre enfant"
    if only_late:
        request = f"Nous vous prions de bien vouloir veiller à l’arrivée à l’heure de votre enfant. En cas de difficulté, contactez-nous{call} : nous chercherons une solution avec vous."
        short = f"Merci de veiller à son arrivée à l’heure, ou de nous contacter{call}."
    else:
        request = (f"Nous vous prions de bien vouloir nous en donner le motif, en passant à l’école ou en nous contactant{call}. "
                   "Si vous n’étiez pas au courant de ces absences, contactez-nous le plus vite possible.")
        short = f"Merci de nous en donner le motif en passant à l’école ou en nous contactant{call}. Si vous ne le saviez pas, contactez-nous vite."
    blocks = [school.name.upper(), f"{school.city + ', le' if school.city else 'Le'} {_day(today)}", f"Objet : {subject}"]
    if addressee:
        blocks.append(f"À l’attention de : {addressee}")
    blocks += ["Madame, Monsieur,", f"Selon notre registre d’appel, voici la situation de {child} ({class_label}) :", "\n".join(f"• {f}" for f in facts), request,
               "Nous vous remercions de votre collaboration et vous prions d’agréer, Madame, Monsieur, l’expression de nos sentiments distingués.",
               f"La Direction\n{school.name}" + (f"\nTél. : {school.phone}" if school.phone else "")]
    brief = f"{child} ({class_label}) : {facts[0]}. {short}"
    return {"letter": "\n\n".join(blocks), "sms": f"{school.name.upper()} : Madame, Monsieur, {brief} La Direction".replace("’", "'"),
            "portal": f"Madame, Monsieur, selon notre registre d’appel, {brief} Merci."[:600]}
