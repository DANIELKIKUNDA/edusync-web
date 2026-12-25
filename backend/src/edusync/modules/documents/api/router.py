from __future__ import annotations
from base64 import b64encode
from io import BytesIO
from hashlib import sha256
from fastapi import APIRouter,Depends,HTTPException,Query,Request
from fastapi.responses import Response,StreamingResponse
from edusync.adapters.document_archive import validate_logo
from edusync.modules.documents.application.links import sign_link, verify_link
from edusync.modules.documents.domain.files import FORMATS, logo_key, safe_file_name, school_wide_capabilities
from edusync.shared.infrastructure.object_storage import ObjectStorageError
from edusync.bootstrap.dependencies import require_school_actor,get_services
from edusync.bootstrap.services import AppServices
from edusync.adapters.postgres_documents import PostgresDocumentShelf
from uuid import UUID
from edusync.shared.application.context import ActorContext
from edusync.modules.documents.domain.catalog import CATALOG, visible_catalog
from edusync.modules.documents.application.templates import student_import_template_xlsx

router=APIRouter(tags=["documents"])
def _need(actor,cap):
    try: actor.require(cap)
    except PermissionError as exc: raise HTTPException(status_code=403,detail=str(exc)) from exc

@router.get("/catalog")
def catalog(actor:ActorContext=Depends(require_school_actor)):
    items=visible_catalog(actor.permissions)
    # Folders of the generated documents (owner, 2026-11-08): every archived document goes to the folder named after its
    # catalog family, even when the reader cannot PRODUCE that document himself (a promoteur reads the pupils' directory
    # archived by the secretariat) — names and folders only, no content, no right granted.
    families=[{"code":d.code,"label":d.label,"module":d.module,"archive_codes":list(d.archive_codes)} for d in CATALOG]
    return {"items":items,"families":families,"canonical_count":16,"visible_count":len(items),"doctrine":"COPIER_COMPARER_CERTIFIER_ENRICHIR"}

@router.get("/student-import-template.xlsx")
def student_import_template(academic_year_id:UUID|None=Query(None),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    data = _student_template(actor, services, academic_year_id)
    return StreamingResponse(BytesIO(data), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": 'attachment; filename="modele_import_eleves_edusync.xlsx"'})


@router.get("/student-import-template/offline-copy")
def student_template_copy(academic_year_id: UUID | None = None, actor: ActorContext = Depends(require_school_actor),
                          services: AppServices = Depends(get_services)):
    data = _student_template(actor, services, academic_year_id)
    return {"data": b64encode(data).decode("ascii")}


def _student_template(actor: ActorContext, services: AppServices, academic_year_id: UUID | None) -> bytes:
    _need(actor,"documents.student_import_template.export")
    # Exporting a class template is a data read: never enumerate classes
    # outside the export capability's explicit SECTION/CLASS grants.
    scopes = actor.scopes_for("documents.student_import_template.export")
    schoolwide = any(t == "SCHOOL" for t, _ in scopes)
    sections = sorted({str(v).upper() for t, v in scopes if t == "SECTION" and v})
    class_codes = sorted({str(v).upper() for t, v in scopes if t == "CLASS" and v})
    if not schoolwide and not sections and not class_codes:
        raise HTTPException(403, "Aucune classe autorisée pour cet export")
    classes=[]
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        if academic_year_id:
            classes=PostgresDocumentShelf(conn).template_classes(actor.school_id, academic_year_id, schoolwide=schoolwide, sections=sections, class_codes=class_codes)
    return student_import_template_xlsx(school_name="EduSync École", classes=classes)


# --- Object storage: logo, archive, signed links (local closure 2026-10) -----------------------------
_UNAVAILABLE = "Le stockage des documents est momentanément indisponible. Vos données ne sont pas affectées."


def _storage(services: AppServices):
    if services.object_storage is None:
        raise HTTPException(503, _UNAVAILABLE)
    return services.object_storage


@router.get("/storage/status")
def storage_status(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    return {"available": services.object_storage is not None}


@router.put("/branding/logo")
async def upload_logo(request: Request, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    _need(actor, "settings.documents.manage")
    data = await request.body()
    try:
        content_type, ext = validate_logo(data)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    digest = sha256(data).hexdigest()
    key = logo_key(actor.school_id, digest, ext)
    storage = _storage(services)
    try:
        storage.put(key, data, content_type=content_type, metadata={"school-id": str(actor.school_id), "purpose": "school-logo"})
    except ObjectStorageError as exc:
        raise HTTPException(503, _UNAVAILABLE) from exc
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as conn:
        shelf = PostgresDocumentShelf(conn)
        old = shelf.locked_logo(actor.school_id)
        shelf.save_logo(school_id=actor.school_id, key=key, content_type=content_type, digest=digest, size=len(data), user_id=actor.user_id)
        from edusync.adapters.postgres_repositories import PostgresAuditRepository
        from edusync.modules.audit.domain.audit import AuditRecord
        PostgresAuditRepository(conn).append(AuditRecord(action="SCHOOL_LOGO_UPDATED", entity_type="SchoolBranding", entity_id=actor.school_id,
            actor_user_id=actor.user_id, membership_id=actor.membership_id, school_id=actor.school_id, source=actor.source,
            old_data={"sha256": old["logo_sha256"]} if old else None, new_data={"sha256": digest, "bytes": len(data), "content_type": content_type},
            reason=None, correlation_id=actor.correlation_id, idempotency_key=actor.idempotency_key))
    return {"status": "saved", "content_type": content_type, "byte_size": len(data), "sha256": digest}


@router.get("/branding/logo")
def school_logo(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as conn:
        row = PostgresDocumentShelf(conn).logo(actor.school_id)
    if not row:
        raise HTTPException(404, "Aucun logo enregistré")
    if not str(row["logo_object_key"]).startswith(f"schools/{actor.school_id}/branding/"):
        raise HTTPException(404, "Aucun logo enregistré")
    try:
        data = _storage(services).get(row["logo_object_key"])
    except ObjectStorageError as exc:
        raise HTTPException(503, _UNAVAILABLE) from exc
    return Response(content=data, media_type=row["logo_content_type"], headers={"Cache-Control": "private, max-age=300", "ETag": f'"{row["logo_sha256"]}"', "X-Content-Type-Options": "nosniff"})


@router.get("/history")
def document_history(offset: int = Query(0, ge=0, le=100_000), limit: int = Query(50, ge=1, le=200),
                     scope: str = Query("school", pattern="^(mine|school)$"),
                     actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    _need(actor, "documents.history.read")
    # Archived generations have no persisted section provenance. Do not
    # expose even the creator's archive to a section-only actor: ownership
    # does not prove that its contents belong to the currently granted scope.
    if not any(t == "SCHOOL" for t, _ in actor.scopes_for("documents.history.read")):
        # Fail closed WITHOUT breaking the screen: no archive is listed, and the reason is stated (PR #27; provenance
        # persistence is the open item of the section isolation handoff).
        return {"items": [], "has_more": False, "offset": offset, "limit": limit, "storage_available": True,
                "restricted": "Historique documentaire sans provenance de section vérifiable : les archives de l’école "
                              "ne sont consultables qu’avec un périmètre école. Vos exports restent téléchargeables à leur création."}
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as conn:
        shelf = PostgresDocumentShelf(conn)
        if scope == "mine":
            rows = shelf.history_mine(actor.school_id, actor.user_id, limit=limit + 1, offset=offset)
        else:
            rows = shelf.history_school(actor.school_id, actor.user_id, school_wide_capabilities(actor), limit=limit + 1, offset=offset)
    items = [dict(r) for r in rows[:limit]]
    return {"items": items, "offset": offset, "limit": limit, "has_more": len(rows) > limit, "storage_available": services.object_storage is not None}


@router.post("/history/{generation_id}/link")
def document_link(generation_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    _need(actor, "documents.open")
    if not any(t == "SCHOOL" for t, _ in actor.scopes_for("documents.open")):
        raise HTTPException(403, "Document sans provenance de section vérifiable")
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as conn:
        found = PostgresDocumentShelf(conn).can_open(actor.school_id, generation_id, actor.user_id, school_wide_capabilities(actor))
    if not found:
        raise HTTPException(404, "Document introuvable")
    token, exp = sign_link(services.settings, document_id=str(generation_id), school_id=str(actor.school_id), user_id=str(actor.user_id))
    return {"url": f"/api/v1/documents/open?token={token}", "expires_at": exp}


@router.get("/open")
def open_signed_document(token: str = Query(..., min_length=20, max_length=600), services: AppServices = Depends(get_services)):
    """Short-lived signed link (new tab / print). Re-checks membership and tenant ownership before streaming."""
    try:
        claim = verify_link(services.settings, token)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    with services.tenant_db.tenant_transaction(school_id=UUID(claim["school_id"]), user_id=UUID(claim["user_id"])) as conn:
        # the account must still be active too (certification 2026-10-30: a disabled account closes its links at once)
        shelf = PostgresDocumentShelf(conn)
        member = shelf.link_member(claim["school_id"], claim["user_id"])
        doc = shelf.generated(claim["school_id"], claim["document_id"])
        # Signed URLs cannot outlive membership or permission revocation.
        # Re-evaluate effective RBAC inside the same tenant transaction.
        if not member or not doc:
            raise HTTPException(403, "Lien invalide")
        from edusync.adapters.postgres_repositories import PostgresMembershipRepository
        from edusync.adapters.postgres_authorization import PostgresAuthorizationRepository
        membership = shelf.active_membership(claim["school_id"], claim["user_id"])
        if not membership:
            raise HTTPException(403, "Lien invalide")
        from edusync.modules.visibility.application.access import narrow as _visibility_narrow
        permissions, grants = _visibility_narrow(conn, UUID(claim["school_id"]), UUID(claim["user_id"]),
            PostgresMembershipRepository(conn).permissions(membership),
            PostgresAuthorizationRepository(conn).effective_capability_grants(UUID(claim["user_id"]), UUID(claim["school_id"])))
        current_actor = ActorContext(user_id=UUID(claim["user_id"]), school_id=UUID(claim["school_id"]),
                                     membership_id=membership, permissions=permissions, capability_scopes=grants)
        if "documents.open" not in permissions:
            raise HTTPException(403, "Droit de consultation révoqué")
        if not any(t == "SCHOOL" for t, _ in current_actor.scopes_for("documents.open")):
            raise HTTPException(403, "Document sans provenance de section vérifiable")
        if str(doc["generated_by"]) != claim["user_id"] and doc["required_capability"] not in school_wide_capabilities(current_actor):
            raise HTTPException(403, "Droit de consultation révoqué")
    if not str(doc["object_key"]).startswith(f"schools/{claim['school_id']}/"):
        raise HTTPException(403, "Lien invalide")
    try:
        data = _storage(services).get(doc["object_key"])
    except ObjectStorageError as exc:
        raise HTTPException(503, _UNAVAILABLE) from exc
    name = safe_file_name(doc["file_name"] or "document")
    return Response(content=data, media_type=doc["content_type"] or FORMATS.get(doc["format"], "application/octet-stream"),
                    headers={"Content-Disposition": f'inline; filename="{name}"', "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
