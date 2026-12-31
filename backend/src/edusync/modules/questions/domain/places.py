"""« Où sont les stocks ? », « Comment ajouter un agent ? »: every right a person holds is a question, and its screen the answer.

Nothing is listed by hand: the words of a question are looked for in the names of the rights. Every word must be found, as for
the figures: a word nobody explains gets no screen."""
from __future__ import annotations

from collections.abc import Sequence, Set
from dataclasses import dataclass
from functools import cache

from edusync.modules.questions.domain.right_names import RIGHT_NAMES
from edusync.modules.questions.domain.vocabulary import SILENT
from edusync.modules.questions.domain.words import nearest, tokens


@dataclass(frozen=True, slots=True)
class Place:
    key: str                                     # the screen the application opens
    path: str                                    # how to go there with the menu
    words: str = ""                              # other names people give to what is there


_FIN = "Finances"
CASH, CHECKOUT = Place("CASH", f"« {_FIN} », puis « Caisse »"), Place("CHECKOUT", f"« {_FIN} », puis « Encaissement »")
RECOVERY, REPORTS = Place("RECOVERY", f"« {_FIN} », puis « Recouvrement »"), Place("REPORTS", f"« {_FIN} », puis « Rapports »")
CONTROLS = Place("CONTROLS", f"« {_FIN} », puis « Décisions financières »", "bourse reduction remise")
STUDENTS, HEADCOUNTS = Place("STUDENTS", "« Élèves »", "parent parents"), Place("HEADCOUNTS", "« Effectifs & dépôts »")
PERSONNEL = Place("PERSONNEL", "« Personnel »", "enseignant enseignants professeur professeurs employe employes travailleur travailleurs")
SETTINGS, ACCESS = Place("SETTINGS", "« Paramètres »"), Place("ACCESS", "« Accès & rôles »", "mot passe compte comptes")
FOLLOW, CONDUCT = Place("FOLLOW", "« Pédagogie », puis « Suivi des cotes »", "points notes"), Place("CONDUCT", "« Pédagogie », puis « Conduite »", "discipline")
COMMUNICATIONS = Place("COMMUNICATIONS", "« Communication »", "communique communiques message messages")
# The longest beginning of a right wins.
PLACES: dict[str, Place] = {
    "finance.": CHECKOUT, "finance.cash.": CASH, "finance.payments.reverse": CASH, "finance.recovery.": RECOVERY, "finance.views.": RECOVERY,
    "finance.reports.": REPORTS, "finance.analysis.": REPORTS, "finance.decisions.": CONTROLS, "finance.responsibility.": CONTROLS, "finance.credits.": CONTROLS,
    "finance.products.": Place("PRODUCTS", f"« {_FIN} », puis les articles"), "finance.anticipation_plans.": SETTINGS,
    "students.": STUDENTS, "families.": STUDENTS, "enrollments.": STUDENTS, "migration.": STUDENTS, "migration.staff.": PERSONNEL, "migration.finance_history.": Place("IMPORT", f"« {_FIN} », puis « Import historique »"),
    "headcounts.": HEADCOUNTS, "contributions.": HEADCOUNTS, "documents.": Place("DOCUMENTS", "« Documents »"), "inventory.": Place("STEWARDSHIP", "« Intendance »", "materiel magasin"),
    "personnel.": PERSONNEL, "communications.": COMMUNICATIONS, "notifications.": Place("SUPERVISION", "« Surveillance »", "alerte alertes"), "notifications.internal.configure": COMMUNICATIONS,
    "access.": ACCESS, "audit.": ACCESS, "sync.": Place("SYNC", "« Synchronisation »"), "subscription.": Place("SUBSCRIPTION", "« Mon abonnement »"), "settings.": SETTINGS,
    "parents.": Place("PARENTS", "« Portail parents »"),
    "pedagogy.": Place("PROGRAMMES", "« Pédagogie », puis « Programmes »"), "pedagogy.attendance.": Place("ATTENDANCE", "« Pédagogie », puis « Présences »"),
    "pedagogy.grades.read": FOLLOW, "pedagogy.grades.enter": Place("MINE", "« Pédagogie », puis « Mes classes »", "points notes"), "pedagogy.teaching.own.read": Place("MINE", "« Pédagogie », puis « Mes classes »"),
    "pedagogy.conduct.": CONDUCT, "pedagogy.calendar.": Place("CALENDAR", "« Pédagogie », puis « Calendrier »"), "pedagogy.class_links.": Place("LINKS", "« Pédagogie », puis « Classes »"),
    "pedagogy.teaching.manage": Place("TEACHERS", "« Pédagogie », puis « Enseignants »")}
# What several rights show together, and that none of them names.
_MORE: tuple[tuple[str, str, Place], ...] = (
    ("pedagogy.grades.read", "Voir et imprimer les bulletins", Place("BULLETINS", "« Pédagogie », puis « Bulletins »", "resultat resultats")),
    ("pedagogy.teaching.own.read", "Voir les bulletins de ses classes", Place("BULLETINS", "« Pédagogie », puis « Bulletins »", "resultat resultats")),
    ("pedagogy.grades.read", "Voir le palmarès et les meilleurs élèves", Place("HONOURS", "« Pédagogie », puis « Palmarès »", "premier premiers")),
    ("students.directory.export", "Exporter la liste des élèves", STUDENTS), ("personnel.directory.export", "Exporter la liste du personnel", PERSONNEL),
    ("families.directory.export", "Exporter la liste des familles", STUDENTS), ("personnel.read", "Voir les enseignants et le personnel", PERSONNEL))
_ASKING = frozenset("""voir ouvrir ouvre montre montrer affiche afficher donne donner trouver trouve trouvent chercher cherche acceder aller liste
    comment combien nombre quel quelle quels quelles qui regarder consulter besoin possible""".split())
_SAME = {"telecharger": "exporter", "telecharge": "exporter", "excel": "exporter", "ajoute": "ajouter", "creation": "creer", "changer": "modifier", "corriger": "modifier", "prof": "professeur"}


@dataclass(frozen=True, slots=True)
class Found:
    right: str
    name: str
    place: Place


def place_of(right: str) -> Place | None:
    begins = [p for p in PLACES if right.startswith(p)]
    return PLACES[max(begins, key=len)] if begins else None


def _key(word: str) -> str:
    """The same key for « stock » and « stocks », « annuler » and « annule »."""
    w = word.rstrip("sx") if len(word) >= 4 else word
    return next((w[:-len(end)] for end in ("er", "ee", "e") if len(w) >= 6 and w.endswith(end)), w)


def _keys(words: Sequence[str]) -> frozenset[str]:
    return frozenset(_key(w) for w in words if w not in SILENT and w not in _ASKING)


@cache
def _catalogue() -> tuple[tuple[Found, frozenset[str], frozenset[str]], ...]:
    """(the right, the words of its name, the other words of its screen)."""
    named = [Found(right, name, place) for right, name in RIGHT_NAMES.items() if (place := place_of(right))]
    named += [Found(right, name, place) for right, name, place in _MORE]
    return tuple((f, _keys(tokens(f.name)), _keys(f.place.words.split())) for f in named)


@cache
def _words() -> tuple[str, ...]:
    return tuple(dict.fromkeys(w for f, _, _ in _catalogue() for w in (*tokens(f.name), *f.place.words.split())))


def find_places(words: Sequence[str], permissions: Set[str]) -> tuple[tuple[Found, ...], tuple[Found, ...]]:
    """(what this person may open, what exists but is not theirs). First the names that hold the words themselves, then those that
    say the least beyond the question."""
    said = [w for w in words if w not in SILENT and w not in _ASKING]
    if not any(len(w) >= 4 for w in said):
        return (), ()
    known = _words()
    wanted = [{_key(w if w in known else nearest(w, known) or w), _key(_SAME.get(w, w))} for w in said]
    fit = []
    for i, (found, name, around) in enumerate(_catalogue()):
        if all(either & (name | around) for either in wanted):
            fit.append((sum(not either & name for either in wanted), len(name - set().union(*wanted)), i, found))
    ranked = [f for *_, f in sorted(fit, key=lambda x: x[:3])]
    return tuple(f for f in ranked if f.right in permissions), tuple(f for f in ranked if f.right not in permissions)
