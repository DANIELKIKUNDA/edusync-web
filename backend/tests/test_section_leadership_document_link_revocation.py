"""Regression: signed document links must re-check live authorization.

These tests deliberately assert the server-side guard rather than treating the
signed token as an irrevocable grant.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROUTER = (ROOT / "src/edusync/modules/documents/api/router.py").read_text(encoding="utf-8")
SHELF = (ROOT / "src/edusync/adapters/postgres_documents.py").read_text(encoding="utf-8")


def test_document_link_revalidates_live_permissions():
    method = ROUTER.split("def open_signed_document(", 1)[1]
    assert '"documents.open" not in permissions' in method
    assert "PostgresMembershipRepository(conn).permissions" in method
    assert "effective_capability_grants(" in method
    assert 'doc["required_capability"] not in object_store.school_wide_capabilities(current_actor)' in method


def test_document_link_does_not_exempt_document_creator():
    method = ROUTER.split("def open_signed_document(", 1)[1]
    assert method.index('if "documents.open" not in permissions:') < method.index('if str(doc["generated_by"]) != claim["user_id"]')
    assert "with services.tenant_db.tenant_transaction" in method
    assert "if not member or not doc:" in method


def test_section_only_archive_is_denied_before_owner_history_lookup():
    method = ROUTER.split("def document_history(", 1)[1].split("@router.post", 1)[0]
    assert 'actor.scopes_for("documents.history.read")' in method
    assert method.index("Historique documentaire sans provenance") < method.index("if scope == \"mine\"")


def test_section_only_signed_link_is_denied_before_owner_lookup():
    method = ROUTER.split("def document_link(", 1)[1].split("@router.get", 1)[0]
    assert 'actor.scopes_for("documents.open")' in method
    assert method.index("Document sans provenance de section") < method.index("found = PostgresDocumentShelf")


def test_signed_link_requires_current_schoolwide_open_grant():
    method = ROUTER.split("def open_signed_document(", 1)[1]
    assert 'current_actor.scopes_for("documents.open")' in method
    assert method.index('current_actor.scopes_for("documents.open")') < method.index('if str(doc["generated_by"])')


def test_template_export_uses_explicit_class_and_section_scopes():
    code = ROUTER.split('def student_import_template(', 1)[1].split('# --- Object storage', 1)[0]
    assert 'documents.student_import_template.export' in code
    assert 'schoolwide=schoolwide, sections=sections, class_codes=class_codes' in code
    query = SHELF.split('def template_classes(', 1)[1].split('\n    def ', 1)[0]
    assert 'upper(ss.code) IN :sections' in query and 'upper(sc.code) IN :class_codes' in query
    assert 'Aucune classe autorisée' in code
