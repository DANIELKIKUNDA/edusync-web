"""What a bulletin says: everything written for one pupil, the maxima of the programme, the total of a group of courses. Pure."""
from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass, field

from edusync.modules.pedagogy.domain import conduct as cd
from edusync.modules.pedagogy.domain import results as rs

SEMESTER_COLUMNS = ("P1", "P2", "EX1", "TOT_S1", "P3", "P4", "EX2", "TOT_S2", "TG")
TRIMESTER_COLUMNS = ("P1", "P2", "EX1", "TOT_T1", "P3", "P4", "EX2", "TOT_T2", "P5", "P6", "EX3", "TOT_T3", "TG")
PRIMARY_MAX = {"MAX_P": "P1", "MAX_EX1": "EX1", "MAX_T1": "TOT_T1", "MAX_EX2": "EX2", "MAX_T2": "TOT_T2", "MAX_EX3": "EX3", "MAX_T3": "TOT_T3",
               "MAX_TG": "TG"}
DOMAIN_MAX = {"MAX_P1": "P1", "MAX_EX1": "EX1", "MAX_S1": "TOT_S1", "MAX_P3": "P3", "MAX_EX2": "EX2", "MAX_S2": "TOT_S2", "MAX_TG": "TG"}

END_OF_YEAR = "TG"


@dataclass
class SchoolHeader:
    name: str = ""
    city: str = ""
    commune: str = ""
    educational_province: str = ""
    code: str = ""


def columns_of(structure: str) -> tuple[str, ...]:
    return TRIMESTER_COLUMNS if structure == "TRIMESTRIEL" else SEMESTER_COLUMNS


def reached(structure: str, marks: dict[str, dict[str, dict]]) -> tuple[str, ...]:
    """A column is printed once every period it adds up has marks in the class."""
    entered = {period for pupil in marks.values() for course in pupil.values() for period in course}
    return tuple(c for c in columns_of(structure) if set(rs.sources(structure, c)) <= entered)


def told(structure: str, printable: tuple[str, ...], proclaimed: Collection[str]) -> tuple[str, ...]:
    """What a family may read (owner, 2026-12-25: never the marks being entered): the proclaimed columns, and the periods
    they add up — a proclaimed semester tells its two periods and its exam."""
    known = [set(rs.sources(structure, c)) for c in proclaimed if c in columns_of(structure)]
    return tuple(c for c in printable if any(set(rs.sources(structure, c)) <= k for k in known))


def only_sources(structure: str, columns: tuple[str, ...], marks: dict[str, dict]) -> dict[str, dict]:
    kept = {s for c in columns for s in rs.sources(structure, c)}
    return {course: {period: v for period, v in cells.items() if period in kept} for course, cells in marks.items()}


def column_conduct(structure: str, printable: tuple[str, ...], points: dict[str, int]) -> dict[str, str]:
    """The conduct written under each printable column; a period without any fact is worth 100 points (E)."""
    out = {}
    for col in printable:
        periods = rs.conduct_periods(structure, col)
        if periods and all(p in printable for p in periods):
            out[col] = cd.average([points.get(p, cd.START) for p in periods])
    return out


@dataclass
class PupilBulletin:
    """Everything written on one bulletin. marks[course][P1…EX3] = value (a missing mark is absent);
    column_results[column] = the pupil's PupilResult for that column; conduct[P1…] = mention."""
    name: str
    sex: str = ""
    birth_place: str = ""
    birth_date: str = ""
    class_label: str = ""
    national_id: str = ""
    permanent_number: str = ""
    marks: dict[str, dict[str, int]] = field(default_factory=dict)
    column_results: dict[str, rs.PupilResult] = field(default_factory=dict)
    participants: int = 0
    # owner 2026-11-26: « pour le nombre d'élèves pour la place on compte seulement les élèves classés » — per column
    classified: dict[str, int] = field(default_factory=dict)
    conduct: dict[str, str] = field(default_factory=dict)
    printable_columns: tuple[str, ...] = SEMESTER_COLUMNS     # the columns already reached in the year
    # end of the year (V2, owner 2026-11-28) — the State's page: « EXAMEN DE REPÊCHAGE  % | SIGN. PROF. », the line
    # « L'élève ne pourra passer … un examen de repêchage en ……… », « passe / double » and « (1) Biffer la mention inutile »
    repechage: dict[str, int] = field(default_factory=dict)  # course → % obtained at the repêchage (the professor signs by hand)
    repechage_courses: list[str] = field(default_factory=list)  # written after « examen de repêchage en »
    decision: str = ""                                        # "" nothing decided | REPECHAGE (waiting) | PASSE | DOUBLE
    # the « EXAMEN D'ETAT » frame of the 4e (owner 2026-12-14): the E13 of the pupil — points obtained / general maximum of
    # the year on the « MEC » row, the same % as the fiche E13 — and the code of the centre typed once for the class
    exetat: tuple[int, int, int] | None = None                 # (points, maximum, percent) once the E13 is applied
    centre_code: str = ""

    def ranked(self, column: str) -> int:
        """The number after the place: the pupils CLASSÉS in that column (non classés and abandons not counted)."""
        return self.classified.get(column, self.participants)


def expected_maxima(layout: dict, ref_class: str, lines: list[rs.Line]) -> list[tuple[dict, int]]:
    """Each maximum the State prints on a course or sous-total row (domain pages) with the maximum of the programme:
    a printed maximum that differs is a misprint of the model (owner 2026-11-26, 3SC: « l'examen est toujours le double
    de la période »)."""
    by_code = {line.course_code: line for line in lines}
    out = []
    # lot 4i: the primary pages too (the State's new weighting is then simply written over the page's maxima)
    cells, structure = (PRIMARY_MAX, "TRIMESTRIEL") if layout["family"] == "PRI_TRIM" else (DOMAIN_MAX, "SEMESTRIEL")

    def maximum(members: list[rs.Line], cell: str) -> int:
        return sum(rs.course_cell(m, structure, cells[cell], {})[1] for m in members)
    for row, code in zip(layout["rows"], layout["courses"].get(ref_class, [])):
        if code in by_code:
            out += [(p, maximum([by_code[code]], p["cell"])) for p in row.get("printed", []) if p["cell"] in cells]
    for sub in layout.get("subtotals", []):
        members = [by_code[c] for c in sub["courses"] if c in by_code]
        if members:
            out += [(p, maximum(members, p["cell"])) for p in sub.get("printed", []) if p["cell"] in cells]
    for p in layout.get("general_printed", []):                  # the primary page prints its « Maxima généraux »
        if p["cell"] in cells:
            out.append((p, rs.pupil_column(lines, structure, cells[p["cell"]], {})[1]))
    # humanities pages (lot 4h): the « MAXIMA » row of each group of courses — 2HYDRO prints an exam of 10 for 100, the
    # Coupe-couture page a TG of 40 for 400
    for row in layout.get("maxima_rows", []):
        first = next((by_code[c] for c in row["courses"] if c in by_code), None)
        if first is not None:
            out += [(p, rs.course_cell(first, "SEMESTRIEL", p["cell"], {})[1]) for p in row["printed"] if p["cell"] in SEMESTER_COLUMNS]
    return out


def group_total(members: list[rs.Line], structure: str, column: str, marks: dict[str, dict[str, int]]) -> tuple[int, int] | None:
    """« Sous-total »: (points, maximum) of the courses of the group, only when every mark is there."""
    cells = [c for c in (rs.course_cell(m, structure, column, marks.get(m.course_code, {})) for m in members) if c[1] > 0]
    if not cells or any(value is None for value, _ in cells):
        return None
    return sum(value for value, _ in cells), sum(maximum for _, maximum in cells)
