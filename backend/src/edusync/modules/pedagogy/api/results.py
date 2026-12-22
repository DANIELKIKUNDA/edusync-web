"""Results of a class (V2 lot 4) — what the bulletins, the proclamation and the synthesis display; computed only here
(domain.results, parent project rules: computed totals, non classés, abandons, ranks with ties, success at 50 %).

GET /pedagogy/results/class?class_id&column     ranked pupils, then non classés (with the missing courses), then
                                                abandons; the proclamation statistics by sex
Readers: the direction (pedagogy.grades.read, within its sections) and the titular of the class."""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from edusync.adapters.postgres_pedagogy_results import PostgresResultsDesk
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
    c = PostgresResultsDesk(conn).class_context({"c": str(class_id), "s": str(school_id), "y": str(year["id"]), "m": str(membership_id) if membership_id else None})
    if c is None:
        raise HTTPException(404, "Classe introuvable")
    if not c["programme_id"]:
        return {"year": year, "class": dict(c), "lines": [], "line_meta": {}, "pupils": [], "marks": {}, "absent": {}}
    lines = PostgresResultsDesk(conn).programme_lines({"p": str(c["programme_id"])})
    pupils = PostgresResultsDesk(conn).pupils({"s": str(school_id), "c": str(class_id), "y": str(year["id"])})
    grades = PostgresResultsDesk(conn).class_grades({"s": str(school_id), "c": str(class_id), "y": str(year["id"])})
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
        arrivals = {str(r[0]): r[1] for r in PostgresResultsDesk(conn).arrivals(params)}
        teachers = PostgresResultsDesk(conn).course_teachers({"c": str(class_id)})
        caught = {(str(r[0]), r[1], r[2]) for r in PostgresResultsDesk(conn).caught_up_marks(params)}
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
