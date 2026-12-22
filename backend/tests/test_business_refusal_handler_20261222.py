"""A refusal from the domain or a use case that a route does not translate itself is still the business answer."""
from fastapi import APIRouter
from fastapi.testclient import TestClient

from edusync.shared.application.errors import NotFound, Refused
from edusync.shared.domain.errors import RuleViolation


def _client():
    from edusync.bootstrap.app import create_app
    app = create_app()
    r = APIRouter()

    @r.get("/__t/rule")
    def rule():
        raise RuleViolation("Stock insuffisant")

    @r.get("/__t/invalid")
    def invalid():
        raise Refused("Justification requise pour chaque écart", 422)

    @r.get("/__t/missing")
    def missing():
        raise NotFound("Article introuvable")

    app.include_router(r)
    return TestClient(app, raise_server_exceptions=False)


def test_refusals_become_their_status_never_a_500():
    c = _client()
    assert (c.get("/__t/rule").status_code, c.get("/__t/rule").json()["detail"]) == (409, "Stock insuffisant")
    assert c.get("/__t/invalid").status_code == 422
    assert (c.get("/__t/missing").status_code, c.get("/__t/missing").json()["detail"]) == (404, "Article introuvable")
