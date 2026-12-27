"""GET /settings/organisation — « Votre organisation »: a school always knows who follows it and what is seen of it."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from edusync.adapters.organisation_read_model import PostgresModulesInService, PostgresOwnOrganisation
from edusync.bootstrap.dependencies import get_services, require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.modules.organisations.application.queries import OwnOrganisationQueries
from edusync.shared.application.context import ActorContext

router = APIRouter(tags=["Votre organisation"])


@router.get("/organisation")
def own_organisation(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    actor.require("settings.school_identity.read")
    # The school's own connection for the organisation; the modules are commercial tables only the platform role reads.
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as conn, services.platform_db.platform_transaction() as platform:
        return OwnOrganisationQueries(PostgresOwnOrganisation(conn), PostgresModulesInService(platform)).view(actor.school_id)
