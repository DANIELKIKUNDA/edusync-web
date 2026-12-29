"""POST /api/v1/school-openings — anybody, without an account: a school asks to open its space.

Nothing is created here but the request itself; the answer never says whether an address or a school is known.
Limited per address (rate_limit.py); a hidden field that only a robot fills makes the request vanish politely.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field

from edusync.adapters.postgres_school_openings import ask_handler
from edusync.bootstrap.dependencies import get_services
from edusync.bootstrap.services import AppServices

router = APIRouter(tags=["Créer mon école"])


class OpeningIn(BaseModel):
    school_name: str = Field(max_length=200)
    province: str = Field(max_length=120)
    city: str = Field(max_length=200)
    person_name: str = Field(max_length=200)
    person_function: str | None = Field(None, max_length=200)
    phone: str = Field(max_length=40)
    email: str = Field(max_length=320)
    finance: bool
    pedagogy: bool
    parents: bool = False
    website: str = Field("", max_length=500)


@router.post("/school-openings", status_code=201)
def ask(body: OpeningIn, response: Response, services: AppServices = Depends(get_services)):
    response.headers["Cache-Control"] = "no-store"
    if body.website.strip():
        return {"reference": "DEM-000000"}
    with services.platform_db.platform_transaction() as conn:
        return {"reference": ask_handler(conn).ask(body.model_dump())}
