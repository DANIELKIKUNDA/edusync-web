"""Proclamation and synthesis (V2 lot 4e, owner 2026-11-26: « pour la proclamation et synthèse tu peux lire attentivement
le père »). Parent project PROCL-TPL-01 / SYN-TPL-01: the class's « LISTE DE PROCLAMATION DES RÉSULTATS » of one column
(period, exam, semester or trimester, year) and the section's « SYNTHÈSE DES RÉSULTATS » built from the same results.

GET /pedagogy/proclamations/class.pdf?class_id&column        the class's list — the direction or the titular (class_data)
GET /pedagogy/proclamations/synthesis.pdf?section_code&column the section's synthesis — the direction of that section
Everything comes from domain.results (places, totals, percentages, statistics): the documents never compute."""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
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


@router.get("/proclamations/class.pdf")
def class_proclamation(class_id: UUID, column: str = Query(default="P1", max_length=8), actor: ActorContext = Depends(require_school_actor),
                       services: AppServices = Depends(get_services), _module: ActorContext = Depends(require_pedagogy)):
    from edusync.modules.access.api.router import _user_cards
    with _tx(services, actor) as conn:
        data = class_data(conn, actor, class_id)
        structure = data["class"]["structure"] or "SEMESTRIEL"
        column = _column(structure, column)
        titular = conn.execute(text(SQL_TITULAR), {"c": str(class_id)}).scalar_one_or_none()
        head = _letterhead(conn, actor)
    results = rs.class_results(data["lines"], structure, column, data["pupils"], data["marks"])
    titular_name = _user_cards(services, {str(titular)}).get(str(titular), {}).get("full_name", "") if titular else ""
    doc = pp.ClassProclamation(data["class"]["label"], data["class"]["section_label"], titular_name, results, rs.statistics(results))
    pdf = pp.proclamation_pdf(head, doc, pp.column_title(column, structure), data["year"]["label"])
    name = ascii_name(f"proclamation-{data['class']['label']}-{rs.LABELS[column]}")
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{name}.pdf"'})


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
