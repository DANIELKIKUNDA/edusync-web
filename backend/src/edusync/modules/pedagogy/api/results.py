"""Results of a class (V2 lot 4) — what the bulletins, the proclamation and the synthesis display; computed only here
(domain.results, parent project rules: computed totals, non classés, abandons, ranks with ties, success at 50 %).

GET /pedagogy/results/class?class_id&column     ranked pupils, then non classés (with the missing courses), then
                                                abandons; the proclamation statistics by sex
Readers: the direction (pedagogy.grades.read, within its sections) and the titular of the class."""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text

from edusync.bootstrap.dependencies import get_services, require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.modules.pedagogy.api.calendar import active_year
from edusync.modules.pedagogy.domain import grades as gd
from edusync.modules.pedagogy.domain import results as rs
from edusync.modules.school_modules.api.guard import require_pedagogy
from edusync.shared.application.context import ActorContext

router = APIRouter(tags=["Pédagogie (V2) — résultats"])
READ = "pedagogy.grades.read"


def _tx(services: AppServices, actor: ActorContext):
    return services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id)


def class_data(conn, actor: ActorContext, class_id: UUID) -> dict:
    """Everything a class's results need: its programme lines (official order), its pupils (register order, sex,
    departure) and every mark entered this year. Raises 403 unless the reader is the direction or the titular."""
    year = active_year(conn, actor)
    c = conn.execute(text("""SELECT c.id,c.label,s.code AS section_code,s.label AS section_label,rc.structure,rc.section_code AS ref_section,
          rc.code AS ref_class_code,rc.label AS ref_class_label,rc.cycle,
          (SELECT p.id FROM pedagogy_programmes p WHERE p.school_id=c.school_id AND p.academic_year_id=c.academic_year_id
             AND p.ref_class_code=l.ref_class_code AND p.status='VALIDATED') AS programme_id,
          EXISTS (SELECT 1 FROM pedagogy_class_titulars t WHERE t.class_id=c.id AND t.membership_id=:m) AS is_titular
        FROM school_classes c JOIN school_sections s ON s.id=c.section_id
        LEFT JOIN pedagogy_class_links l ON l.class_id=c.id LEFT JOIN ref_classes rc ON rc.code=l.ref_class_code
        WHERE c.id=:c AND c.school_id=:s AND c.academic_year_id=:y"""),
        {"c": str(class_id), "s": str(actor.school_id), "y": str(year["id"]), "m": str(actor.membership_id)}).mappings().first()
    if c is None:
        raise HTTPException(404, "Classe introuvable")
    scopes = actor.scopes_for(READ)
    sections = None if not scopes or any(t == "SCHOOL" for t, _ in scopes) else {str(v).upper() for t, v in scopes if t == "SECTION" and v}
    direction = READ in actor.permissions and (sections is None or str(c["section_code"]).upper() in sections)
    if not (direction or c["is_titular"]):
        raise HTTPException(403, "Seuls la direction et le titulaire de la classe consultent ses résultats")
    if not c["programme_id"]:
        raise HTTPException(409, "Le programme de cette classe n’est pas encore en service.")
    lines = conn.execute(text("""SELECT l.course_code,k.label,l.sort_order,l.calculable,l.has_exam,l.domain,l.subdomain,
          l.max_p1,l.max_p2,l.max_ex1,l.max_p3,l.max_p4,l.max_ex2,l.max_p5,l.max_p6,l.max_ex3
        FROM pedagogy_programme_lines l JOIN ref_courses k ON k.code=l.course_code WHERE l.programme_id=:p ORDER BY l.sort_order"""),
        {"p": str(c["programme_id"])}).mappings().all()
    pupils = conn.execute(text("""SELECT st.id,st.last_name,st.middle_name,st.first_name,st.gender,st.status
        FROM enrollments e JOIN students st ON st.id=e.student_id
        WHERE e.school_id=:s AND e.class_id=:c AND e.academic_year_id=:y AND e.status IN ('VALIDATED','COMPLETED')
        ORDER BY st.last_name, st.middle_name NULLS FIRST, st.first_name"""),
        {"s": str(actor.school_id), "c": str(class_id), "y": str(year["id"])}).mappings().all()
    grades = conn.execute(text("""SELECT student_id,course_code,period_code,status,value FROM pedagogy_grades
        WHERE school_id=:s AND class_id=:c AND academic_year_id=:y"""), {"s": str(actor.school_id), "c": str(class_id), "y": str(year["id"])}).mappings()
    marks: dict[str, dict[str, dict[str, int]]] = {}
    absent: dict[str, dict[str, set[str]]] = {}
    for g in grades:
        if g["status"] == "NOTE":                        # « a » and old « d » are missing marks (parent: non classé)
            marks.setdefault(str(g["student_id"]), {}).setdefault(g["course_code"], {})[g["period_code"]] = g["value"]
        elif g["status"] == "ABSENT":
            absent.setdefault(str(g["student_id"]), {}).setdefault(g["course_code"], set()).add(g["period_code"])
    return {
        "year": year, "class": dict(c),
        "lines": [rs.Line(r["course_code"], r["label"], {code: int(r[col]) for code, col in gd.COLUMN_OF.items()},
                          calculable=r["calculable"], has_exam=r["has_exam"]) for r in lines],
        "line_meta": {r["course_code"]: {"domain": r["domain"], "subdomain": r["subdomain"], "sort_order": r["sort_order"]} for r in lines},
        "pupils": [{"student_id": str(p["id"]), "name": " ".join(x for x in (p["last_name"], p["middle_name"], p["first_name"]) if x),
                    "sex": p["gender"] if p["gender"] in ("M", "F") else None,
                    "left": {"ABANDON": "ABANDON", "TRANSFERRED": "TRANSFERRED"}.get(p["status"])} for p in pupils],
        "marks": marks, "absent": absent,
    }


def _result_out(r: rs.PupilResult, column: str) -> dict:
    return {"student_id": r.student_id, "name": r.name, "sex": r.sex, "status": r.status, "place": r.place, "total": r.total,
            "maximum": r.maximum, "percent": rs.show_percent(r.percent), "success": r.success, "missing": r.missing,
            "motive": r.motive, "application": rs.application(r, column)}


@router.get("/results/class")
def class_results(class_id: UUID, column: str = "P1", actor: ActorContext = Depends(require_school_actor),
                  services: AppServices = Depends(get_services), _module: ActorContext = Depends(require_pedagogy)):
    column = column.strip().upper()
    with _tx(services, actor) as conn:
        data = class_data(conn, actor, class_id)
    structure = data["class"]["structure"] or "SEMESTRIEL"
    try:
        results = rs.class_results(data["lines"], structure, column, data["pupils"], data["marks"])
    except rs.ResultsError as exc:
        raise HTTPException(422, str(exc)) from exc
    stats = rs.statistics(results)
    for row in stats.values():
        if isinstance(row, dict):
            row["percent"] = rs.show_percent(row["percent"])
    return {"class": {"id": str(data["class"]["id"]), "label": data["class"]["label"], "structure": structure},
            "year": {"id": str(data["year"]["id"]), "label": data["year"]["label"]},
            "column": {"code": column, "label": rs.LABELS[column]},
            "columns": [{"code": code, "label": rs.LABELS[code]} for code, _ in rs.STRUCTURES[structure]],
            "results": [_result_out(r, column) for r in results], "statistics": stats}
