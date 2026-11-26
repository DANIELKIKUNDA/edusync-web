"""« Le bulletin de cette année est arrivé » (V2 lot 4c, owner 2026-11-26).

In the DRC the school buys the State's printed bulletins and discovers the new national model before the platform: its
direction (pedagogy.programmes.manage: préfet, directeur des études, direction de section within its section) applies it
for one official class, at once. Parent project: comparison of the two bulletins, migration of the local programme,
marks converted with round(mark ÷ old max × new max) and traced, cancellable until applied, nothing ever deleted.

GET    /pedagogy/model-changes                                the school's changes of the active year
POST   /pedagogy/model-changes                {ref_class_code}  open (or resume) the draft: a copy of the programme in use
GET    /pedagogy/model-changes/{id}           the new bulletin, its differences, the marks to convert, other schools' reports
PUT    /pedagogy/model-changes/{id}/lines/{course}   a course of the new bulletin (one number per term, exam, taught here)
DELETE /pedagogy/model-changes/{id}/lines/{course}   a course the State removed
POST   /pedagogy/model-changes/{id}/move      {course_code, direction}
POST   /pedagogy/model-changes/{id}/use-report {signature}  take the bulletin another school already reported
POST   /pedagogy/model-changes/{id}/apply     the new bulletin becomes the class programme; marks converted and traced
POST   /pedagogy/model-changes/{id}/cancel
"""
from __future__ import annotations

import json
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text

from edusync.bootstrap.dependencies import get_services, require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.modules.pedagogy.api.calendar import active_year
from edusync.modules.pedagogy.api.programmes import MANAGE, READ, _allowed, _audit, _linked_classes, _need, _programme_rows, _tx
from edusync.modules.pedagogy.domain import model_change as mc
from edusync.modules.pedagogy.domain import programme as prog
from edusync.modules.pedagogy.domain.referential import CURRENT_VERSION, MAX_KEYS
from edusync.modules.school_modules.api.guard import require_pedagogy
from edusync.shared.application.context import ActorContext

router = APIRouter(tags=["Pédagogie (V2) — nouveau bulletin de l’État"])
COLS = "course_code,sort_order,source,mandatory,has_exam,calculable,taught," + ",".join(MAX_KEYS)
_MAX, _MAXP = ",".join(MAX_KEYS), ",".join(":" + k for k in MAX_KEYS)
# fixed SQL (column names only — no user value is ever formatted into a statement)
SQL_CHANGE_LINES = "SELECT " + COLS + " FROM pedagogy_model_change_lines WHERE change_id=:v ORDER BY sort_order"
SQL_PROGRAMME_LINES = "SELECT " + COLS + " FROM pedagogy_programme_lines WHERE programme_id=:v ORDER BY sort_order"
SQL_COPY_PROGRAMME = ("INSERT INTO pedagogy_model_change_lines(change_id,school_id," + COLS + ") SELECT :c,school_id,course_code,sort_order,"
                      "CASE WHEN source='ECOLE' THEN 'AJOUT_ETAT' ELSE source END,mandatory,has_exam,calculable,taught," + _MAX
                      + " FROM pedagogy_programme_lines WHERE programme_id=:p")
SQL_ADD_LINE = ("INSERT INTO pedagogy_model_change_lines(change_id,school_id,course_code,sort_order,source,mandatory,has_exam,calculable,taught,"
                + _MAX + ") VALUES(:c,:s,:k,:o,:src,true,:e,:calc,:t," + _MAXP + ")")
SQL_NEW_PROGRAMME_LINE = ("INSERT INTO pedagogy_programme_lines(programme_id,school_id,course_code,sort_order,source,mandatory,has_exam,calculable,taught,"
                          "semester_structure,domain,subdomain," + _MAX + ") VALUES(:p,:s,:k,:o,:src,:m,:e,:calc,:t,:sem,:d,:sd," + _MAXP + ")")


class OpenIn(BaseModel):
    ref_class_code: str = Field(min_length=2, max_length=16)


class LineIn(BaseModel):
    term_points: list[int] = Field(min_length=2, max_length=3)
    has_exam: bool = True
    taught: bool = True                       # a course of the State's bulletin may not be taught in this class


class MoveIn(BaseModel):
    course_code: str = Field(min_length=2, max_length=96)
    direction: Literal["up", "down"]


class UseReportIn(BaseModel):
    signature: str = Field(min_length=64, max_length=64)


def _load(conn, actor: ActorContext, change_id: UUID, *, draft: bool = True) -> dict:
    row = conn.execute(text("""SELECT c.*, rc.label, rc.section_code, rc.structure FROM pedagogy_model_changes c
        JOIN ref_classes rc ON rc.code=c.ref_class_code WHERE c.id=:id AND c.school_id=:s FOR UPDATE OF c"""),
        {"id": str(change_id), "s": str(actor.school_id)}).mappings().first()
    if row is None or not _allowed(actor, MANAGE, row["section_code"]):
        raise HTTPException(404, "Changement introuvable")
    if draft and row["status"] != "DRAFT":
        raise HTTPException(409, "Ce changement est déjà " + ("appliqué." if row["status"] == "APPLIED" else "annulé."))
    return dict(row)


def _lines(conn, sql: str, value) -> list[dict]:
    return [dict(r) for r in conn.execute(text(sql), {"v": str(value)}).mappings()]


def _grades(conn, actor: ActorContext, change: dict) -> list[dict]:
    return [dict(r) for r in conn.execute(text("""SELECT g.id,g.course_code,g.period_code,g.status,g.value,g.max_value,g.version
        FROM pedagogy_grades g JOIN pedagogy_class_links k ON k.class_id=g.class_id
        WHERE g.school_id=:s AND g.academic_year_id=:y AND k.ref_class_code=:c"""),
        {"s": str(actor.school_id), "y": str(change["academic_year_id"]), "c": change["ref_class_code"]}).mappings()]


def _view(conn, actor: ActorContext, change: dict) -> dict:
    labels = dict(conn.execute(text("SELECT code,label FROM ref_courses")).all())
    new = _lines(conn, SQL_CHANGE_LINES, change["id"])
    old = _lines(conn, SQL_PROGRAMME_LINES, change["from_programme_id"]) if change["from_programme_id"] else []
    diffs = mc.differences(old, new)
    conversions, kept = mc.plan_conversions(_grades(conn, actor, change), new)
    year = conn.execute(text("SELECT label FROM academic_years WHERE id=:y"), {"y": str(change["academic_year_id"])}).scalar()
    mine = mc.signature(new) if new else ""
    reports = [{"signature": r[0], "schools": int(r[2]), "first_reported": r[3].isoformat(), "same_as_mine": r[0] == mine,
                "courses": len(r[1]), "differences": len(mc.differences(old, [{**l, "taught": True} for l in r[1]]))}
               for r in conn.execute(text("SELECT * FROM pedagogy_model_suggestions(:c, :y, :s)"),
                                     {"c": change["ref_class_code"], "y": year or "", "s": str(actor.school_id)}).all()]
    by_course: dict[str, dict] = {}
    for cv in conversions:
        item = by_course.setdefault(cv.course_code, {"course_code": cv.course_code, "label": labels.get(cv.course_code, cv.course_code), "marks": 0, "examples": []})
        item["marks"] += 1
        if len(item["examples"]) < 3:
            item["examples"].append({"period": cv.period, "old": f"{cv.old_value}/{cv.old_max}", "new": f"{cv.new_value}/{cv.new_max}"})
    structure = change["structure"]
    return {"id": str(change["id"]), "ref_class_code": change["ref_class_code"], "label": change["label"], "structure": structure,
            "status": change["status"], "origin": change["origin"], "year": year,
            "lines": [{**l, "label": labels.get(l["course_code"], l["course_code"]), "term_points": prog.terms_from_maxima(structure, [int(l[k]) for k in MAX_KEYS])}
                      for l in new],
            "differences": [{**d, "label": labels.get(d["course_code"], d["course_code"]), "kind": mc.LABELS[d["type"]]} for d in diffs],
            "conversions": {"marks": len(conversions), "by_course": list(by_course.values())},
            "kept_marks": len(kept), "reports": reports, "summary": change["summary"]}


@router.get("/model-changes")
def list_changes(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
                 _module: ActorContext = Depends(require_pedagogy)):
    _need(actor, READ)
    with _tx(services, actor) as conn:
        year = active_year(conn, actor)
        rows = conn.execute(text("""SELECT c.id,c.ref_class_code,rc.label,rc.section_code,c.status,c.origin,c.opened_at,c.decided_at,c.summary
            FROM pedagogy_model_changes c JOIN ref_classes rc ON rc.code=c.ref_class_code
            WHERE c.school_id=:s AND c.academic_year_id=:y ORDER BY c.opened_at DESC"""), {"s": str(actor.school_id), "y": str(year["id"])}).mappings().all()
    return {"items": [{**dict(r), "id": str(r["id"]), "opened_at": r["opened_at"].isoformat(),
                       "decided_at": r["decided_at"].isoformat() if r["decided_at"] else None} for r in rows if _allowed(actor, READ, r["section_code"])]}


@router.post("/model-changes")
def open_change(body: OpenIn, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
                _module: ActorContext = Depends(require_pedagogy)):
    _need(actor, MANAGE)
    code = body.ref_class_code.strip().upper()
    with _tx(services, actor) as conn:
        year = active_year(conn, actor)
        item = _linked_classes(conn, actor, year["id"]).get(code)
        if item is None or not _allowed(actor, MANAGE, item["section_code"]):
            raise HTTPException(404, "Aucune classe de l’école n’est reliée à cette classe officielle")
        if not item["has_official"]:
            raise HTTPException(409, "Cette classe n’a pas de bulletin national : son programme se construit dans « Programmes ».")
        in_use = (_programme_rows(conn, actor, year["id"]).get(code) or {}).get("VALIDATED")
        if not in_use:
            raise HTTPException(409, "Adoptez d’abord le programme officiel de cette classe (« Programmes »).")
        existing = conn.execute(text("""SELECT id FROM pedagogy_model_changes WHERE school_id=:s AND academic_year_id=:y AND ref_class_code=:c
            AND status='DRAFT'"""), {"s": str(actor.school_id), "y": str(year["id"]), "c": code}).scalar()
        if existing:
            return _view(conn, actor, _load(conn, actor, existing))
        cid = conn.execute(text("""INSERT INTO pedagogy_model_changes(school_id,academic_year_id,ref_class_code,from_programme_id,opened_by)
            VALUES(:s,:y,:c,:p,:m) RETURNING id"""), {"s": str(actor.school_id), "y": str(year["id"]), "c": code, "p": in_use["id"],
                                                       "m": str(actor.membership_id)}).scalar()
        conn.execute(text(SQL_COPY_PROGRAMME), {"c": str(cid), "p": in_use["id"]})
        _audit(conn, actor, "PEDAGOGY_MODEL_CHANGE_OPENED", cid, new={"ref_class": code})
        return _view(conn, actor, _load(conn, actor, cid))


@router.get("/model-changes/{change_id}")
def get_change(change_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
               _module: ActorContext = Depends(require_pedagogy)):
    _need(actor, READ)
    with _tx(services, actor) as conn:
        return _view(conn, actor, _load(conn, actor, change_id, draft=False))


@router.put("/model-changes/{change_id}/lines/{course_code}")
def put_line(change_id: UUID, course_code: str, body: LineIn, actor: ActorContext = Depends(require_school_actor),
             services: AppServices = Depends(get_services), _module: ActorContext = Depends(require_pedagogy)):
    _need(actor, MANAGE)
    course = course_code.strip().upper()
    with _tx(services, actor) as conn:
        ch = _load(conn, actor, change_id)
        if conn.execute(text("SELECT 1 FROM ref_courses WHERE code=:c"), {"c": course}).first() is None:
            raise HTTPException(404, "Cours inconnu du référentiel officiel")
        try:
            maxima = prog.maxima_from_terms(ch["structure"], body.term_points, body.has_exam)
            prog.check(ch["structure"], course, maxima, body.has_exam)
        except prog.ProgrammeError as exc:
            raise HTTPException(422, str(exc)) from exc
        values = dict(zip(MAX_KEYS, maxima))
        exists = conn.execute(text("SELECT 1 FROM pedagogy_model_change_lines WHERE change_id=:c AND course_code=:k"),
                              {"c": str(change_id), "k": course}).first()
        params = {"c": str(change_id), "k": course, "e": body.has_exam, "t": body.taught, **values}
        if exists:
            conn.execute(text("""UPDATE pedagogy_model_change_lines SET has_exam=:e, taught=:t, calculable=:t, max_p1=:max_p1, max_p2=:max_p2,
                  max_ex1=:max_ex1, max_p3=:max_p3, max_p4=:max_p4, max_ex2=:max_ex2, max_p5=:max_p5, max_p6=:max_p6, max_ex3=:max_ex3
                WHERE change_id=:c AND course_code=:k"""), params)
        else:
            last = conn.execute(text("SELECT coalesce(max(sort_order),0) FROM pedagogy_model_change_lines WHERE change_id=:c"), {"c": str(change_id)}).scalar()
            conn.execute(text(SQL_ADD_LINE), {**params, "s": str(actor.school_id), "o": last + 1, "src": "AJOUT_ETAT", "calc": body.taught})
        _audit(conn, actor, "PEDAGOGY_MODEL_CHANGE_LINE", change_id, new={"course": course, "term_points": body.term_points, "exam": body.has_exam, "taught": body.taught})
        return _view(conn, actor, ch)


@router.delete("/model-changes/{change_id}/lines/{course_code}")
def remove_line(change_id: UUID, course_code: str, actor: ActorContext = Depends(require_school_actor),
                services: AppServices = Depends(get_services), _module: ActorContext = Depends(require_pedagogy)):
    _need(actor, MANAGE)
    course = course_code.strip().upper()
    with _tx(services, actor) as conn:
        ch = _load(conn, actor, change_id)
        n = conn.execute(text("DELETE FROM pedagogy_model_change_lines WHERE change_id=:c AND course_code=:k"), {"c": str(change_id), "k": course}).rowcount
        if not n:
            raise HTTPException(404, "Cours absent de ce bulletin")
        _audit(conn, actor, "PEDAGOGY_MODEL_CHANGE_LINE_REMOVED", change_id, old={"course": course})
        return _view(conn, actor, ch)


@router.post("/model-changes/{change_id}/move")
def move_line(change_id: UUID, body: MoveIn, actor: ActorContext = Depends(require_school_actor),
              services: AppServices = Depends(get_services), _module: ActorContext = Depends(require_pedagogy)):
    _need(actor, MANAGE)
    with _tx(services, actor) as conn:
        ch = _load(conn, actor, change_id)
        order = [r[0] for r in conn.execute(text("SELECT course_code FROM pedagogy_model_change_lines WHERE change_id=:c ORDER BY sort_order"),
                                            {"c": str(change_id)}).all()]
        code = body.course_code.strip().upper()
        if code not in order:
            raise HTTPException(404, "Cours absent de ce bulletin")
        i = order.index(code); j = i - 1 if body.direction == "up" else i + 1
        if 0 <= j < len(order):
            order[i], order[j] = order[j], order[i]
            for k, c in enumerate(order, start=1):
                conn.execute(text("UPDATE pedagogy_model_change_lines SET sort_order=:o WHERE change_id=:c AND course_code=:k"),
                             {"o": k, "c": str(change_id), "k": c})
        return _view(conn, actor, ch)


@router.post("/model-changes/{change_id}/use-report")
def use_report(change_id: UUID, body: UseReportIn, actor: ActorContext = Depends(require_school_actor),
               services: AppServices = Depends(get_services), _module: ActorContext = Depends(require_pedagogy)):
    """Take, in one gesture, the bulletin another school already reported for this class (lines only)."""
    _need(actor, MANAGE)
    with _tx(services, actor) as conn:
        ch = _load(conn, actor, change_id)
        year = conn.execute(text("SELECT label FROM academic_years WHERE id=:y"), {"y": str(ch["academic_year_id"])}).scalar()
        row = next((r for r in conn.execute(text("SELECT * FROM pedagogy_model_suggestions(:c, :y, :s)"),
                    {"c": ch["ref_class_code"], "y": year or "", "s": str(actor.school_id)}).all() if r[0] == body.signature), None)
        if row is None:
            raise HTTPException(404, "Ce bulletin signalé n’existe plus")
        taught = {r[0]: r[1] for r in conn.execute(text("SELECT course_code,taught FROM pedagogy_model_change_lines WHERE change_id=:c"), {"c": str(change_id)}).all()}
        conn.execute(text("DELETE FROM pedagogy_model_change_lines WHERE change_id=:c"), {"c": str(change_id)})
        for line in row[1]:
            here = taught.get(line["course_code"], True) and line.get("calculable", True)
            conn.execute(text(SQL_ADD_LINE), {"c": str(change_id), "s": str(actor.school_id), "k": line["course_code"], "o": line["sort_order"], "src": line["source"],
                 "e": line["has_exam"], "calc": here, "t": here, **{k: line[k] for k in MAX_KEYS}})
        conn.execute(text("UPDATE pedagogy_model_changes SET origin='SHARED', version=version+1 WHERE id=:c"), {"c": str(change_id)})
        _audit(conn, actor, "PEDAGOGY_MODEL_CHANGE_SHARED_USED", change_id, new={"signature": body.signature, "schools": int(row[2])})
        return _view(conn, actor, _load(conn, actor, change_id))


@router.post("/model-changes/{change_id}/apply")
def apply_change(change_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
                 _module: ActorContext = Depends(require_pedagogy)):
    _need(actor, MANAGE)
    with _tx(services, actor) as conn:
        ch = _load(conn, actor, change_id)
        in_use = conn.execute(text("""SELECT id FROM pedagogy_programmes WHERE school_id=:s AND academic_year_id=:y AND ref_class_code=:c
            AND status='VALIDATED' FOR UPDATE"""), {"s": str(actor.school_id), "y": str(ch["academic_year_id"]), "c": ch["ref_class_code"]}).scalar()
        if str(in_use) != str(ch["from_programme_id"]):
            raise HTTPException(409, "Le programme de cette classe a changé entre-temps : annulez et recommencez.")
        new = _lines(conn, SQL_CHANGE_LINES, change_id)
        if not new:
            raise HTTPException(409, "Le nouveau bulletin n’a aucun cours.")
        old = _lines(conn, SQL_PROGRAMME_LINES, in_use)
        diffs = mc.differences(old, new)
        if not diffs:
            raise HTTPException(409, "Ce bulletin est identique au programme en service : rien à appliquer.")
        conversions, kept = mc.plan_conversions(_grades(conn, actor, ch), new)
        # 1. the marks: converted with the parent's formula, traced, the old value kept in the history
        for cv in conversions:
            done = conn.execute(text("""UPDATE pedagogy_grades SET value=:v, max_value=:mx, version=version+1 WHERE id=:g AND value=:old AND max_value=:omx"""),
                                {"v": cv.new_value, "mx": cv.new_max, "g": cv.grade_id, "old": cv.old_value, "omx": cv.old_max}).rowcount
            if not done:
                raise HTTPException(409, "Une cote vient d’être modifiée par un enseignant : réessayez.")
            conn.execute(text("""INSERT INTO pedagogy_grade_history(school_id,grade_id,old_status,old_value,new_status,new_value,changed_by,source)
                VALUES(:s,:g,'NOTE',:ov,'NOTE',:nv,:m,'CONVERSION')"""), {"s": str(actor.school_id), "g": cv.grade_id, "ov": cv.old_value, "nv": cv.new_value,
                                                                          "m": str(actor.membership_id)})
            conn.execute(text("""INSERT INTO pedagogy_grade_conversions(school_id,change_id,grade_id,old_value,old_max,new_value,new_max)
                VALUES(:s,:c,:g,:ov,:om,:nv,:nm)"""), {"s": str(actor.school_id), "c": str(change_id), "g": cv.grade_id, "ov": cv.old_value,
                                                       "om": cv.old_max, "nv": cv.new_value, "nm": cv.new_max})
        # an empty or « a » cell takes the new maximum too (no value to convert)
        n = {l["course_code"]: l for l in new}
        for g in _grades(conn, actor, ch):
            line = n.get(g["course_code"])
            new_max = int(line[mc.COLUMN[g["period_code"]]]) if line else 0
            if g["status"] != "NOTE" and new_max > 0 and new_max != int(g["max_value"]):
                conn.execute(text("UPDATE pedagogy_grades SET max_value=:mx, version=version+1 WHERE id=:g"), {"mx": new_max, "g": str(g["id"])})
        # 2. the programme: the new bulletin replaces the one in use (archived, never deleted)
        conn.execute(text("UPDATE pedagogy_programmes SET status='ARCHIVED', archived_at=now(), version=version+1 WHERE id=:p"), {"p": str(in_use)})
        structure = ch["structure"]
        pid = conn.execute(text("""INSERT INTO pedagogy_programmes(school_id,academic_year_id,ref_class_code,structure,status,based_on_version,replaces_id,
              created_by,validated_by,validated_at) VALUES(:s,:y,:c,:t,'VALIDATED',:v,:r,:u,:u,now()) RETURNING id"""),
            {"s": str(actor.school_id), "y": str(ch["academic_year_id"]), "c": ch["ref_class_code"], "t": structure, "v": CURRENT_VERSION,
             "r": str(in_use), "u": str(actor.user_id)}).scalar()
        official = {r[0]: (r[1], r[2]) for r in conn.execute(text("SELECT course_code,domain,subdomain FROM ref_programme_lines WHERE class_code=:c"),
                                                            {"c": ch["ref_class_code"]}).all()}
        for line in new:
            dom = official.get(line["course_code"], (None, None))
            conn.execute(text(SQL_NEW_PROGRAMME_LINE), {"p": str(pid), "s": str(actor.school_id), "k": line["course_code"], "o": line["sort_order"], "src": line["source"], "m": line["mandatory"],
                 "e": line["has_exam"], "calc": line["calculable"], "t": line["taught"], "sem": structure == "SEMESTRIEL", "d": dom[0], "sd": dom[1],
                 **{k: line[k] for k in MAX_KEYS}})
        summary = {"differences": {t: sum(1 for d in diffs if d["type"] == t) for t in mc.LABELS if any(d["type"] == t for d in diffs)},
                   "converted_marks": len(conversions), "kept_marks": len(kept)}
        conn.execute(text("""UPDATE pedagogy_model_changes SET status='APPLIED', to_programme_id=:p, decided_by=:m, decided_at=now(), summary=CAST(:sm AS jsonb),
            version=version+1 WHERE id=:c"""), {"p": str(pid), "m": str(actor.membership_id), "sm": json.dumps(summary), "c": str(change_id)})
        # 3. the other schools: the lines of this bulletin (never who reported it)
        year = conn.execute(text("SELECT label FROM academic_years WHERE id=:y"), {"y": str(ch["academic_year_id"])}).scalar()
        shared = [{k: (int(l[k]) if k in MAX_KEYS or k == "sort_order" else l[k]) for k in ("course_code", "sort_order", "source", "has_exam", "calculable", *MAX_KEYS)}
                  for l in new]
        for l in shared:                                       # a course not taught HERE is still on the State's bulletin, counted elsewhere
            l["calculable"] = True if l["source"] == "AJOUT_ETAT" else l["calculable"]
        conn.execute(text("""INSERT INTO pedagogy_model_reports(school_id,change_id,ref_class_code,school_year,signature,lines)
            VALUES(:s,:c,:r,:y,:sig,CAST(:l AS jsonb))"""), {"s": str(actor.school_id), "c": str(change_id), "r": ch["ref_class_code"], "y": year or "",
                                                            "sig": mc.signature(shared), "l": json.dumps(shared)})
        _audit(conn, actor, "PEDAGOGY_MODEL_CHANGE_APPLIED", change_id, new={"ref_class": ch["ref_class_code"], **summary})
        return _view(conn, actor, _load(conn, actor, change_id, draft=False))


@router.post("/model-changes/{change_id}/cancel")
def cancel_change(change_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
                  _module: ActorContext = Depends(require_pedagogy)):
    _need(actor, MANAGE)
    with _tx(services, actor) as conn:
        ch = _load(conn, actor, change_id)
        conn.execute(text("""UPDATE pedagogy_model_changes SET status='CANCELLED', decided_by=:m, decided_at=now(), version=version+1 WHERE id=:c"""),
                     {"m": str(actor.membership_id), "c": str(change_id)})
        _audit(conn, actor, "PEDAGOGY_MODEL_CHANGE_CANCELLED", change_id, old={"ref_class": ch["ref_class_code"]})
    return {"cancelled": True}
