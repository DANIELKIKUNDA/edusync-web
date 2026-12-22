"""E13 — the « points scolaires » of the 4e des humanités (V2, owner 2026-11-27).

GET  /pedagogy/e13?class_id                  the class: each pupil's percentage today, the E13 decision applied (if any)
POST /pedagogy/e13/apply                     the titular (or the direction) gives each pupil's percentage of the year:
                                             every mark of the year is redone to give it, the pupil's profile kept
POST /pedagogy/e13/{id}/cancel               the marks before the decision come back (nothing is deleted)
GET  /pedagogy/e13/sheet.pdf?class_id        the fiche E13: general maximum once, then N°, names, total, percentage
PUT  /pedagogy/e13/centre                    the « Code du Centre » of the Examen d'État, typed once for the class (owner
                                             2026-12-14): printed on the bulletin of every pupil of the class
Only for the classes whose official bulletin is a finalist page (4e). Every change is written in the history of the mark
(origin E13) and the decision keeps who applied it and when."""
from __future__ import annotations

import json
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from edusync.adapters.postgres_pedagogy_e13 import PostgresE13Desk
from edusync.adapters.exam_frame_read_model import PostgresExamFrameReader
from edusync.adapters.postgres_exam_centre import PostgresExamCentres
from edusync.bootstrap.dependencies import get_services, require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.modules.pedagogy.api.bulletins import ascii_name
from edusync.modules.pedagogy.api.proclamations import _direction_of, _letterhead
from edusync.modules.pedagogy.api.results import class_data
from edusync.modules.pedagogy.application import bulletin_pdf as bp
from edusync.modules.pedagogy.application.exam_centre import ExamFrameQuery, SaveExamCentreCommand, read_centre_code, save_exam_centre
from edusync.modules.pedagogy.domain import e13 as e13d
from edusync.modules.pedagogy.domain import results as rs
from edusync.modules.school_modules.api.guard import require_pedagogy
from edusync.shared.application.context import ActorContext

router = APIRouter(tags=["Pédagogie (V2) — E13 (4e des humanités)"])


def _tx(services: AppServices, actor: ActorContext):
    return services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id)


class Item(BaseModel):
    student_id: UUID
    percent: int = Field(ge=0, le=100)


class ApplyIn(BaseModel):
    class_id: UUID
    items: list[Item] = Field(min_length=1, max_length=400)


class CentreIn(BaseModel):
    class_id: UUID
    code: str = Field(min_length=1, max_length=40)


def _context(conn, actor: ActorContext, class_id) -> tuple[dict, str, int]:
    data = class_data(conn, actor, class_id)
    ref = data["class"]["ref_class_code"] or ""
    lay = bp.layout_for(ref)
    if not (lay and lay.get("finalist")):
        raise HTTPException(409, "L’E13 concerne seulement les classes de 4e des humanités.")
    structure = data["class"]["structure"] or "SEMESTRIEL"
    maximum = sum(m for _, _, m in e13d.cells(data["lines"], structure))
    return data, structure, maximum


def _can(conn, actor: ActorContext, data: dict, class_id) -> bool:
    section = PostgresE13Desk(conn).section_code({"c": str(class_id)})
    return bool(data["class"]["is_titular"]) or _direction_of(actor, section)


@router.get("/e13")
def e13_view(class_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
             _module: ActorContext = Depends(require_pedagogy)):
    with _tx(services, actor) as conn:
        data, structure, maximum = _context(conn, actor, class_id)
        active = PostgresE13Desk(conn).active_e13({"s": str(actor.school_id), "c": str(class_id)})
        can = _can(conn, actor, data, class_id)
        centre = read_centre_code(ExamFrameQuery(actor.school_id, data["year"]["id"], class_id), PostgresExamFrameReader(conn))
    results = {r.student_id: r for r in rs.class_results(data["lines"], structure, "TG", data["pupils"], data["marks"])}
    pupils = []
    for p in data["pupils"]:
        if p.get("left"):
            continue
        r = results.get(p["student_id"])
        pupils.append({"student_id": p["student_id"], "name": p["name"], "status": r.status if r else None,
                       "percent": rs.show_percent(r.percent) if r and r.percent is not None else None})
    return {"class": {"id": str(class_id), "label": data["class"]["label"]}, "maximum": maximum, "can_apply": can, "pupils": pupils,
            "centre_code": centre,
            "active": {"id": str(active["id"]), "applied_at": active["applied_at"].isoformat(), "by": active["applied_by_name"] or "",
                       "items": active["items"]} if active else None}


@router.post("/e13/apply")
def e13_apply(body: ApplyIn, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
              _module: ActorContext = Depends(require_pedagogy)):
    from edusync.modules.access.api.router import _user_cards
    with _tx(services, actor) as conn:
        data, structure, maximum = _context(conn, actor, body.class_id)
        if not _can(conn, actor, data, body.class_id):
            raise HTTPException(403, "Le titulaire de la classe (ou la direction de la section) fixe les points E13.")
        if PostgresE13Desk(conn).active_e13_exists({"s": str(actor.school_id), "c": str(body.class_id)}):
            raise HTTPException(409, "Des points E13 sont déjà appliqués à cette classe : annulez-les d’abord pour en fixer d’autres.")
        present = {p["student_id"]: p for p in data["pupils"] if not p.get("left")}
        given = {str(i.student_id): i.percent for i in body.items}
        if set(given) - set(present):
            raise HTTPException(422, "Un élève de la liste n’est pas dans cette classe")
        missing = [p["name"] for sid, p in present.items() if sid not in given]
        if missing:
            raise HTTPException(422, f"Pourcentage manquant pour : {', '.join(missing[:6])}{' …' if len(missing) > 6 else ''}")
        params = {"s": str(actor.school_id), "c": str(body.class_id), "y": str(data["year"]["id"])}
        before = [dict(r) for r in PostgresE13Desk(conn).grade_cells({**params, "ids": list(given)})]
        old = {(str(r["student_id"]), r["course_code"], r["period_code"]): r for r in before}
        items = []
        try:
            for sid, pct in given.items():
                new = e13d.rescale(data["lines"], structure, data["marks"].get(sid, {}), pct)
                for code, periods in new.items():
                    for period, value in periods.items():
                        o = old.get((sid, code, period))
                        line = next(line for line in data["lines"] if line.course_code == code)
                        gid = PostgresE13Desk(conn).upsert_grade({**params, "st": sid, "k": code, "p": period, "status": "NOTE", "v": value,
                                                              "mx": line.maxima[period], "m": str(actor.membership_id)})
                        PostgresE13Desk(conn).trace_grade({"s": str(actor.school_id), "g": str(gid), "os": o["status"] if o else None,
                                                         "ov": o["value"] if o else None, "ns": "NOTE", "nv": value, "m": str(actor.membership_id)})
                total = sum(v for periods in new.values() for v in periods.values())
                items.append({"student_id": sid, "name": present[sid]["name"], "percent": pct, "total": total})
        except e13d.E13Error as exc:
            raise HTTPException(422, str(exc)) from exc
        items.sort(key=lambda i: (-i["total"], i["name"]))
        who = _user_cards(services, {str(actor.user_id)}).get(str(actor.user_id), {}).get("full_name", "")
        prev = [{k: (str(v) if k == "student_id" else v) for k, v in r.items()} for r in before]
        row = PostgresE13Desk(conn).record_e13({**params, "mx": maximum, "items": json.dumps(items, ensure_ascii=False), "prev": json.dumps(prev),
                                              "m": str(actor.membership_id), "who": who or None})
    return {"id": str(row["id"]), "applied_at": row["applied_at"].isoformat(), "maximum": maximum, "items": items}


@router.put("/e13/centre")
def e13_centre(body: CentreIn, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
               _module: ActorContext = Depends(require_pedagogy)):
    """Typed once by the titular of the 4e (or the direction): every pupil of the class has the same centre."""
    with _tx(services, actor) as conn:
        data, _, _ = _context(conn, actor, body.class_id)
        if not _can(conn, actor, data, body.class_id):
            raise HTTPException(403, "Le titulaire de la classe (ou la direction de la section) donne le code du centre.")
        try:
            code = save_exam_centre(SaveExamCentreCommand(actor.school_id, data["year"]["id"], body.class_id, body.code, actor.membership_id),
                                    PostgresExamCentres(conn))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    return {"class_id": str(body.class_id), "centre_code": code}


@router.post("/e13/{e13_id}/cancel")
def e13_cancel(e13_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
               _module: ActorContext = Depends(require_pedagogy)):
    """The marks before the decision come back; a mark that did not exist before is emptied (never deleted)."""
    with _tx(services, actor) as conn:
        row = PostgresE13Desk(conn).e13({"s": str(actor.school_id), "i": str(e13_id)})
        if row is None:
            raise HTTPException(404, "Décision E13 introuvable")
        data, _, _ = _context(conn, actor, row["class_id"])
        if not _can(conn, actor, data, row["class_id"]):
            raise HTTPException(403, "Le titulaire de la classe (ou la direction de la section) annule les points E13.")
        params = {"s": str(actor.school_id), "c": str(row["class_id"]), "y": str(row["academic_year_id"])}
        before = {(p["student_id"], p["course_code"], p["period_code"]): p for p in row["previous"]}
        now = [dict(r) for r in PostgresE13Desk(conn).grade_cells({**params, "ids": [i["student_id"] for i in row["items"]]})]
        for cur in now:
            key = (str(cur["student_id"]), cur["course_code"], cur["period_code"])
            back = before.get(key)
            status, value = (back["status"], back["value"]) if back else (None, None)
            mx = back["max_value"] if back else cur["max_value"]
            if (status, value) == (cur["status"], cur["value"]):
                continue
            gid = PostgresE13Desk(conn).upsert_grade({**params, "st": key[0], "k": key[1], "p": key[2], "status": status, "v": value, "mx": mx,
                                                  "m": str(actor.membership_id)})
            PostgresE13Desk(conn).trace_grade({"s": str(actor.school_id), "g": str(gid), "os": cur["status"], "ov": cur["value"], "ns": status,
                                             "nv": value, "m": str(actor.membership_id)})
        if PostgresE13Desk(conn).cancel_e13({"m": str(actor.membership_id), "i": str(e13_id), "s": str(actor.school_id)}) != 1:
            raise HTTPException(409, "Cette décision E13 est déjà annulée.")
    return {"id": str(e13_id), "status": "CANCELLED"}


@router.get("/e13/sheet.pdf")
def e13_sheet(class_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
              _module: ActorContext = Depends(require_pedagogy)):
    from edusync.modules.pedagogy.application.e13_pdf import e13_pdf
    with _tx(services, actor) as conn:
        data, _, _ = _context(conn, actor, class_id)
        active = PostgresE13Desk(conn).active_e13_row({"s": str(actor.school_id), "c": str(class_id)})
        if active is None:
            raise HTTPException(409, "Fixez d’abord les points E13 de la classe.")
        head = _letterhead(conn, actor)
    pdf = e13_pdf(head, data["class"]["label"], data["class"]["section_label"], data["year"]["label"], active["maximum"], active["items"])
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{ascii_name("fiche-E13-" + data["class"]["label"])}.pdf"'})

