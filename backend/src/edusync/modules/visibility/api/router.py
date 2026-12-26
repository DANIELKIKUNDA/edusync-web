"""« Qui voit quoi dans mon école » (owner, 2026-12-12) — the school's policy and the « in order » view it opens.

GET  /settings/visibility-policy        the level of each public (chosen or not), the ready models
PUT  /settings/visibility-policy        a model, or one level per public (the person who manages the rights of the school)
GET  /finance/standing/classes          the classes the person may follow, with the level the school opened to him
GET  /finance/standing?class_id=…       who is in order in that class for a fee and a month, cut to that level
"""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from edusync.adapters.postgres_finance_recovery import PostgresFinanceRecoveryRepository
from edusync.adapters.postgres_repositories import PostgresAuditRepository
from edusync.adapters.postgres_visibility import PostgresClassReader, PostgresPolicyStore, personal_access
from edusync.adapters.postgres_visibility_read_model import PostgresVisibilityReadModel
from edusync.bootstrap.dependencies import get_services, require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.modules.visibility.application.commands import ChangePolicyHandler
from edusync.modules.visibility.application.queries import MANAGE, MyClassesQueries, PolicyQueries, StandingQueries
from edusync.modules.visibility.domain.policy import wanted_levels
from edusync.shared.application.context import ActorContext
from edusync.shared.application.errors import NotFound, Refused
from edusync.shared.domain.errors import RuleViolation

router = APIRouter(tags=["Qui voit quoi dans mon école"])
_ONLY_MANAGER = "Seule la personne qui gère les accès de l'école règle « qui voit quoi »."


def _tx(services: AppServices, actor: ActorContext):
    return services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id)


def _standing(conn) -> StandingQueries:
    return StandingQueries(personal_access(conn), PostgresClassReader(conn), PostgresFinanceRecoveryRepository(conn))


def _http(e: Exception) -> HTTPException:
    return HTTPException(404 if isinstance(e, NotFound) else e.status, str(e))


@router.get("/settings/visibility-policy")
def get_policy(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    if MANAGE not in actor.permissions:
        raise HTTPException(403, _ONLY_MANAGER)
    with _tx(services, actor) as conn:
        return PolicyQueries(PostgresVisibilityReadModel(conn)).view(actor)


class PolicyIn(BaseModel):
    template: str | None = None
    levels: dict[str, int] | None = None


@router.put("/settings/visibility-policy")
def put_policy(body: PolicyIn, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    if MANAGE not in actor.permissions:
        raise HTTPException(403, _ONLY_MANAGER)
    try:
        wanted = wanted_levels(body.template, body.levels)
    except RuleViolation as e:
        raise _http(e) from e
    with _tx(services, actor) as conn:
        ChangePolicyHandler(PostgresPolicyStore(conn), PostgresAuditRepository(conn), actor).change(wanted, template=body.template)
        return PolicyQueries(PostgresVisibilityReadModel(conn)).view(actor)


@router.get("/classes/mine")
def my_classes(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    """« Ma classe » (owner, 2026-12-12: « l'enseignant titulaire doit savoir : dans ma classe j'ai 49 élèves, filles, garçons,
    abandons »). The titular's own classes, counted with the SAME rules as « Effectifs ». No money here."""
    with _tx(services, actor) as conn:
        return {"items": MyClassesQueries(PostgresVisibilityReadModel(conn), PostgresClassReader(conn)).mine(actor)}


@router.get("/finance/standing/classes")
def standing_classes(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    with _tx(services, actor) as conn:
        return {"items": _standing(conn).followed_classes(actor)}


@router.get("/finance/standing")
def standing(class_id: UUID, column: str | None = Query(None, max_length=200), cumulative: bool = True, year_id: UUID | None = None,
             currency: str = Query("CDF", pattern="^(CDF|USD)$"), actor: ActorContext = Depends(require_school_actor),
             services: AppServices = Depends(get_services)):
    try:
        with _tx(services, actor) as conn:
            return _standing(conn).of_class(actor, class_id=class_id, column=column, cumulative=cumulative, year_id=year_id, currency=currency)
    except (NotFound, Refused) as e:
        raise _http(e) from e
