"""« Reprise en cours d'année » (owner, 2026-12-11) — a school that starts EduSync after some periods recopies its PAPER
bulletins, pupil by pupil, the way the bulletin is read (courses in rows, periods in columns).

Decided by the owner: the titular of the class and the direction of its section give every course, ONLY for periods
already over and ONLY in empty cells (a mark given in EduSync is never replaced; a mark recopied by the reprise stays
correctable by the reprise — a typo must be fixable by the person who just typed it). Each mark recopied is traced
(origin REPRISE). Works offline: the cell is replayed safely from the device outbox (same rules, idempotency key).

GET  /pedagogy/reprise?class_id=…   the class, its past periods, its courses (official order), its pupils and their cells
PUT  /pedagogy/reprise/cell          one cell of one pupil
"""
from __future__ import annotations

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text

from edusync.bootstrap.dependencies import get_services, require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.modules.pedagogy.api.calendar import active_year, period_states
from edusync.modules.pedagogy.api.grades import _write
from edusync.modules.pedagogy.api.proclamations import _direction_of
from edusync.modules.pedagogy.domain import grades as gd
from edusync.modules.pedagogy.domain import results as rs
from edusync.modules.school_modules.api.guard import require_pedagogy
from edusync.shared.application.context import ActorContext

router = APIRouter(tags=["Pédagogie (V2) — reprise en cours d'année"])
ENTER = "pedagogy.grades.enter"


def _tx(services: AppServices, actor: ActorContext):
    return services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id)


class CellIn(BaseModel):
    class_id: UUID
    student_id: UUID
    course_code: str = Field(min_length=1, max_length=96)
    period: str = Field(min_length=2, max_length=3)
    input: str | None = Field(default=None, max_length=8)
    expected_version: int | None = None


def _class(conn, actor: ActorContext, class_id: UUID) -> dict:
    year = active_year(conn, actor)
    c = conn.execute(text("""SELECT c.id,c.label,s.code AS section_code,rc.structure,
          (SELECT p.id FROM pedagogy_programmes p WHERE p.school_id=c.school_id AND p.academic_year_id=c.academic_year_id
             AND p.ref_class_code=l.ref_class_code AND p.status='VALIDATED') AS programme_id,
          EXISTS (SELECT 1 FROM pedagogy_class_titulars t WHERE t.class_id=c.id AND t.membership_id=:m) AS is_titular
        FROM school_classes c JOIN school_sections s ON s.id=c.section_id
        LEFT JOIN pedagogy_class_links l ON l.class_id=c.id LEFT JOIN ref_classes rc ON rc.code=l.ref_class_code
        WHERE c.id=:c AND c.school_id=:s AND c.academic_year_id=:y"""),
        {"c": str(class_id), "s": str(actor.school_id), "y": str(year["id"]), "m": str(actor.membership_id)}).mappings().first()
    if c is None:
        raise HTTPException(404, "Classe introuvable")
    can = (ENTER in actor.permissions and bool(c["is_titular"])) or _direction_of(actor, c["section_code"])
    if not can:
        raise HTTPException(403, "La reprise des bulletins papier se fait par le titulaire de la classe ou la direction.")
    if not c["programme_id"]:
        raise HTTPException(409, "Le programme de cette classe n’est pas encore en service.")
    structure = c["structure"] or "SEMESTRIEL"
    states = period_states(conn, actor, year, structure)
    today = date.today()
    past = [s for s in sorted(states.values(), key=lambda x: x["sort_order"]) if s["ends_on"] < today]
    return {"year": year, "class": dict(c), "structure": structure, "past": past}


def _lines(conn, programme_id) -> list[dict]:
    cols = ",".join(f"l.{c}" for c in gd.COLUMN_OF.values())
    return [dict(r) for r in conn.execute(text(f"""SELECT l.course_code,k.label,l.has_exam,{cols} FROM pedagogy_programme_lines l
        JOIN ref_courses k ON k.code=l.course_code WHERE l.programme_id=:p AND l.calculable AND l.taught ORDER BY l.sort_order"""),
        {"p": str(programme_id)}).mappings()]


@router.get("/reprise")
def reprise_view(class_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
                 _module: ActorContext = Depends(require_pedagogy)):
    with _tx(services, actor) as conn:
        ctx = _class(conn, actor, class_id)
        lines = _lines(conn, ctx["class"]["programme_id"])
        pupils = conn.execute(text("""SELECT st.id,concat_ws(' ',st.last_name,st.middle_name,st.first_name) AS name
            FROM enrollments e JOIN students st ON st.id=e.student_id
            WHERE e.school_id=:s AND e.class_id=:c AND e.academic_year_id=:y AND e.status IN ('VALIDATED','COMPLETED')
              AND coalesce(st.status,'ACTIVE') NOT IN ('TRANSFERRED','ABANDON')
            ORDER BY st.last_name, st.middle_name NULLS FIRST, st.first_name"""),
            {"s": str(actor.school_id), "c": str(class_id), "y": str(ctx["year"]["id"])}).mappings().all()
        marks: dict[str, dict] = {}
        for g in conn.execute(text("""SELECT student_id,course_code,period_code,status,value,version FROM pedagogy_grades
                WHERE school_id=:s AND class_id=:c AND academic_year_id=:y"""), {"s": str(actor.school_id), "c": str(class_id), "y": str(ctx["year"]["id"])}).mappings():
            marks.setdefault(str(g["student_id"]), {}).setdefault(g["course_code"], {})[g["period_code"]] = {
                "status": g["status"], "value": g["value"], "version": g["version"]}
    periods = [{"code": p["code"], "label": p["label"], "closed": p["closed"]} for p in ctx["past"]]
    courses = [{"code": l["course_code"], "label": l["label"],
                "max": {p["code"]: int(l[gd.COLUMN_OF[p["code"]]] or 0) for p in ctx["past"]}} for l in lines]
    out_pupils, empty = [], 0
    for p in pupils:
        cells = {}
        for c in courses:
            for per in periods:
                if not c["max"][per["code"]]:
                    continue
                m = marks.get(str(p["id"]), {}).get(c["code"], {}).get(per["code"])
                cells.setdefault(c["code"], {})[per["code"]] = m
                empty += m is None or m["status"] is None
        filled = sum(1 for c in cells.values() for m in c.values() if m and m["status"])
        out_pupils.append({"student_id": str(p["id"]), "name": p["name"], "cells": cells, "filled": filled,
                           "total": sum(len(c) for c in cells.values())})
    return {"class": {"id": str(class_id), "label": ctx["class"]["label"], "structure": ctx["structure"]},
            "periods": periods, "courses": courses, "pupils": out_pupils, "empty": empty,
            "labels": {code: rs.LABELS.get(code, code) for code in gd.COLUMN_OF}}


@router.put("/reprise/cell")
def reprise_cell(body: CellIn, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
                 _module: ActorContext = Depends(require_pedagogy)):
    period = body.period.strip().upper()
    course = body.course_code.strip().upper()
    with _tx(services, actor) as conn:
        ctx = _class(conn, actor, body.class_id)
        if period not in {p["code"] for p in ctx["past"]}:
            raise HTTPException(409, "La reprise ne concerne que les périodes déjà finies ; cette période se saisit normalement.")
        line = next((l for l in _lines(conn, ctx["class"]["programme_id"]) if l["course_code"] == course), None)
        if line is None or not line[gd.COLUMN_OF[period]]:
            raise HTTPException(422, "Ce cours n’a pas de cote pour cette période dans le programme de la classe.")
        enrolled = conn.execute(text("""SELECT 1 FROM enrollments e JOIN students st ON st.id=e.student_id WHERE e.school_id=:s AND e.class_id=:c
            AND e.student_id=:st AND e.academic_year_id=:y AND e.status IN ('VALIDATED','COMPLETED')
            AND coalesce(st.status,'ACTIVE') NOT IN ('TRANSFERRED','ABANDON')"""),
            {"s": str(actor.school_id), "c": str(body.class_id), "st": str(body.student_id), "y": str(ctx["year"]["id"])}).first()
        if enrolled is None:
            raise HTTPException(404, "Élève absent de cette classe")
        maximum = int(line[gd.COLUMN_OF[period]])
        try:
            status, value = gd.parse_cell(body.input, maximum)
        except gd.GradeError as exc:
            raise HTTPException(422, str(exc)) from exc
        current = conn.execute(text("""SELECT id,status,value,version FROM pedagogy_grades WHERE class_id=:c AND student_id=:st AND course_code=:k
            AND period_code=:p FOR UPDATE"""), {"c": str(body.class_id), "st": str(body.student_id), "k": course, "p": period}).mappings().first()
        recopied = current is not None and conn.execute(text("""SELECT source FROM pedagogy_grade_history WHERE grade_id=:g
            ORDER BY changed_at DESC, id DESC LIMIT 1"""), {"g": str(current["id"])}).scalar() == "REPRISE"
        if current is not None and current["status"] is not None and not recopied and not (current["status"] == status and current["value"] == value):
            # the owner's rule: a mark already in EduSync is never replaced by the recopy (an offline replay of the same mark passes).
            # 11/12/2026 (robot): a mark RECOPIED by the reprise stays correctable by the reprise (a typo: 7 for 17), traced again.
            raise HTTPException(409, {"code": "ALREADY_GIVEN", "message": "Cette case a déjà une cote dans EduSync : la reprise ne la remplace pas.",
                                      "current": {"status": current["status"], "value": current["value"], "version": current["version"]}})
        ctx_write = {"maxima": {period: maximum}, "line": {"course_code": course, "has_exam": bool(line["has_exam"])},
                     "year": ctx["year"], "class": {"id": str(body.class_id)}}
        row = _write(conn, actor, ctx_write, period, str(body.student_id), status, value,
                     current["version"] if current else None, "REPRISE", dict(current) if current else None)
    return {"student_id": str(body.student_id), "course_code": course, "period": period, "status": row["status"],
            "value": row["value"], "version": row["version"], "failing": gd.is_failing(row["value"], maximum)}
