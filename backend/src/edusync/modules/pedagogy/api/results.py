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
    data = load_class(conn, actor.school_id, year, class_id, actor.membership_id)
    c = data["class"]
    scopes = actor.scopes_for(READ)
    sections = None if not scopes or any(t == "SCHOOL" for t, _ in scopes) else {str(v).upper() for t, v in scopes if t == "SECTION" and v}
    direction = READ in actor.permissions and (sections is None or str(c["section_code"]).upper() in sections)
    if not (direction or c["is_titular"]):
        raise HTTPException(403, "Seuls la direction et le titulaire de la classe consultent ses résultats")
    if not c["programme_id"]:
        raise HTTPException(409, "Le programme de cette classe n’est pas encore en service.")
    return data


def load_class(conn, school_id, year: dict, class_id, membership_id=None, *, need_programme: bool = True) -> dict:
    """The class, its programme lines, pupils and marks — no permission check (the assistant's periodic pass, lot 4g)."""
    c = conn.execute(text("""SELECT c.id,c.label,s.code AS section_code,s.label AS section_label,rc.structure,rc.section_code AS ref_section,
          rc.code AS ref_class_code,rc.label AS ref_class_label,rc.cycle,
          (SELECT p.id FROM pedagogy_programmes p WHERE p.school_id=c.school_id AND p.academic_year_id=c.academic_year_id
             AND p.ref_class_code=l.ref_class_code AND p.status='VALIDATED') AS programme_id,
          EXISTS (SELECT 1 FROM pedagogy_class_titulars t WHERE t.class_id=c.id AND t.membership_id=:m) AS is_titular
        FROM school_classes c JOIN school_sections s ON s.id=c.section_id
        LEFT JOIN pedagogy_class_links l ON l.class_id=c.id LEFT JOIN ref_classes rc ON rc.code=l.ref_class_code
        WHERE c.id=:c AND c.school_id=:s AND c.academic_year_id=:y"""),
        {"c": str(class_id), "s": str(school_id), "y": str(year["id"]), "m": str(membership_id) if membership_id else None}).mappings().first()
    if c is None:
        raise HTTPException(404, "Classe introuvable")
    if not c["programme_id"]:
        return {"year": year, "class": dict(c), "lines": [], "line_meta": {}, "pupils": [], "marks": {}, "absent": {}}
    lines = conn.execute(text("""SELECT l.course_code,k.label,l.sort_order,l.calculable,l.has_exam,l.domain,l.subdomain,
          l.max_p1,l.max_p2,l.max_ex1,l.max_p3,l.max_p4,l.max_ex2,l.max_p5,l.max_p6,l.max_ex3
        FROM pedagogy_programme_lines l JOIN ref_courses k ON k.code=l.course_code WHERE l.programme_id=:p ORDER BY l.sort_order"""),
        {"p": str(c["programme_id"])}).mappings().all()
    pupils = conn.execute(text("""SELECT st.id,st.last_name,st.middle_name,st.first_name,st.gender,st.status
        FROM enrollments e JOIN students st ON st.id=e.student_id
        WHERE e.school_id=:s AND e.class_id=:c AND e.academic_year_id=:y AND e.status IN ('VALIDATED','COMPLETED')
        ORDER BY st.last_name, st.middle_name NULLS FIRST, st.first_name"""),
        {"s": str(school_id), "c": str(class_id), "y": str(year["id"])}).mappings().all()
    grades = conn.execute(text("""SELECT student_id,course_code,period_code,status,value FROM pedagogy_grades
        WHERE school_id=:s AND class_id=:c AND academic_year_id=:y"""), {"s": str(school_id), "c": str(class_id), "y": str(year["id"])}).mappings()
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


SQL_ARRIVALS = """SELECT student_id,enrolled_on FROM enrollments WHERE school_id=:s AND class_id=:c AND academic_year_id=:y
    AND status IN ('VALIDATED','COMPLETED')"""
SQL_CATCH_UP = """SELECT DISTINCT g.student_id,g.course_code,g.period_code FROM pedagogy_grades g
    JOIN pedagogy_grade_history h ON h.grade_id=g.id AND h.source='RATTRAPAGE' WHERE g.school_id=:s AND g.class_id=:c AND g.academic_year_id=:y"""
SQL_TEACHERS = """SELECT a.course_code,a.membership_id,m.user_id FROM pedagogy_teaching_assignments a
    JOIN school_memberships m ON m.id=a.membership_id WHERE a.class_id=:c"""


@router.get("/results/missing")
def missing_marks(class_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
                  _module: ActorContext = Depends(require_pedagogy)):
    """Lot 4f (owner 2026-11-26): who is non classé, which marks are missing, why, what it blocks and who gives them —
    computed in a few milliseconds by rules (domain.missing), for the direction and the titular."""
    from edusync.modules.access.api.router import _user_cards
    from edusync.modules.pedagogy.api.calendar import period_states
    from edusync.modules.pedagogy.domain import missing as ms
    with _tx(services, actor) as conn:
        data = class_data(conn, actor, class_id)
        structure = data["class"]["structure"] or "SEMESTRIEL"
        states = period_states(conn, actor, data["year"], structure)
        params = {"s": str(actor.school_id), "c": str(class_id), "y": str(data["year"]["id"])}
        arrivals = {str(r[0]): r[1] for r in conn.execute(text(SQL_ARRIVALS), params)}
        teachers = conn.execute(text(SQL_TEACHERS), {"c": str(class_id)}).mappings().all()
        caught = {(str(r[0]), r[1], r[2]) for r in conn.execute(text(SQL_CATCH_UP), params)}
    done = [code for code in gd.COLUMN_OF if states.get(code, {}).get("state") in ("OPEN", "CLOSED")]
    ends = {code: s["ends_on"] for code, s in states.items() if s.get("ends_on")}
    entries = ms.analyse(data["lines"], structure, data["pupils"], data["marks"], data["absent"], done, arrivals, ends, caught)
    cards = _user_cards(services, {str(t["user_id"]) for t in teachers})
    by_course = {t["course_code"]: t for t in teachers}
    titular = bool(data["class"]["is_titular"])
    for e in entries:
        for c in e["courses"]:
            t = by_course.get(c["course_code"])
            c["teacher"] = cards.get(str(t["user_id"]), {}).get("full_name") if t else None
            mine = bool(t and str(t["membership_id"]) == str(actor.membership_id))
            for g in c["gaps"]:
                g["reason_label"] = ms.REASONS[g["reason"]]
                g["closed"] = states.get(g["period"], {}).get("state") == "CLOSED"
                g["can_enter"] = mine or (titular and g["reason"] == "ARRIVE_APRES")
    total = sum(e["missing"] for e in entries)
    return {"class": {"id": str(class_id), "label": data["class"]["label"]}, "periods_done": done,
            "summary": ("Tous les élèves ont leurs cotes : chacun est classé." if not entries else
                        f"{len(entries)} élève{'s' if len(entries) > 1 else ''} non classé{'s' if len(entries) > 1 else ''} "
                        f"à cause de {total} cote{'s' if total > 1 else ''} manquante{'s' if total > 1 else ''}."),
            "pupils": entries}
