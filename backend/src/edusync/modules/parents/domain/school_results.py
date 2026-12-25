"""The proclaimed results, read with a parent: how many failures, in which courses, what to do at home. Pure."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class Course:
    label: str
    points: int | None              # None: the mark is missing
    maximum: int
    counts: bool = True             # a course outside the total is shown, never called a failure

    @property
    def failed(self) -> bool:
        """The red of the bulletin: under half of the maximum."""
        return self.counts and self.points is not None and self.points * 2 < self.maximum

    @property
    def share(self) -> Decimal:
        return Decimal(self.points or 0) / self.maximum if self.maximum else Decimal(1)


def failures(courses: list[Course]) -> list[Course]:
    """The weakest first; between two equal ones, the course that weighs more."""
    return sorted((c for c in courses if c.failed), key=lambda c: (c.share, -c.maximum, c.label))


def advice(courses: list[Course]) -> list[str]:
    """Simple words, things any parent can do, even one who did not study."""
    bad = failures(courses)
    missing = [c.label for c in courses if c.counts and c.points is None]
    out = []
    if missing:
        out.append(f"Il manque des points en {_list(missing)}. Demandez à l’école ce que votre enfant doit encore faire.")
    if not bad:
        return out + ([] if missing else ["Aucun échec. Félicitez votre enfant : un encouragement aide à continuer."])
    out.append(f"Commencez par {_list([c.label for c in bad[:2]])} : c’est là que votre enfant a le plus besoin d’aide.")
    out.append("Chaque soir, demandez-lui de vous montrer son cahier et de vous expliquer la leçon du jour, même 20 minutes.")
    if len(bad) >= 3:
        out.append(f"Avec {len(bad)} échecs, passez à l’école cette semaine pour parler avec le titulaire de la classe.")
    else:
        out.append(f"Demandez à l’enseignant {'de ce cours' if len(bad) == 1 else 'de ces cours'} quels exercices refaire à la maison.")
    return out


def _list(names: list[str]) -> str:
    shown = names if len(names) <= 4 else names[:3] + [f"{len(names) - 3} autres cours"]
    return shown[0] if len(shown) == 1 else ", ".join(shown[:-1]) + " et " + shown[-1]
