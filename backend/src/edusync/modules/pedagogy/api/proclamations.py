"""Proclamation and synthesis (V2 lot 4e, owner 2026-11-26: « pour la proclamation et synthèse tu peux lire attentivement
le père »). Parent project PROCL-TPL-01 / SYN-TPL-01: the class's « LISTE DE PROCLAMATION DES RÉSULTATS » of one column
(period, exam, semester or trimester, year) and the section's « SYNTHÈSE DES RÉSULTATS » built from the same results.

GET /pedagogy/proclamations/class.pdf?class_id&column        the class's list — the direction or the titular (class_data)
GET /pedagogy/proclamations/synthesis.pdf?section_code&column the section's synthesis — the direction of that section
GET /pedagogy/proclamations/state?class_id                   lot 4g: every column — over? proclaimed? ready? and what to do next
POST /pedagogy/proclamations/proclaim                        lot 4g: « Proclamer » — the titular (or the direction): the list archived
POST /pedagogy/proclamations/{id}/cancel                     lot 4g: the direction only, with a reason (kept, never deleted)
GET /pedagogy/proclamations/archives/{id}.pdf                lot 4g: the archived list, identical to the one read
Everything comes from domain.results (places, totals, percentages, statistics): the documents never compute."""
from __future__ import annotations

from uuid import UUID

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import text

from edusync.bootstrap.dependencies import get_services, require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.modules.pedagogy.api.bulletins import ascii_name
from edusync.modules.pedagogy.api.calendar import active_year
from edusync.modules.pedagogy.api.results import READ, class_data
from edusync.modules.pedagogy.application import proclamation_pdf as pp
from edusync.modules.pedagogy.domain import results as rs
from edusync.modules.school_modules.api.guard import require_pedagogy
from edusync.shared.application.context import ActorContext

router = APIRouter(tags=["Pédagogie (V2) — proclamation et synthèse"])
# the title the synthesis is signed with, first held role wins (parent model: « Préfet / directeur (primaire, maternelle) /
# directeur des études : son nom complet »)
SIGNATORY_ROLES = ("PREFET_ETUDES", "DIRECTEUR_ETUDES", "DIRECTEUR_PRIMAIRE", "DIRECTRICE_MATERNELLE", "DIRECTEUR_MATERNELLE",
                   "PROMOTEUR", "ADMIN_SYSTEME_ECOLE")
SQL_SCHOOL = """SELECT s.id,s.name,s.address,s.city,b.logo_object_key FROM schools s LEFT JOIN school_branding b ON b.school_id=s.id
    WHERE s.id=:s"""
SQL_TITULAR = """SELECT m.user_id FROM pedagogy_class_titulars t JOIN school_memberships m ON m.id=t.membership_id WHERE t.class_id=:c"""
SQL_SECTION_CLASSES = """SELECT c.id,c.label,s.label AS section_label,rc.structure FROM school_classes c
    JOIN school_sections s ON s.id=c.section_id
    JOIN pedagogy_class_links lk ON lk.class_id=c.id JOIN ref_classes rc ON rc.code=lk.ref_class_code
    WHERE c.school_id=:s AND c.academic_year_id=:y AND c.enabled AND upper(s.code)=:sec
      AND EXISTS (SELECT 1 FROM pedagogy_programmes p WHERE p.school_id=c.school_id AND p.academic_year_id=c.academic_year_id
                  AND p.ref_class_code=lk.ref_class_code AND p.status='VALIDATED')
    ORDER BY rc.level_order, c.label"""
DIRECTION = "pedagogy.calendar.manage"         # who closes the periods may proclaim a class of its sections
SQL_ACTIVE = """SELECT id,column_code,snapshot,classified,non_classified,proclaimed_by_name,proclaimed_at FROM pedagogy_proclamations
    WHERE school_id=:s AND class_id=:c AND status='PROCLAIMED'"""
SQL_INSERT = """INSERT INTO pedagogy_proclamations(school_id,academic_year_id,class_id,column_code,snapshot,classified,non_classified,
    proclaimed_by,proclaimed_by_name) VALUES(:s,:y,:c,:col,CAST(:snap AS jsonb),:n,:nc,:m,:who) RETURNING id,proclaimed_at"""
SQL_ONE = """SELECT p.*,c.section_id FROM pedagogy_proclamations p JOIN school_classes c ON c.id=p.class_id WHERE p.id=:i AND p.school_id=:s"""
SQL_CANCEL = """UPDATE pedagogy_proclamations SET status='CANCELLED',cancelled_by=:m,cancelled_at=now(),cancel_reason=:r
    WHERE id=:i AND school_id=:s AND status='PROCLAIMED'"""
SQL_SECTION = """SELECT s.code FROM school_classes c JOIN school_sections s ON s.id=c.section_id WHERE c.id=:c"""
SQL_ROLES = """SELECT r.code,r.label FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id WHERE a.membership_id=:m AND a.active"""


def _tx(services: AppServices, actor: ActorContext):
    return services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id)


def _letterhead(conn, actor: ActorContext) -> pp.Letterhead:
    from edusync.modules.documents.application.identity import apply_document_preferences
    from edusync.modules.documents.application.object_store import logo_stream
    row = conn.execute(text(SQL_SCHOOL), {"s": str(actor.school_id)}).mappings().first()
    if row is None:
        return pp.Letterhead()
    school = apply_document_preferences(conn, {**dict(row), "id": str(row["id"])})
    return pp.Letterhead(name=row["name"] or "", address=row["address"] or "", city=row["city"] or "", logo=logo_stream(school))


def _column(structure: str, column: str) -> str:
    column = column.strip().upper()
    if column not in dict(rs.STRUCTURES[structure]):
        raise HTTPException(422, f"« {column} » n’existe pas pour cette classe ({structure.lower()}).")
    return column


def _live(conn, services: AppServices, actor: ActorContext, class_id: UUID, column: str) -> tuple[dict, str, str, pp.ClassProclamation, pp.Letterhead]:
    """Today's list of one column (the documents never compute: domain.results does)."""
    from edusync.modules.access.api.router import _user_cards
    data = class_data(conn, actor, class_id)
    structure = data["class"]["structure"] or "SEMESTRIEL"
    column = _column(structure, column)
    titular = conn.execute(text(SQL_TITULAR), {"c": str(class_id)}).scalar_one_or_none()
    head = _letterhead(conn, actor)
    results = rs.class_results(data["lines"], structure, column, data["pupils"], data["marks"])
    titular_name = _user_cards(services, {str(titular)}).get(str(titular), {}).get("full_name", "") if titular else ""
    return data, structure, column, pp.ClassProclamation(data["class"]["label"], data["class"]["section_label"], titular_name, results,
                                                          rs.statistics(results)), head


def _pdf(pdf: bytes, name: str) -> Response:
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{ascii_name(name)}.pdf"'})


def _active(conn, actor: ActorContext, class_id) -> dict:
    return {r["column_code"]: r for r in conn.execute(text(SQL_ACTIVE), {"s": str(actor.school_id), "c": str(class_id)}).mappings()}


@router.get("/proclamations/class.pdf")
def class_proclamation(class_id: UUID, column: str = Query(default="P1", max_length=8), actor: ActorContext = Depends(require_school_actor),
                       services: AppServices = Depends(get_services), _module: ActorContext = Depends(require_pedagogy)):
    """The proclaimed list once the column is proclaimed (identical, from its archive), else today's list (a preview)."""
    with _tx(services, actor) as conn:
        data, structure, column, doc, head = _live(conn, services, actor, class_id, column)
        archived = _active(conn, actor, class_id).get(column)
    name = f"proclamation-{data['class']['label']}-{rs.LABELS[column]}"
    if archived:
        return _pdf(pp.from_snapshot(archived["snapshot"], head.logo), name)
    return _pdf(pp.proclamation_pdf(head, doc, pp.column_title(column, structure), data["year"]["label"]), name)


# ---------------------------------------------------------------------------------------------- lot 4g: « Proclamer »
class ProclaimIn(BaseModel):
    class_id: UUID
    column: str = Field(min_length=2, max_length=8)
    accept_non_classes: bool = False        # « Proclamer quand même : ces élèves seront non classés sur la liste »


class CancelIn(BaseModel):
    reason: str = Field(min_length=5, max_length=500)


def _direction_of(actor: ActorContext, section_code: str | None) -> bool:
    if DIRECTION not in actor.permissions:
        return False
    scopes = actor.scopes_for(DIRECTION)
    allowed = {str(v).upper() for t, v in scopes if t == "SECTION" and v}
    return not scopes or any(t == "SCHOOL" for t, _ in scopes) or str(section_code or "").upper() in allowed


def _over(states: dict, structure: str, column: str) -> bool:
    """A column can be proclaimed once every period it adds up is over (its entry may still be open)."""
    return all(states.get(p, {}).get("state") in ("OPEN", "CLOSED") for p in rs.sources(structure, column))


@router.get("/proclamations/state")
def proclamation_state(class_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
                       _module: ActorContext = Depends(require_pedagogy)):
    """The assistant of the class: for every column, is it over, proclaimed, ready — and the one thing to do now."""
    from edusync.modules.pedagogy.api.calendar import period_states
    with _tx(services, actor) as conn:
        data = class_data(conn, actor, class_id)
        structure = data["class"]["structure"] or "SEMESTRIEL"
        states = period_states(conn, actor, data["year"], structure)
        done = _active(conn, actor, class_id)
        section = conn.execute(text(SQL_SECTION), {"c": str(class_id)}).scalar_one_or_none()
    columns, todo = [], None
    for code, _ in rs.STRUCTURES[structure]:
        over = _over(states, structure, code)
        results = rs.class_results(data["lines"], structure, code, data["pupils"], data["marks"]) if over else []
        nc = sum(1 for r in results if r.status == "NON_CLASSE")
        ranked = sum(1 for r in results if r.status == "CLASSE")
        p = done.get(code)
        columns.append({"code": code, "label": rs.LABELS[code], "over": over, "classified": ranked, "non_classified": nc,
                        "ready": over and not p and nc == 0 and ranked > 0,
                        "proclaimed": {"id": str(p["id"]), "at": p["proclaimed_at"].isoformat(), "by": p["proclaimed_by_name"] or "",
                                       "non_classified": p["non_classified"]} if p else None})
        if todo is None and over and not p and ranked > 0:
            label = "l’année" if code == "TG" else rs.LABELS[code]
            if nc == 0:
                todo = {"column": code, "kind": "READY", "message": f"Votre classe est prête : proclamez les résultats de {label}."}
            else:
                todo = {"column": code, "kind": "WAITING",
                        "message": f"{rs.LABELS[code]} : {nc} élève{'s' if nc > 1 else ''} encore non classé{'s' if nc > 1 else ''}. "
                                   "Faites donner les cotes qui manquent, ou proclamez quand même : ils seront non classés sur la liste."}
    return {"class": {"id": str(class_id), "label": data["class"]["label"]},
            "can_proclaim": bool(data["class"]["is_titular"]) or _direction_of(actor, section),
            # 11/12/2026: the screen offers « Annuler la proclamation » to the direction only (the server checks again)
            "can_cancel": _direction_of(actor, section), "columns": columns, "next": todo}


@router.post("/proclamations/proclaim")
def proclaim(body: ProclaimIn, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
             _module: ActorContext = Depends(require_pedagogy)):
    """Owner 2026-11-26: the titular clicks « Proclamer » (the direction may). The list is archived as read; never redone."""
    import json
    from edusync.modules.access.api.router import _user_cards
    from edusync.modules.pedagogy.api.calendar import period_states
    with _tx(services, actor) as conn:
        data, structure, column, doc, head = _live(conn, services, actor, body.class_id, body.column)
        section = conn.execute(text(SQL_SECTION), {"c": str(body.class_id)}).scalar_one_or_none()
        if not (data["class"]["is_titular"] or _direction_of(actor, section)):
            raise HTTPException(403, "Le titulaire de la classe proclame ses résultats (ou la direction de la section).")
        if not _over(period_states(conn, actor, data["year"], structure), structure, column):
            raise HTTPException(409, f"{rs.LABELS[column]} : pas encore terminé, on proclame à la fin.")
        if column in _active(conn, actor, body.class_id):
            raise HTTPException(409, "Ces résultats sont déjà proclamés : la liste est gardée telle qu’elle a été lue.")
        ranked = [r for r in doc.results if r.status == "CLASSE"]
        nc = [r for r in doc.results if r.status == "NON_CLASSE"]
        if not ranked:
            raise HTTPException(409, "Aucun élève n’est classé : donnez d’abord les cotes.")
        if nc and not body.accept_non_classes:
            many = "s" if len(nc) > 1 else ""
            raise HTTPException(409, {"code": "NON_CLASSES", "message": f"{len(nc)} élève{many} non classé{many} : proclamer quand même ? "
                                      f"Ils seront non classés sur la liste.", "names": [r.name for r in nc]})
        who = _user_cards(services, {str(actor.user_id)}).get(str(actor.user_id), {}).get("full_name", "")
        snap = pp.to_snapshot(doc, pp.column_title(column, structure), data["year"]["label"], head, date.today())
        row = conn.execute(text(SQL_INSERT), {"s": str(actor.school_id), "y": str(data["year"]["id"]), "c": str(body.class_id), "col": column,
                                              "snap": json.dumps(snap, ensure_ascii=False), "n": len(ranked), "nc": len(nc),
                                              "m": str(actor.membership_id), "who": who or None}).mappings().one()
    return {"id": str(row["id"]), "column": column, "proclaimed_at": row["proclaimed_at"].isoformat(), "by": who,
            "classified": len(ranked), "non_classified": len(nc)}


@router.post("/proclamations/{proclamation_id}/cancel")
def cancel_proclamation(proclamation_id: UUID, body: CancelIn, actor: ActorContext = Depends(require_school_actor),
                        services: AppServices = Depends(get_services), _module: ActorContext = Depends(require_pedagogy)):
    """Exceptional (a list proclaimed by mistake): the direction of the section, with a reason; the archive is kept."""
    with _tx(services, actor) as conn:
        row = conn.execute(text(SQL_ONE), {"i": str(proclamation_id), "s": str(actor.school_id)}).mappings().first()
        if row is None:
            raise HTTPException(404, "Proclamation introuvable")
        section = conn.execute(text("SELECT code FROM school_sections WHERE id=:i"), {"i": str(row["section_id"])}).scalar_one_or_none()
        if not _direction_of(actor, section):
            raise HTTPException(403, "Seule la direction annule une proclamation, avec un motif.")
        done = conn.execute(text(SQL_CANCEL), {"m": str(actor.membership_id), "r": " ".join(body.reason.split()), "i": str(proclamation_id),
                                               "s": str(actor.school_id)}).rowcount
        if done != 1:
            raise HTTPException(409, "Cette proclamation est déjà annulée.")
    return {"id": str(proclamation_id), "status": "CANCELLED"}


@router.get("/proclamations/archives/{proclamation_id}.pdf")
def archived_proclamation(proclamation_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
                          _module: ActorContext = Depends(require_pedagogy)):
    """The archived list, identical to the one read (a cancelled one too, for the history)."""
    with _tx(services, actor) as conn:
        row = conn.execute(text(SQL_ONE), {"i": str(proclamation_id), "s": str(actor.school_id)}).mappings().first()
        if row is None:
            raise HTTPException(404, "Proclamation introuvable")
        class_data(conn, actor, row["class_id"])                      # the direction or the titular of that class only
        head = _letterhead(conn, actor)
    return _pdf(pp.from_snapshot(row["snapshot"], head.logo), f"proclamation-{row['snapshot']['class']}-{row['column_code']}")


@router.get("/proclamations/synthesis.pdf")
def section_synthesis(section_code: str = Query(min_length=1, max_length=32), column: str = Query(default="P1", max_length=8),
                      actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
                      _module: ActorContext = Depends(require_pedagogy)):
    from edusync.modules.access.api.router import _user_cards
    section = section_code.strip().upper()
    if READ not in actor.permissions:
        raise HTTPException(403, "Seule la direction imprime la synthèse des résultats")
    scopes = actor.scopes_for(READ)
    if scopes and not any(t == "SCHOOL" for t, _ in scopes) and section not in {str(v).upper() for t, v in scopes if t == "SECTION" and v}:
        raise HTTPException(403, "Cette section n’est pas sous votre direction")
    rows: list[tuple[str, dict]] = []
    with _tx(services, actor) as conn:
        year = active_year(conn, actor)
        classes = conn.execute(text(SQL_SECTION_CLASSES), {"s": str(actor.school_id), "y": str(year["id"]), "sec": section}).mappings().all()
        if not classes:
            raise HTTPException(404, "Aucune classe de cette section n’a de programme en service")
        wanted = column.strip().upper()
        usable = [c for c in classes if wanted in dict(rs.STRUCTURES.get(c["structure"] or "SEMESTRIEL", ()))]
        if not usable:
            raise HTTPException(422, f"« {wanted} » n’existe pas pour les classes de cette section.")
        structure = usable[0]["structure"] or "SEMESTRIEL"
        for c in usable:
            data = class_data(conn, actor, c["id"])
            rows.append((c["label"], rs.statistics(rs.class_results(data["lines"], c["structure"] or "SEMESTRIEL", wanted, data["pupils"], data["marks"]))))
        roles = {r["code"]: r["label"] for r in conn.execute(text(SQL_ROLES), {"m": str(actor.membership_id)}).mappings()}
        head = _letterhead(conn, actor)
    me = _user_cards(services, {str(actor.user_id)}).get(str(actor.user_id), {}).get("full_name", "")
    title = next((roles[c] for c in SIGNATORY_ROLES if c in roles), next(iter(roles.values()), "La direction"))
    pdf = pp.synthesis_pdf(head, classes[0]["section_label"], year["label"], pp.column_title(wanted, structure), rows,
                           pp.sum_statistics([s for _, s in rows]), f"{title} : {me}" if me else title)
    name = ascii_name(f"synthese-{classes[0]['section_label']}-{rs.LABELS[wanted]}")
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{name}.pdf"'})
