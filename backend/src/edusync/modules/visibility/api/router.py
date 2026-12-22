"""« Qui voit quoi dans mon école » (owner, 2026-12-12) — the school's policy and the « in order » view it opens.

GET  /settings/visibility-policy        the level of each public (chosen or not), the ready models
PUT  /settings/visibility-policy        a model, or one level per public (the person who manages the rights of the school)
GET  /finance/standing/classes          the classes the person may follow, with the level the school opened to him
GET  /finance/standing?class_id=…       who is in order in that class for a fee and a month, cut to that level
"""
from __future__ import annotations

from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from edusync.adapters.postgres_visibility import PostgresVisibilityDesk
from edusync.adapters.postgres_repositories import PostgresAuditRepository
from edusync.bootstrap.dependencies import get_services, require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.modules.visibility import policy as vp
from edusync.shared.application.context import ActorContext
from edusync.modules.audit.domain.audit import AuditRecord

router = APIRouter(tags=["Qui voit quoi dans mon école"])
MANAGE = "access.roles.manage"


def _tx(services: AppServices, actor: ActorContext):
    return services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id)


def _out(conn, actor: ActorContext) -> dict:
    chosen = vp.chosen_levels(conn, actor.school_id)
    return {"audiences": [{"code": a, "label": vp.LABELS[a], "level": chosen.get(a, vp.UNCHOSEN[a]), "chosen": a in chosen,
                           "max": vp.MAX_LEVEL[a]} for a in vp.AUDIENCES],
            "levels": [{"level": k, "label": v} for k, v in vp.LEVELS.items()],
            "templates": [{"code": k, "levels": v} for k, v in vp.TEMPLATES.items()],
            "can_manage": MANAGE in actor.permissions}


@router.get("/settings/visibility-policy")
def get_policy(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    if MANAGE not in actor.permissions:
        raise HTTPException(403, "Seule la personne qui gère les accès de l'école règle « qui voit quoi ».")
    with _tx(services, actor) as conn:
        return _out(conn, actor)


class PolicyIn(BaseModel):
    template: str | None = None
    levels: dict[str, int] | None = None


@router.put("/settings/visibility-policy")
def put_policy(body: PolicyIn, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    if MANAGE not in actor.permissions:
        raise HTTPException(403, "Seule la personne qui gère les accès de l'école règle « qui voit quoi ».")
    wanted = dict(vp.TEMPLATES[body.template]) if body.template in vp.TEMPLATES else {}
    if body.template and not wanted:
        raise HTTPException(422, "Modèle inconnu.")
    wanted.update(body.levels or {})
    if not wanted:
        raise HTTPException(422, "Choisissez un modèle ou un niveau.")
    for audience, level in wanted.items():
        if audience not in vp.AUDIENCES or not isinstance(level, int) or not 0 <= level <= vp.MAX_LEVEL[audience]:
            raise HTTPException(422, f"Niveau impossible pour {vp.LABELS.get(audience, audience)}.")
    with _tx(services, actor) as conn:
        before = vp.chosen_levels(conn, actor.school_id)
        for audience, level in wanted.items():
            PostgresVisibilityDesk(conn).insert_school_visibility_policies({"s": str(actor.school_id), "a": audience, "l": level, "u": str(actor.user_id)})
        PostgresAuditRepository(conn).append(AuditRecord(action="SCHOOL_VISIBILITY_POLICY_CHANGED", entity_type="SchoolVisibilityPolicy",
            entity_id=actor.school_id, actor_user_id=actor.user_id, school_id=actor.school_id, source=actor.source, reason=body.template,
            old_data=before, new_data=wanted, correlation_id=uuid4()))
        return _out(conn, actor)


@router.get("/classes/mine")
def my_classes(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    """« Ma classe » (owner, 2026-12-12: « l'enseignant titulaire doit savoir : dans ma classe j'ai 49 élèves, filles, garçons,
    abandons »). The titular's own classes, counted with the SAME rules as « Effectifs ». No money here."""
    from edusync.adapters.postgres_effectifs import PostgresEffectifsRepository
    with _tx(services, actor) as conn:
        ids = vp.titular_classes(conn, actor.school_id, actor.membership_id)
        if not ids:
            return {"items": []}
        year = PostgresVisibilityDesk(conn).select_academic_years({"s": str(actor.school_id)})
        if year is None:
            return {"items": []}
        repo = PostgresEffectifsRepository(conn)
        rows = PostgresVisibilityDesk(conn).select_base({"sid": str(actor.school_id), "yid": str(year), "ids": ids}, repo=repo)
    return {"items": [{**dict(r), "class_id": str(r["class_id"])} for r in rows]}


@router.get("/finance/standing/classes")
def standing_classes(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    with _tx(services, actor) as conn:
        allowed = vp.standing_classes(conn, actor.school_id, actor.user_id, actor.membership_id)
        if not allowed:
            return {"items": []}
        rows = PostgresVisibilityDesk(conn).select_school_classes({"s": str(actor.school_id), "ids": list(allowed)})
    return {"items": [{"class_id": str(r["id"]), "label": r["label"], "section_label": r["section_label"], "level": allowed[str(r["id"])]} for r in rows]}


@router.get("/finance/standing")
def standing(class_id: UUID, column: str | None = Query(None, max_length=200), cumulative: bool = True, year_id: UUID | None = None,
             currency: str = Query("CDF", pattern="^(CDF|USD)$"), actor: ActorContext = Depends(require_school_actor),
             services: AppServices = Depends(get_services)):
    from edusync.adapters.postgres_finance_recovery import PostgresFinanceRecoveryRepository
    from edusync.modules.finance_recovery.domain.followup import class_followup, default_column, fee_groups
    with _tx(services, actor) as conn:
        level = vp.standing_classes(conn, actor.school_id, actor.user_id, actor.membership_id).get(str(class_id), 0)
        if level <= 0:
            raise HTTPException(403, "Votre école n'a pas ouvert la situation des paiements de cette classe pour vous.")
        repo = PostgresFinanceRecoveryRepository(conn)
        year = repo.year(actor.school_id, year_id)
        if not year:
            raise HTTPException(409, "Année scolaire introuvable")
        register = repo.class_register(actor.school_id, year["id"], class_id, currency)
    if not register:
        raise HTTPException(404, "Classe introuvable")
    col = column or default_column(register)
    fees = [{"key": g["key"], "label": g["label"], "periods": [{"key": p["key"], "label": p["label"]} for p in g["periods"]]} for g in fee_groups(register["columns"])]
    if not col:
        return {"class_label": register["class_label"], "level": level, "fees": fees, "data": None}
    try:
        data = vp.standing_view(class_followup(register, col, cumulative), level)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    return {"class_label": register["class_label"], "level": level, "fees": fees, "data": data}
