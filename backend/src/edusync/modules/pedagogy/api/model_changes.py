"""« Le bulletin de cette année est arrivé » (V2 lot 4c, owner 2026-11-26).

In the DRC the school buys the State's printed bulletins and discovers the new national model before the platform: its
direction (pedagogy.programmes.manage: préfet, directeur des études, direction de section within its section) applies it
for one official class, at once. Owner 2026-12-22: the titular of any school class linked to that official class may too;
with parallel classes one titular changes it for all (domain.model_change.may_change). Parent project: comparison of the two bulletins, migration of the local programme,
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

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from edusync.adapters.postgres_model_changes import PostgresModelChangeDesk
from edusync.bootstrap.dependencies import get_services, require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.modules.pedagogy.api.calendar import active_year
from edusync.modules.access.api.router import _user_cards
from edusync.modules.pedagogy.api.programmes import MANAGE, READ, _allowed, _audit, _linked_classes, _need, _programme_rows, _tx
from edusync.modules.pedagogy.domain import model_change as mc
from edusync.modules.pedagogy.domain import programme as prog
from edusync.modules.pedagogy.domain.referential import CURRENT_VERSION, MAX_KEYS
from edusync.modules.school_modules.api.guard import require_pedagogy
from edusync.shared.application.context import ActorContext

router = APIRouter(tags=["Pédagogie (V2) — nouveau bulletin de l’État"])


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


def _titular_of(conn, actor: ActorContext, year_id) -> set[str]:
    if actor.membership_id is None:
        return set()
    return PostgresModelChangeDesk(conn).titular_ref_classes(actor.school_id, actor.membership_id, year_id)


def _direction(actor: ActorContext, section_code: str) -> bool:
    return MANAGE in actor.permissions and _allowed(actor, MANAGE, section_code)


def _may(conn, actor: ActorContext, ref_class_code: str, section_code: str, year_id) -> bool:
    direction = _direction(actor, section_code)
    return mc.may_change(direction_allowed=direction, ref_class_code=ref_class_code,
                         titular_of=set() if direction else _titular_of(conn, actor, year_id))


def _load(conn, actor: ActorContext, change_id: UUID, *, draft: bool = True) -> dict:
    row = PostgresModelChangeDesk(conn).locked_change(actor.school_id, change_id)
    if row is None or not _may(conn, actor, row["ref_class_code"], row["section_code"], row["academic_year_id"]):
        raise HTTPException(404, "Changement introuvable")
    if draft and row["status"] != "DRAFT":
        raise HTTPException(409, "Ce changement est déjà " + ("appliqué." if row["status"] == "APPLIED" else "annulé."))
    return dict(row)


def _grades(conn, actor: ActorContext, change: dict) -> list[dict]:
    return PostgresModelChangeDesk(conn).class_grades(actor.school_id, change["academic_year_id"], change["ref_class_code"])


def _view(conn, actor: ActorContext, change: dict) -> dict:
    desk = PostgresModelChangeDesk(conn)
    labels = desk.course_labels()
    new = desk.change_lines(change["id"])
    old = desk.programme_lines(change["from_programme_id"]) if change["from_programme_id"] else []
    diffs = mc.differences(old, new)
    conversions, kept = mc.plan_conversions(_grades(conn, actor, change), new)
    year = desk.year_label(change["academic_year_id"])
    mine = mc.signature(new) if new else ""
    reports = [{"signature": r[0], "schools": int(r[2]), "first_reported": r[3].isoformat(), "same_as_mine": r[0] == mine,
                "courses": len(r[1]), "differences": len(mc.differences(old, [{**l, "taught": True} for l in r[1]]))}
               for r in desk.suggestions(change["ref_class_code"], year or "", actor.school_id)]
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
        rows = PostgresModelChangeDesk(conn).changes_of_year(actor.school_id, year["id"])
        titular = _titular_of(conn, actor, year["id"])
        # the direction sees the changes of its sections; a titular, those of the official classes of his classes
        rows = [r for r in rows if mc.may_change(direction_allowed=_direction(actor, r["section_code"]), ref_class_code=r["ref_class_code"],
                                                 titular_of=titular)]
        # who prepared / applied it: tenant RLS on users shows only one's own row, the members' names come the usual way
        cards = _user_cards(services, {str(u) for r in rows for u in (r["opened_by_user"], r["decided_by_user"]) if u})
    name = lambda u: cards.get(str(u), {}).get("full_name", "Membre") if u else None   # noqa: E731
    return {"items": [{**{k: v for k, v in dict(r).items() if k not in ("opened_by_user", "decided_by_user")}, "id": str(r["id"]),
                       "opened_at": r["opened_at"].isoformat(), "decided_at": r["decided_at"].isoformat() if r["decided_at"] else None,
                       "opened_by_name": name(r["opened_by_user"]), "decided_by_name": name(r["decided_by_user"])} for r in rows]}


@router.post("/model-changes")
def open_change(body: OpenIn, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
                _module: ActorContext = Depends(require_pedagogy)):
    code = body.ref_class_code.strip().upper()
    with _tx(services, actor) as conn:
        year = active_year(conn, actor)
        item = _linked_classes(conn, actor, year["id"]).get(code)
        if item is None:
            raise HTTPException(404, "Aucune classe de l’école n’est reliée à cette classe officielle")
        if not _may(conn, actor, code, item["section_code"], year["id"]):
            raise HTTPException(403, "Seuls la direction et le titulaire d’une classe de ce niveau changent son bulletin.")
        if not item["has_official"]:
            raise HTTPException(409, "Cette classe n’a pas de bulletin national : son programme se construit dans « Programmes ».")
        in_use = (_programme_rows(conn, actor, year["id"]).get(code) or {}).get("VALIDATED")
        if not in_use:
            raise HTTPException(409, "Adoptez d’abord le programme officiel de cette classe (« Programmes »).")
        desk = PostgresModelChangeDesk(conn)
        existing = desk.open_draft(actor.school_id, year["id"], code)
        if existing:
            return _view(conn, actor, _load(conn, actor, existing))
        cid = desk.create_draft(school_id=actor.school_id, academic_year_id=year["id"], ref_class_code=code, from_programme_id=in_use["id"],
                                membership_id=actor.membership_id)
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
    course = course_code.strip().upper()
    with _tx(services, actor) as conn:
        ch = _load(conn, actor, change_id)
        desk = PostgresModelChangeDesk(conn)
        if not desk.course_exists(course):
            raise HTTPException(404, "Cours inconnu du référentiel officiel")
        try:
            maxima = prog.maxima_from_terms(ch["structure"], body.term_points, body.has_exam)
            prog.check(ch["structure"], course, maxima, body.has_exam)
        except prog.ProgrammeError as exc:
            raise HTTPException(422, str(exc)) from exc
        values = dict(zip(MAX_KEYS, maxima))
        exists = desk.line_exists(change_id, course)
        params = {"c": str(change_id), "k": course, "e": body.has_exam, "t": body.taught, **values}
        if exists:
            desk.update_line(params)
        else:
            desk.add_line({**params, "s": str(actor.school_id), "o": desk.last_sort_order(change_id) + 1, "src": "AJOUT_ETAT", "calc": body.taught})
        _audit(conn, actor, "PEDAGOGY_MODEL_CHANGE_LINE", change_id, new={"course": course, "term_points": body.term_points, "exam": body.has_exam, "taught": body.taught})
        return _view(conn, actor, ch)


@router.delete("/model-changes/{change_id}/lines/{course_code}")
def remove_line(change_id: UUID, course_code: str, actor: ActorContext = Depends(require_school_actor),
                services: AppServices = Depends(get_services), _module: ActorContext = Depends(require_pedagogy)):
    course = course_code.strip().upper()
    with _tx(services, actor) as conn:
        ch = _load(conn, actor, change_id)
        n = PostgresModelChangeDesk(conn).remove_line(change_id, course)
        if not n:
            raise HTTPException(404, "Cours absent de ce bulletin")
        _audit(conn, actor, "PEDAGOGY_MODEL_CHANGE_LINE_REMOVED", change_id, old={"course": course})
        return _view(conn, actor, ch)


@router.post("/model-changes/{change_id}/move")
def move_line(change_id: UUID, body: MoveIn, actor: ActorContext = Depends(require_school_actor),
              services: AppServices = Depends(get_services), _module: ActorContext = Depends(require_pedagogy)):
    with _tx(services, actor) as conn:
        ch = _load(conn, actor, change_id)
        desk = PostgresModelChangeDesk(conn)
        order = desk.course_order(change_id)
        code = body.course_code.strip().upper()
        if code not in order:
            raise HTTPException(404, "Cours absent de ce bulletin")
        i = order.index(code); j = i - 1 if body.direction == "up" else i + 1
        if 0 <= j < len(order):
            order[i], order[j] = order[j], order[i]
            for k, c in enumerate(order, start=1):
                desk.set_sort_order(change_id, c, k)
        return _view(conn, actor, ch)


@router.post("/model-changes/{change_id}/use-report")
def use_report(change_id: UUID, body: UseReportIn, actor: ActorContext = Depends(require_school_actor),
               services: AppServices = Depends(get_services), _module: ActorContext = Depends(require_pedagogy)):
    """Take, in one gesture, the bulletin another school already reported for this class (lines only)."""
    with _tx(services, actor) as conn:
        ch = _load(conn, actor, change_id)
        desk = PostgresModelChangeDesk(conn)
        year = desk.year_label(ch["academic_year_id"])
        row = next((r for r in desk.suggestions(ch["ref_class_code"], year or "", actor.school_id) if r[0] == body.signature), None)
        if row is None:
            raise HTTPException(404, "Ce bulletin signalé n’existe plus")
        taught = desk.taught_courses(change_id)
        desk.clear_lines(change_id)
        for line in row[1]:
            here = taught.get(line["course_code"], True) and line.get("calculable", True)
            desk.add_line({"c": str(change_id), "s": str(actor.school_id), "k": line["course_code"], "o": line["sort_order"], "src": line["source"],
                           "e": line["has_exam"], "calc": here, "t": here, **{k: line[k] for k in MAX_KEYS}})
        desk.mark_shared(change_id)
        _audit(conn, actor, "PEDAGOGY_MODEL_CHANGE_SHARED_USED", change_id, new={"signature": body.signature, "schools": int(row[2])})
        return _view(conn, actor, _load(conn, actor, change_id))


@router.post("/model-changes/{change_id}/apply")
def apply_change(change_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
                 _module: ActorContext = Depends(require_pedagogy)):
    with _tx(services, actor) as conn:
        ch = _load(conn, actor, change_id)
        desk = PostgresModelChangeDesk(conn)
        in_use = desk.locked_programme_in_use(actor.school_id, ch["academic_year_id"], ch["ref_class_code"])
        if str(in_use) != str(ch["from_programme_id"]):
            raise HTTPException(409, "Le programme de cette classe a changé entre-temps : annulez et recommencez.")
        new = desk.change_lines(change_id)
        if not new:
            raise HTTPException(409, "Le nouveau bulletin n’a aucun cours.")
        old = desk.programme_lines(in_use)
        diffs = mc.differences(old, new)
        if not diffs:
            raise HTTPException(409, "Ce bulletin est identique au programme en service : rien à appliquer.")
        conversions, kept = mc.plan_conversions(_grades(conn, actor, ch), new)
        # 1. the marks: converted with the parent's formula, traced, the old value kept in the history
        for cv in conversions:
            if not desk.convert_mark(school_id=actor.school_id, change_id=change_id, membership_id=actor.membership_id, cv=cv):   # 'CONVERSION', pedagogy_grade_conversions
                raise HTTPException(409, "Une cote vient d’être modifiée par un enseignant : réessayez.")
        # an empty or « a » cell takes the new maximum too (no value to convert)
        n = {l["course_code"]: l for l in new}
        for g in _grades(conn, actor, ch):
            line = n.get(g["course_code"])
            new_max = int(line[mc.COLUMN[g["period_code"]]]) if line else 0
            if g["status"] != "NOTE" and new_max > 0 and new_max != int(g["max_value"]):
                desk.set_grade_maximum(g["id"], new_max)
        # 2. the programme: the new bulletin replaces the one in use (archived, never deleted)
        desk.archive_programme(in_use)
        structure = ch["structure"]
        pid = desk.create_programme(school_id=actor.school_id, academic_year_id=ch["academic_year_id"], ref_class_code=ch["ref_class_code"], structure=structure,
                                    based_on_version=CURRENT_VERSION, replaces_id=in_use, user_id=actor.user_id)
        official = desk.official_domains(ch["ref_class_code"])
        for line in new:
            dom = official.get(line["course_code"], (None, None))
            desk.add_programme_line({"p": str(pid), "s": str(actor.school_id), "k": line["course_code"], "o": line["sort_order"], "src": line["source"], "m": line["mandatory"],
                 "e": line["has_exam"], "calc": line["calculable"], "t": line["taught"], "sem": structure == "SEMESTRIEL", "d": dom[0], "sd": dom[1],
                 **{k: line[k] for k in MAX_KEYS}})
        summary = {"differences": {t: sum(1 for d in diffs if d["type"] == t) for t in mc.LABELS if any(d["type"] == t for d in diffs)},
                   "converted_marks": len(conversions), "kept_marks": len(kept)}
        desk.mark_applied(change_id=change_id, programme_id=pid, membership_id=actor.membership_id, summary=summary)
        # 3. the other schools: the lines of this bulletin (never who reported it)
        year = desk.year_label(ch["academic_year_id"])
        shared = [{k: (int(l[k]) if k in MAX_KEYS or k == "sort_order" else l[k]) for k in ("course_code", "sort_order", "source", "has_exam", "calculable", *MAX_KEYS)}
                  for l in new]
        for l in shared:                                       # a course not taught HERE is still on the State's bulletin, counted elsewhere
            l["calculable"] = True if l["source"] == "AJOUT_ETAT" else l["calculable"]
        desk.report(school_id=actor.school_id, change_id=change_id, ref_class_code=ch["ref_class_code"], school_year=year or "",
                    signature=mc.signature(shared), lines=shared)
        _audit(conn, actor, "PEDAGOGY_MODEL_CHANGE_APPLIED", change_id, new={"ref_class": ch["ref_class_code"], **summary})
        return _view(conn, actor, _load(conn, actor, change_id, draft=False))


@router.post("/model-changes/{change_id}/cancel")
def cancel_change(change_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
                  _module: ActorContext = Depends(require_pedagogy)):
    with _tx(services, actor) as conn:
        ch = _load(conn, actor, change_id)
        PostgresModelChangeDesk(conn).cancel(change_id, actor.membership_id)
        _audit(conn, actor, "PEDAGOGY_MODEL_CHANGE_CANCELLED", change_id, old={"ref_class": ch["ref_class_code"]})
    return {"cancelled": True}
