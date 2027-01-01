"""Étape 3, partie 3 (owner, 11/12/2026: option A validated) — the Pédagogie documents printed WITHOUT network.

While the network is there, the phone keeps a ready copy of the documents of its classes; offline it prints that copy,
which says when it was made. One address for every document, built by the SAME functions and checked with the SAME rights
as the normal printing (identical to the pixel):
  kind=bulletins     the official bulletins of the class          (class_id)
  kind=proclamation  the proclamation list of a column              (class_id, column)
  kind=e13           the fiche E13 of a 4e                          (class_id)
  kind=points        the fiche des points of a course and period    (class_id, course_code, period, with_marks)
  kind=palmares      the palmarès of a section (robot de tous les rôles, 01/01/2027)   (section_code, column)
  kind=best          the best pupils of a section                                        (section_code, column)
The answer is JSON ({data: base64, filename, made_at}) so the device keeps it like any other read
(platform/offline_session.ts); a refusal of the underlying document is returned as is.
"""
from __future__ import annotations

import base64
import re
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query

from edusync.bootstrap.dependencies import get_services, require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.modules.school_modules.api.guard import require_pedagogy
from edusync.shared.application.context import ActorContext

router = APIRouter(tags=["Pédagogie (V2) — documents hors ligne"])


@router.get("/documents/offline-copy")
def offline_copy(kind: str = Query(pattern="^(bulletins|proclamation|e13|points|palmares|best)$"), class_id: UUID | None = Query(default=None),
                 section_code: str | None = Query(default=None, max_length=32),
                 column: str = Query(default="P1", max_length=8), course_code: str | None = Query(default=None, max_length=96),
                 period: str | None = Query(default=None, max_length=4), with_marks: bool = True,
                 actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
                 _module: ActorContext = Depends(require_pedagogy)):
    if kind in ("palmares", "best"):
        if not section_code:
            raise HTTPException(422, "La section du palmarès manque.")
        from edusync.modules.pedagogy.api import honours
        response = (honours.palmares if kind == "palmares" else honours.best)(section_code=section_code, column=column, actor=actor, services=services)
    elif class_id is None:
        raise HTTPException(422, "La classe du document manque.")
    elif kind == "bulletins":
        from edusync.modules.pedagogy.api.bulletins import class_bulletins
        response = class_bulletins(class_id=class_id, student_id=None, actor=actor, services=services, _module=_module)
    elif kind == "proclamation":
        from edusync.modules.pedagogy.api.proclamations import class_proclamation
        response = class_proclamation(class_id=class_id, column=column, actor=actor, services=services, _module=_module)
    elif kind == "e13":
        from edusync.modules.pedagogy.api.e13 import e13_sheet
        response = e13_sheet(class_id=class_id, actor=actor, services=services, _module=_module)
    else:
        if not course_code:
            raise HTTPException(422, "Le cours de la fiche des points manque.")
        from edusync.modules.pedagogy.api.grades import sheet_pdf
        response = sheet_pdf(class_id=class_id, course_code=course_code, period=period, with_marks=with_marks,
                             actor=actor, services=services, _module=_module)
    body = bytes(response.body)
    disposition = response.headers.get("content-disposition", "")
    match = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)"?', disposition)
    return {"kind": kind, "data": base64.b64encode(body).decode("ascii"), "filename": match.group(1) if match else f"{kind}.pdf",
            "made_at": datetime.now(timezone.utc).isoformat()}
