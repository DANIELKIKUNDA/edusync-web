"""Results of a class — pure rules taken from the parent project (V2 lot 4, owner 2026-11-22: « lis attentivement le
programme père … le non classés »). Unit-tested; the bulletin, the grade sheet and the proclamation only DISPLAY this.

Parent rules (bulletins-evaluations):
- totals are computed, never typed: TOT S1 = P1 + P2 + EX1, TOT S2 = P3 + P4 + EX2, TG = S1 + S2 (trimesters: T1, T2,
  T3 then TG). Only « calculable » courses count in the totals and the general maxima;
- there is no « absent » nor « dispensé » mark: a mandatory mark missing in a calculable course makes the pupil
  NON CLASSÉ for that column (motive: the courses missing). He stays visible, out of the ranking;
- a pupil who abandoned is counted in the statistics, out of the ranking, never among the « non classés »;
- ranking: total, then percentage, descending; same total and same percentage → same place (1, 1, 3…);
- percentage with one decimal, comma (« 63,4 % »); a mark under half of its maximum is shown in red;
- application (per simple period only) is the mention of the period's percentage (E ≥ 80 … MA < 40);
- success = ranked with at least 50 % (CriteresAnalysePedagogique.seuilReussite; the parent's statistics stop at
  « échecs = 0 », unfinished there).
A pupil transferred to another school is no longer in the class: he appears nowhere in its results.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from edusync.modules.pedagogy.domain.conduct import mention

SIMPLE = ("P1", "P2", "EX1", "P3", "P4", "EX2", "P5", "P6", "EX3")
PERIODS = ("P1", "P2", "P3", "P4", "P5", "P6")
STRUCTURES: dict[str, tuple[tuple[str, tuple[str, ...]], ...]] = {
    # (column, simple columns it adds up) — a simple column adds up itself
    "SEMESTRIEL": (("P1", ("P1",)), ("P2", ("P2",)), ("EX1", ("EX1",)), ("TOT_S1", ("P1", "P2", "EX1")),
                   ("P3", ("P3",)), ("P4", ("P4",)), ("EX2", ("EX2",)), ("TOT_S2", ("P3", "P4", "EX2")),
                   ("TG", ("P1", "P2", "EX1", "P3", "P4", "EX2"))),
    "TRIMESTRIEL": (("P1", ("P1",)), ("P2", ("P2",)), ("EX1", ("EX1",)), ("TOT_T1", ("P1", "P2", "EX1")),
                    ("P3", ("P3",)), ("P4", ("P4",)), ("EX2", ("EX2",)), ("TOT_T2", ("P3", "P4", "EX2")),
                    ("P5", ("P5",)), ("P6", ("P6",)), ("EX3", ("EX3",)), ("TOT_T3", ("P5", "P6", "EX3")),
                    ("TG", SIMPLE)),
}
LABELS = {"P1": "1re période", "P2": "2e période", "EX1": "Examen 1", "P3": "3e période", "P4": "4e période", "EX2": "Examen 2",
          "P5": "5e période", "P6": "6e période", "EX3": "Examen 3", "TOT_S1": "1er semestre", "TOT_S2": "2e semestre",
          "TOT_T1": "1er trimestre", "TOT_T2": "2e trimestre", "TOT_T3": "3e trimestre", "TG": "Année (total général)"}
SUCCESS_PERCENT = Decimal(50)


class ResultsError(ValueError):
    pass


def sources(structure: str, column: str) -> tuple[str, ...]:
    for code, src in STRUCTURES.get(structure, ()):
        if code == column:
            return src
    raise ResultsError("Colonne inconnue pour cette structure")


def percent(total: int, maximum: int) -> Decimal | None:
    if maximum <= 0:
        return None
    return (Decimal(total) * 100 / Decimal(maximum)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def show_percent(value: Decimal | None) -> str:
    return "" if value is None else f"{value:.1f}".replace(".", ",")


def is_red(value: int | None, maximum: int) -> bool:
    return value is not None and maximum > 0 and value * 2 < maximum


@dataclass(frozen=True)
class Line:
    course_code: str
    label: str
    maxima: dict[str, int]               # P1 … EX3
    calculable: bool = True
    has_exam: bool = True

    def applies(self, simple: str) -> bool:
        return self.maxima.get(simple, 0) > 0 and (self.has_exam or not simple.startswith("EX"))


def course_cell(line: Line, structure: str, column: str, marks: dict[str, int | None]) -> tuple[int | None, int]:
    """(value, maximum) of one course in one column. Value None = at least one mark missing (or nothing applies)."""
    src = [s for s in sources(structure, column) if line.applies(s)]
    maximum = sum(line.maxima[s] for s in src)
    if not src or any(marks.get(s) is None for s in src):
        return None, maximum
    return sum(marks[s] for s in src), maximum          # type: ignore[misc]


# Out of the ranking and of those who took part, each counted by its own name (a death is no dropout: owner, 2026-12-27).
GONE = ("ABANDON", "DECEASED")
DEPARTED = (*GONE, "TRANSFERRED")


@dataclass
class PupilResult:
    student_id: str
    name: str
    sex: str | None
    status: str                                          # CLASSE | NON_CLASSE | ABANDON | DECEASED
    total: int | None = None
    maximum: int = 0
    percent: Decimal | None = None
    place: int | None = None
    missing: list[str] = field(default_factory=list)     # course labels without the mark (non classé motive)
    success: bool | None = None

    @property
    def motive(self) -> str:
        if not self.missing:
            return ""
        shown = ", ".join(self.missing[:6]) + (f" et {len(self.missing) - 6} autre(s)" if len(self.missing) > 6 else "")
        return f"Cote manquante : {shown}"


def pupil_column(lines: list[Line], structure: str, column: str, marks: dict[str, dict[str, int | None]]) -> tuple[int | None, int, list[str]]:
    """Over the calculable courses: (total, general maximum, courses whose mark is missing)."""
    total, maximum, missing = 0, 0, []
    for line in lines:
        if not line.calculable:
            continue
        value, mx = course_cell(line, structure, column, marks.get(line.course_code, {}))
        if mx <= 0:
            continue
        maximum += mx
        if value is None:
            missing.append(line.label)
        else:
            total += value
    return (None if missing else total), maximum, missing


def class_results(lines: list[Line], structure: str, column: str, pupils: list[dict],
                  marks: dict[str, dict[str, dict[str, int | None]]]) -> list[PupilResult]:
    """pupils: {student_id, name, sex, left: None | 'ABANDON' | 'DECEASED' | 'TRANSFERRED'} in register order;
    marks[student_id][course_code][simple column] = value (None or absent = missing). Ranked first, then the
    non classés, then the abandons (register order inside each block)."""
    if structure not in STRUCTURES:
        raise ResultsError("Structure d’évaluation inconnue")
    sources(structure, column)
    out: list[PupilResult] = []
    for p in pupils:
        if p.get("left") == "TRANSFERRED":
            continue
        if p.get("left") in GONE:
            out.append(PupilResult(p["student_id"], p["name"], p.get("sex"), p["left"]))
            continue
        total, maximum, missing = pupil_column(lines, structure, column, marks.get(p["student_id"], {}))
        if total is None:
            out.append(PupilResult(p["student_id"], p["name"], p.get("sex"), "NON_CLASSE", maximum=maximum, missing=missing))
        else:
            pct = percent(total, maximum)
            out.append(PupilResult(p["student_id"], p["name"], p.get("sex"), "CLASSE", total, maximum, pct,
                                   success=pct is not None and pct >= SUCCESS_PERCENT))
    ranked = sorted((r for r in out if r.status == "CLASSE"), key=lambda r: (-(r.total or 0), -(r.percent or 0)))
    for i, r in enumerate(ranked):
        prev = ranked[i - 1] if i else None
        r.place = prev.place if prev and prev.total == r.total and prev.percent == r.percent else i + 1
    order = {"CLASSE": 0, "NON_CLASSE": 1, "ABANDON": 2, "DECEASED": 3}
    rank = {id(r): n for n, r in enumerate(ranked)}
    return sorted(out, key=lambda r: (order[r.status], rank.get(id(r), 0)))


def application(result: PupilResult, column: str, every_column: bool = False) -> str:
    """Parent: application exists on simple periods only — the mention of the period's percentage. The primary page has an
    application cell under every column (owner 2026-11-26): there, the mention of that column's percentage."""
    if result.percent is None or (not every_column and (column not in SIMPLE or column.startswith("EX"))):
        return ""
    return mention(int(result.percent))[0]


def conduct_periods(structure: str, column: str) -> tuple[str, ...]:
    """The periods whose conduct makes the conduct of a column: a period itself; an exam or a trimester/semester total the
    periods of its trimester/semester; the general total every period."""
    if column.startswith("EX"):
        column = next(code for code, src in STRUCTURES[structure] if column in src and len(src) == 3)
    return tuple(p for p in sources(structure, column) if not p.startswith("EX"))


def statistics(results: list[PupilResult]) -> dict:
    """The proclamation table: rows × (F, G, T) and the percentage. Unknown sex counts in T only (flagged)."""
    rows = {"inscrits": lambda r: True, "abandons": lambda r: r.status == "ABANDON", "deces": lambda r: r.status == "DECEASED",
            "participants": lambda r: r.status not in GONE, "non_classes": lambda r: r.status == "NON_CLASSE",
            "reussite": lambda r: r.status == "CLASSE" and r.success, "echec": lambda r: r.status == "CLASSE" and not r.success}
    table = {}
    for key, keep in rows.items():
        kept = [r for r in results if keep(r)]
        table[key] = {"F": sum(1 for r in kept if r.sex == "F"), "G": sum(1 for r in kept if r.sex == "M"), "T": len(kept)}
    base = {"inscrits": None, "abandons": "inscrits", "deces": "inscrits", "participants": "inscrits",
            "non_classes": "participants", "reussite": "participants", "echec": "participants"}
    for key, over in base.items():
        whole = table[over]["T"] if over else 0
        table[key]["percent"] = percent(table[key]["T"], whole) if over and whole else None
    table["sexe_manquant"] = [r.name for r in results if r.sex not in ("F", "M")]
    return table
