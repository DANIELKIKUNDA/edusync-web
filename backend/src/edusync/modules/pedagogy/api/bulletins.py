"""Official bulletins (V2 lot 4b, owner 2026-11-23): the real MINEDUC page of the class, filled — the school's archive,
from which the teacher copies the cardboard bulletins of the State at the end of the year.

GET /pedagogy/bulletins/availability?class_id          is the official model of this class available?
GET /pedagogy/bulletins/class.pdf?class_id[&student_id] one filled official page per pupil of the class (or one pupil)
Readers: the direction (pedagogy.grades.read, within its sections) and the titular of the class (results.class_data).
A column is printed once every period it adds up has marks in the class; a total only when every mark is there."""
from __future__ import annotations

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from edusync.adapters.documents import bulletin_pdf as bp
from edusync.adapters.postgres_bulletin_reader import PostgresBulletinReader
from edusync.bootstrap.dependencies import get_services, require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.modules.pedagogy.api.results import class_data
from edusync.modules.pedagogy.application.bulletins import BulletinQueries
from edusync.modules.pedagogy.domain import results as rs
from edusync.modules.school_modules.api.guard import require_pedagogy
from edusync.shared.application.context import ActorContext
from edusync.shared.application.errors import NotFound

router = APIRouter(tags=["Pédagogie (V2) — bulletins officiels"])


def _tx(services: AppServices, actor: ActorContext):
    return services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id)


def _reader(conn, actor: ActorContext) -> PostgresBulletinReader:
    return PostgresBulletinReader(conn, actor, date.today())


@router.get("/bulletins/availability")
def availability(class_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
                 _module: ActorContext = Depends(require_pedagogy)):
    with _tx(services, actor) as conn:
        data = class_data(conn, actor, class_id)
        ref = data["class"]["ref_class_code"]
        official = _reader(conn, actor).official(ref)
    lay = bp.layout_for(ref) if ref else None
    supported = bool(lay and lay["family"] in bp.FAMILIES)
    # lot 4c: the class follows a new model of the State (applied by the direction) → the course table is rebuilt
    how = bp.plan(lay, ref, data["lines"], official) if supported else "IMPOSSIBLE"
    rebuilt = bool(supported and how != "AS_IS")
    ready = supported and how != "IMPOSSIBLE"
    missing = [l.label for l in data["lines"] if lay and l.course_code not in lay["courses"].get(ref, [])]
    changed = [f"{l.label} : {l.maxima['P1']} au lieu de {official[l.course_code][0][0]}" for l in data["lines"]
               if l.course_code in official and [l.maxima[k] for k in rs.SIMPLE] != official[l.course_code][0]]
    message = None
    if not lay:
        message = "Le bulletin officiel de cette classe n’est pas encore disponible."
    elif not supported:
        message = "Le bulletin officiel de cette classe arrive bientôt."
    elif rebuilt and not ready:
        message = "Le nouveau modèle de l’État pour cette classe ne peut pas encore être imprimé : sa page officielle doit d’abord être mesurée."
    return {"class_id": str(class_id), "ref_class_code": ref, "official_model": bool(lay), "ready": ready, "rebuilt": rebuilt,
            "source": {"file": lay["file"], "page": lay["page"]} if lay else None,
            "courses_not_on_official_page": missing, "maxima_changed": changed, "message": message}


@router.get("/bulletins/class.pdf")
def class_bulletins(class_id: UUID, student_id: UUID | None = Query(default=None), actor: ActorContext = Depends(require_school_actor),
                    services: AppServices = Depends(get_services), _module: ActorContext = Depends(require_pedagogy)):
    try:
        with _tx(services, actor) as conn:
            sheet = class_data(conn, actor, class_id)
            found = BulletinQueries(_reader(conn, actor)).file(sheet, student_id=str(student_id) if student_id else None)
        pdf = bp.bulletins_pdf(found.ref_class, found.lines, found.school, found.pupils, found.year_label, found.official)
    except NotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    except bp.BulletinError as exc:
        raise HTTPException(409, str(exc)) from exc
    name = f"bulletins-{found.class_label}" + (f"-{found.pupils[0].name}" if student_id else "")
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{ascii_name(name)}.pdf"'})


def ascii_name(text_: str) -> str:
    """HTTP headers are latin-1: « É », « ’ »… would break the download — the file name keeps letters, digits and dashes."""
    import re
    import unicodedata
    plain = unicodedata.normalize("NFKD", text_).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "-", plain).strip("-")[:120] or "bulletins"
