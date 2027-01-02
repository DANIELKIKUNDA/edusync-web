"""Every official page of the State, filled for an invented pupil, to be looked at (owner, 02/01/2027: « tu produis des bulletins »).
For each class: nothing is written where the year has not come, each total is the sum printed above it. Usage: bulletin_gallery.py <folder>"""
from __future__ import annotations

import io
import random
import sys
from pathlib import Path

from pypdf import PdfReader

from edusync.adapters.documents import bulletin_pdf as bp
from edusync.modules.pedagogy.domain import results as rs
from edusync.modules.pedagogy.domain.bulletin import columns_of
from edusync.modules.pedagogy.domain.referential import load

PERIODS = {"SEMESTRIEL": ("P1", "P2", "EX1", "P3", "P4", "EX2"), "TRIMESTRIEL": ("P1", "P2", "EX1", "P3", "P4", "EX2", "P5", "P6", "EX3")}


def one(programme: dict, upto: int) -> tuple[bytes, list[str]]:
    cls, structure = programme["class"], "TRIMESTRIEL" if programme["class"].endswith("PR") else "SEMESTRIEL"
    periods, rng = PERIODS[structure], random.Random(cls)
    lines = []
    for line in sorted(programme["lines"], key=lambda x: x["order"]):
        names = periods if len(line["max"]) == len(periods) else rs.SIMPLE
        lines.append(rs.Line(line["course"], line["course"], dict(zip(names, line["max"])), calculable=line["calculable"], has_exam=line["exam"]))
    done = periods[:upto]
    marks = {i: {line.course_code: {p: round(line.maxima[p] * rng.uniform(.42, .95)) for p in done if line.maxima.get(p)} for line in lines} for i in ("moi", "a", "b", "c")}
    reached = [c for c in columns_of(structure) if c in done or (c.startswith("TOT") and upto >= 3 * int(c[-1])) or (c == "TG" and upto == len(periods))]
    people = [{"student_id": i, "name": i} for i in marks]
    results = {c: {r.student_id: r for r in rs.class_results(lines, structure, c, people, marks)} for c in reached}
    pupil = bp.PupilBulletin(name="KALENGA Mujinga Naomi", sex="F", birth_place="Lubumbashi", birth_date="14/03/2011", class_label=cls, marks=marks["moi"], column_results={c: results[c]["moi"] for c in reached},
                             participants=4, conduct={p: "TB" for p in done if p.startswith("P")}, printable_columns=tuple(reached))
    pdf = bp.bulletins_pdf(cls, lines, bp.SchoolHeader(name="Institut Exemple", city="Lubumbashi", commune="Kampemba", educational_province="Haut-Katanga 1"), [pupil], "2026-2027")
    words, wrong = PdfReader(io.BytesIO(pdf)).pages[0].extract_text().split(), []
    for c in reached:
        if results[c]["moi"].total is None or str(results[c]["moi"].total) not in words:
            wrong.append(f"{cls} {c}: le total {results[c]['moi'].total} n’est pas sur la page")
    if "KALENGA" not in " ".join(words):
        wrong.append(f"{cls}: le nom n’est pas sur la page")
    return pdf, wrong


def main(out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    made, without, wrong = 0, [], []
    for programme in load().programmes:
        for stage, upto in (("semestre1", 3), ("annee", 9 if programme["class"].endswith("PR") else 6)):
            try:
                pdf, errors = one(programme, upto)
            except bp.BulletinError as exc:
                without.append(f"{programme['class']}: {exc}")
                break
            (out / f"{programme['class']}-{stage}.pdf").write_bytes(pdf)
            made += 1
            wrong += errors
    print(f"{made} bulletins ; sans page officielle : {without or 'aucun'}")
    print("\n".join(wrong) or "Chaque total calculé est écrit sur sa page.")
    return 1 if wrong else 0


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1])))
