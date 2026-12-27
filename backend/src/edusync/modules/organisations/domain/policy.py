"""What an organisation sees of its schools: its own policy (owner, 2026-12-26: « chaque organisation peut avoir sa propre politique »).

Two starting models. A private promoter follows everything. A coordination or the public schools follow the schooling only:
seeing the money would be entering the administration of a local school. That refusal stands in ONE place, `_CLOSED_TO`: the
day the field asks for it, it is opened here and nowhere else."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace

from edusync.modules.organisations.domain.organisation import CHANGED_ELSEWHERE, COORDINATION, PRIVATE, PUBLIC
from edusync.modules.school_modules.domain.catalog import FINANCE, PEDAGOGY
from edusync.shared.domain.errors import RuleViolation

HEADCOUNTS, MOVEMENTS, ATTENDANCE, RESULTS = "HEADCOUNTS", "MOVEMENTS", "ATTENDANCE", "RESULTS"
MONEY, PUPIL_NAMES, FAMILIES, ENTER_SCHOOL = "MONEY", "PUPIL_NAMES", "FAMILIES", "ENTER_SCHOOL"
SUBJECTS = {HEADCOUNTS: "Effectifs", MOVEMENTS: "Abandons, transferts et autres mouvements", ATTENDANCE: "Présences des élèves",
            RESULTS: "Résultats scolaires", MONEY: "Argent : montants attendus, payés et restants", PUPIL_NAMES: "Noms des élèves",
            FAMILIES: "Familles et numéros de téléphone", ENTER_SCHOOL: "Entrer dans l’école, en lecture seule"}

_ALWAYS = frozenset({HEADCOUNTS})                                          # an organisation that sees nothing has no reason to be
_CLOSED_TO = {PRIVATE: frozenset(), COORDINATION: frozenset({MONEY}), PUBLIC: frozenset({MONEY})}
_SCHOOLING = frozenset({HEADCOUNTS, MOVEMENTS})
_MODELS = {PRIVATE: frozenset(SUBJECTS), COORDINATION: _SCHOOLING, PUBLIC: _SCHOOLING}
_NEEDS = {FAMILIES: PUPIL_NAMES, ENTER_SCHOOL: PUPIL_NAMES}                # both show pupils by name
_MODULE_OF = {MONEY: FINANCE, RESULTS: PEDAGOGY, ATTENDANCE: PEDAGOGY}     # the school may not have it: nothing to show there
DROPOUT_ALERT, PAYMENT_ALERT = 10, 60

OPEN, CLOSED, FORBIDDEN, NO_MODULE = "OPEN", "CLOSED", "FORBIDDEN", "NO_MODULE"


def _percent(value: int, words: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 100:
        raise RuleViolation(f"{words} : un pourcentage de 1 à 100.", 422)
    return value


@dataclass(frozen=True, slots=True)
class Policy:
    kind: str
    chosen: frozenset[str]
    dropout_alert: int = DROPOUT_ALERT
    payment_alert: int = PAYMENT_ALERT
    version: int = 1

    @classmethod
    def model(cls, kind: str) -> "Policy":
        return cls(kind, _MODELS[kind])

    @property
    def visible(self) -> frozenset[str]:
        """The answer the server obeys: the type of the organisation has the last word, whatever was recorded."""
        return (self.chosen | _ALWAYS) - _CLOSED_TO[self.kind]

    def visible_at(self, modules: Iterable[str]) -> frozenset[str]:
        """In one school: a subject whose module the school does not have shows nothing."""
        held = frozenset(modules)
        return frozenset(s for s in self.visible if _MODULE_OF.get(s) is None or _MODULE_OF[s] in held)

    def changed(self, subjects: Iterable[str], *, dropout_alert: int, payment_alert: int, version: int) -> "Policy":
        if version != self.version:
            raise RuleViolation(CHANGED_ELSEWHERE)
        wanted = frozenset(subjects) | _ALWAYS
        if wanted - set(SUBJECTS):
            raise RuleViolation("Réglage inconnu.", 422)
        if wanted & _CLOSED_TO[self.kind]:
            raise RuleViolation("Ce type d’organisation ne voit pas l’argent des écoles.", 422)
        for subject, needed in _NEEDS.items():
            if subject in wanted and needed not in wanted:
                raise RuleViolation(f"« {SUBJECTS[subject]} » demande aussi « {SUBJECTS[needed]} ».", 422)
        return replace(self, chosen=wanted, dropout_alert=_percent(dropout_alert, "Alerte des abandons"),
                       payment_alert=_percent(payment_alert, "Alerte des paiements"), version=self.version + 1)

    def for_kind(self, kind: str) -> "Policy":
        """Another type: the choices stay, less what the new type may never see. Nothing opens by itself."""
        return self if kind == self.kind else replace(self, kind=kind, chosen=self.chosen - _CLOSED_TO[kind], version=self.version + 1)

    def explained(self, modules: Iterable[str] | None = None) -> list[dict[str, str | bool | None]]:
        """Each subject with its state, for the settings and for the school that reads what is seen of it."""
        here = self.visible if modules is None else self.visible_at(modules)

        def state(subject: str) -> str:
            if subject in here:
                return OPEN
            if subject in _CLOSED_TO[self.kind]:
                return FORBIDDEN
            return NO_MODULE if subject in self.visible else CLOSED
        return [{"code": code, "label": label, "state": state(code), "fixed": code in _ALWAYS, "needs": _NEEDS.get(code)}
                for code, label in SUBJECTS.items()]
