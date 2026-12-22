"""Pedagogy — official referential and class links (V2 lot 1, owner 2026-11-22). Every route: pedagogy module + right.

GET    /pedagogy/referential                     options (by group), classes, which classes have a programme
GET    /pedagogy/referential/classes/{code}      one official class: its programme (bulletin order, maxima, totals)
GET    /pedagogy/class-links                     classes of the active year → official class (link or suggestion)
PUT    /pedagogy/class-links/{class_id}          link a class (pedagogy.class_links.manage)
DELETE /pedagogy/class-links/{class_id}          remove a link
POST   /pedagogy/class-links/accept-suggestions  link every unlinked class that has a suggestion
A section-scoped member (préfet of one section) sees and links only the classes of his section(s).
"""
from __future__ import annotations

from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from edusync.adapters.postgres_class_links import PostgresClassLinkDesk
from edusync.adapters.postgres_repositories import PostgresAuditRepository
from edusync.bootstrap.dependencies import get_services, require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.modules.audit.domain.audit import AuditRecord
from edusync.modules.pedagogy.domain.referential import CURRENT_VERSION, GROUP_LABEL, MAX_KEYS, suggest_official_class, totals
from edusync.modules.school_modules.api.guard import require_pedagogy
from edusync.shared.application.context import ActorContext

router = APIRouter(tags=["Pédagogie (V2) — référentiel"])
# constant column list (no value is ever interpolated in SQL)
READ, MANAGE = "pedagogy.referential.read", "pedagogy.class_links.manage"


class LinkBody(BaseModel):
    ref_class_code: str = Field(min_length=2, max_length=16)


def _need(actor: ActorContext, capability: str) -> None:
    try:
        actor.require(capability)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc


def _sections(actor: ActorContext, capability: str) -> set[str] | None:
    """None = whole school; else the section codes the member may act on."""
    scopes = actor.scopes_for(capability)
    if not scopes or any(t == "SCHOOL" for t, _ in scopes):
        return None
    return {str(v).upper() for t, v in scopes if t == "SECTION" and v}


def _tx(services: AppServices, actor: ActorContext):
    return services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id)


def _audit(conn, actor: ActorContext, action: str, entity_id: UUID, old=None, new=None) -> None:
    PostgresAuditRepository(conn).append(AuditRecord(action=action, entity_type="PedagogyClassLink", entity_id=entity_id,
                                                     actor_user_id=actor.user_id, school_id=actor.school_id, source=actor.source,
                                                     reason=None, old_data=old, new_data=new, correlation_id=uuid4()))


@router.get("/referential")
def referential(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
        _module: ActorContext = Depends(require_pedagogy)):
    _need(actor, READ)
    with _tx(services, actor) as conn:
        desk = PostgresClassLinkDesk(conn)
        version = desk.version()
        sections = desk.sections()
        options = desk.options()
        classes = desk.official_classes()
    if version is None:
        raise HTTPException(503, "Référentiel officiel non chargé")
    return {"version": {**dict(version), "published_on": version["published_on"].isoformat()},
            "sections": [dict(s) for s in sections],
            "groups": [{"code": g, "label": label, "options": [dict(o) for o in options if o["option_group"] == g]} for g, label in GROUP_LABEL.items()],
            "classes": [{**dict(c), "has_programme": c["courses"] > 0} for c in classes]}


@router.get("/referential/classes/{code}")
def referential_class(code: str, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
        _module: ActorContext = Depends(require_pedagogy)):
    _need(actor, READ)
    with _tx(services, actor) as conn:
        desk = PostgresClassLinkDesk(conn)
        cls = desk.official_class(code.strip().upper())
        if cls is None:
            raise HTTPException(404, "Classe officielle introuvable")
        lines = desk.official_lines(cls["code"])
    rows = [dict(r) for r in lines]
    return {"version": CURRENT_VERSION, "class": dict(cls), "lines": rows, "totals": totals(rows),
            "columns": list(MAX_KEYS) if cls["structure"] == "TRIMESTRIEL" else list(MAX_KEYS[:6])}


def _school_classes(conn, actor: ActorContext, sections: set[str] | None, class_id: UUID | None = None) -> list[dict]:
    rows = PostgresClassLinkDesk(conn).school_classes(actor.school_id, class_id)          # 7e/8e EB before the humanities
    return [dict(r) for r in rows if sections is None or str(r["section_code"]).upper() in sections]


@router.get("/class-links")
def class_links(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
        _module: ActorContext = Depends(require_pedagogy)):
    _need(actor, READ)
    with _tx(services, actor) as conn:
        rows = _school_classes(conn, actor, _sections(actor, READ))
        desk = PostgresClassLinkDesk(conn)
        sigles = desk.option_sigles()
        labels = desk.official_labels()
    items = []
    for r in rows:
        suggestion = None if r["ref_class_code"] else suggest_official_class(r["reference_code"], r["option_code"], sigles)
        suggestion = suggestion if suggestion in labels else None
        linked = r["ref_class_code"]
        items.append({"class_id": str(r["id"]), "code": r["code"], "label": r["label"], "level": r["reference_code"],
                      "section_code": r["section_code"], "section_label": r["section_label"], "option_code": r["option_code"],
                      "option_label": r["option_label"],
                      "link": {"ref_class_code": linked, "label": r["ref_label"], "linked_at": r["linked_at"].isoformat(),
                               "has_programme": r["ref_courses"] > 0, "version": r["link_version"]} if linked else None,
                      "suggestion": {"ref_class_code": suggestion, "label": labels[suggestion][0], "has_programme": labels[suggestion][1] > 0} if suggestion else None})
    linked_n = sum(1 for i in items if i["link"])
    return {"version": CURRENT_VERSION, "can_manage": MANAGE in actor.permissions, "items": items,
            "summary": {"classes": len(items), "linked": linked_n, "to_confirm": sum(1 for i in items if not i["link"] and i["suggestion"]),
                        "without_suggestion": sum(1 for i in items if not i["link"] and not i["suggestion"]),
                        "without_programme": sum(1 for i in items if i["link"] and not i["link"]["has_programme"])}}


def _one_class(conn, actor: ActorContext, class_id: UUID) -> dict:
    rows = _school_classes(conn, actor, _sections(actor, MANAGE), class_id)
    if not rows:
        raise HTTPException(404, "Classe introuvable dans votre périmètre")
    return rows[0]


@router.put("/class-links/{class_id}")
def link_class(class_id: UUID, body: LinkBody, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
        _module: ActorContext = Depends(require_pedagogy)):
    _need(actor, MANAGE)
    code = body.ref_class_code.strip().upper()
    with _tx(services, actor) as conn:
        cls = _one_class(conn, actor, class_id)
        desk = PostgresClassLinkDesk(conn)
        if not desk.official_exists(code):
            raise HTTPException(404, "Classe officielle introuvable")
        if cls["ref_class_code"] == code:
            return {"class_id": str(class_id), "ref_class_code": code, "changed": False}
        desk.link(actor.school_id, class_id, code, actor.user_id)
        _audit(conn, actor, "PEDAGOGY_CLASS_LINKED", class_id, old={"ref_class_code": cls["ref_class_code"]},
               new={"class": cls["code"], "ref_class_code": code})
    return {"class_id": str(class_id), "ref_class_code": code, "changed": True}


@router.delete("/class-links/{class_id}")
def unlink_class(class_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
        _module: ActorContext = Depends(require_pedagogy)):
    _need(actor, MANAGE)
    with _tx(services, actor) as conn:
        cls = _one_class(conn, actor, class_id)
        if not cls["ref_class_code"]:
            return {"class_id": str(class_id), "changed": False}
        PostgresClassLinkDesk(conn).unlink(actor.school_id, class_id)
        _audit(conn, actor, "PEDAGOGY_CLASS_UNLINKED", class_id, old={"class": cls["code"], "ref_class_code": cls["ref_class_code"]})
    return {"class_id": str(class_id), "changed": True}


@router.post("/class-links/accept-suggestions")
def accept_suggestions(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
        _module: ActorContext = Depends(require_pedagogy)):
    """Links every class of the member's scope that has a suggestion and no link yet. Safe to repeat."""
    _need(actor, MANAGE)
    with _tx(services, actor) as conn:
        desk = PostgresClassLinkDesk(conn)
        sigles = desk.option_sigles()
        official = desk.official_codes()
        done = []
        for r in _school_classes(conn, actor, _sections(actor, MANAGE)):
            code = None if r["ref_class_code"] else suggest_official_class(r["reference_code"], r["option_code"], sigles)
            if code and code in official:
                desk.link(actor.school_id, r["id"], code, actor.user_id, replace=False)
                done.append({"class": r["code"], "ref_class_code": code})
        if done:
            _audit(conn, actor, "PEDAGOGY_CLASS_SUGGESTIONS_ACCEPTED", actor.school_id, new={"linked": done})
    return {"linked": len(done), "items": done}
