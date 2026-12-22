"""Backend role-baseline invariants for secondary leadership.

These tests intentionally do not grant new privileges to the two roles.
"""
from pathlib import Path
import re
from _adapter_calls import with_called_methods

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = (ROOT / "migrations/0009_secondary_leadership_roles.sql").read_text(encoding="utf-8")
SCHOOLING = (ROOT / "src/edusync/modules/schooling/api/router.py").read_text(encoding="utf-8")
EFFECTIFS = (ROOT / "src/edusync/modules/effectifs/api/router.py").read_text(encoding="utf-8")


def _grants(role):
    return set(re.findall(r"\('"+role+r"',\s*'([^']+)'\)", MIGRATION))


def test_secondary_leadership_does_not_inherit_finance_mutations():
    for role in ("DIRECTEUR_ETUDES", "DIRECTEUR_DISCIPLINE"):
        grants = _grants(role)
        assert grants
        assert not any(x.startswith("finance.") for x in grants)
        assert not any(x.startswith("personnel.") and not x.endswith(".read") for x in grants)


def test_directors_have_different_communications_baselines():
    studies = _grants("DIRECTEUR_ETUDES")
    discipline = _grants("DIRECTEUR_DISCIPLINE")
    assert "communications.sms.bulk_send" not in studies
    assert "communications.sms.bulk_send" in discipline
    assert "students.identity.update" not in studies
    assert "students.identity.update" in discipline


def test_secondary_scope_is_enforced_by_database_trigger():
    assert "validate_secondary_standard_role_scope" in MIGRATION
    assert "NEW.scope_type <> 'SECTION'" in MIGRATION
    assert "SECONDAIRE" in MIGRATION
    assert "BEFORE INSERT OR UPDATE ON rbac_assignment_scopes" in MIGRATION


def test_student_read_routes_use_capability_scopes():
    assert "_need(actor,'students.read');scopes=_scopes(actor,'students.read')" in SCHOOLING
    assert "list_students(actor.school_id,scopes=scopes" in SCHOOLING
    assert "get_student(actor.school_id,student_id,scopes=scopes)" in SCHOOLING


def test_headcounts_queries_use_capability_scopes():
    assert '_need(actor,"headcounts.read");scopes=_scopes(actor,"headcounts.read")' in EFFECTIFS
    assert "repo.overview(actor.school_id,y[\"id\"],scopes=scopes" in EFFECTIFS
    assert "cap,_,_=_group_meta(group_by);_need(actor,cap);scopes=_scopes(actor,cap)" in EFFECTIFS
    assert "repo.counts(actor.school_id,y[\"id\"],scopes=scopes" in EFFECTIFS


COMMUNICATIONS = (ROOT / "src/edusync/modules/communications/api/router.py").read_text(encoding="utf-8")


def test_secondary_communication_authorization_is_audience_specific():
    assert "cap = AUDIENCE_CAPS[b.audience_type.upper()]" in COMMUNICATIONS
    assert "need(actor, cap)" in COMMUNICATIONS
    assert "'communications.sms.send' if b.audience_type.upper() == 'INDIVIDUAL' else 'communications.sms.bulk_send'" in COMMUNICATIONS


def test_secondary_communication_preview_and_send_resolve_scoped_audience():
    assert COMMUNICATIONS.count("resolve_audience(c, actor, actor.school_id, b.audience_type, b.audience_ref, cap)") >= 2
    assert "if b.confirm_fingerprint != figures['fingerprint']" in COMMUNICATIONS
    assert "if not figures['sufficient']" in COMMUNICATIONS
    assert "idempotency_key=b.idempotency_key" in COMMUNICATIONS


def test_discipline_identity_update_cannot_smuggle_profile_changes():
    patch = SCHOOLING.split("@router.patch('/students/{student_id}')", 1)[1].split("\n@router.", 1)[0]
    assert "capability='students.identity.update'" in patch
    assert "Séparez la correction d’identité des modifications du profil élève" in patch
    assert "('gender','birth_date','birth_place','nationality','address','previous_school','photo_url','notes')" in patch
    assert "repo.get_student(actor.school_id,student_id,scopes=scopes)" in patch


def test_parent_audience_filters_section_before_deduplication():
    from uuid import uuid4
    import pytest
    from edusync.modules.communications.application.messaging import resolve_audience

    parent = uuid4()

    class Result:
        def __init__(self, rows):
            self.rows = rows
        def mappings(self):
            return self
        def all(self):
            return self.rows

    class Connection:
        """Grouped rows, as the real query returns them (one row per guardian with all matched sections)."""
        def __init__(self, sections):
            self.sections = sections
        def execute(self, query, params):
            if "FROM school_sections WHERE" in str(query):
                return Result([{"section_code": "SECONDAIRE"}])
            return Result([{"id": parent, "full_name": "Parent", "phone": "+243900000001", "email": None,
                            "section_code": min(self.sections), "section_codes": self.sections}])

    class Actor:
        is_platform_admin = False
        def scopes_for(self, cap):
            return (("SECTION", "SECONDAIRE"),)
        def scope_allows(self, cap, scope_type, value):
            return scope_type == "SECTION" and value == "SECONDAIRE"

    # whole school reaching a primary child too: refused as a whole
    with pytest.raises(PermissionError):
        resolve_audience(Connection(["PRIMAIRE", "SECONDAIRE"]), Actor(), uuid4(), "SCHOOL", None, "communications.send.all_parents")
    # secondary section audience: only the secondary child matches -> the shared parent once
    recipients = resolve_audience(Connection(["SECONDAIRE"]), Actor(), uuid4(), "SECTION", uuid4(), "communications.send.section")
    assert [r.ref for r in recipients] == [parent]

def test_parent_audience_does_not_expose_other_section():
    from uuid import uuid4
    from edusync.modules.communications.application.messaging import resolve_audience

    import pytest

    class Result:
        def __init__(self, target):
            self.target = target
        def mappings(self):
            return self
        def all(self):
            if self.target is not None:          # section lookup of the targeted audience (2026-10-30 explicit check)
                return [{"section_code": self.target}]
            return [{"id": uuid4(), "full_name": "Primary parent", "phone": None, "email": None, "section_code": "PRIMAIRE"}]

    class Connection:
        def __init__(self, target_section):
            self.target_section = target_section
        def execute(self, query, params):
            return Result(self.target_section if "FROM school_sections WHERE" in str(query) else None)

    class Actor:
        is_platform_admin = False
        def scopes_for(self, cap):
            return (("SECTION", "SECONDAIRE"),)
        def scope_allows(self, cap, scope_type, value):
            return value == "SECONDAIRE"

    # a target outside the sender's sections is now refused explicitly (no silent empty audience)
    with pytest.raises(PermissionError):
        resolve_audience(Connection("PRIMAIRE"), Actor(), uuid4(), "SECTION", uuid4(), "communications.send.section")
    # a target inside whose matched guardian belongs to another section: refused as a whole (no partial list)
    with pytest.raises(PermissionError):
        resolve_audience(Connection("SECONDAIRE"), Actor(), uuid4(), "SECTION", uuid4(), "communications.send.section")


def test_parent_audience_uses_tenant_classes_and_active_guardians():
    messaging = (ROOT / "src/edusync/modules/communications/application/messaging.py").read_text(encoding="utf-8")
    assert "c.id=e.class_id AND c.school_id=e.school_id" in with_called_methods(messaging)
    assert "fg.school_id=s.school_id AND fg.is_primary AND fg.active" in with_called_methods(messaging)
    assert "array_agg(DISTINCT sec.code) AS section_codes" in with_called_methods(messaging) and "GROUP BY g.id" in with_called_methods(messaging)
    assert "if not all(_scope_ok(actor, cap, section) for section in sections):" in messaging


def test_parent_audience_joins_academic_year_section_and_guardian_with_tenant():
    messaging = (ROOT / "src/edusync/modules/communications/application/messaging.py").read_text(encoding="utf-8")
    assert "y.id=e.academic_year_id AND y.school_id=e.school_id" in with_called_methods(messaging)
    assert "sec.id=c.section_id AND sec.school_id=c.school_id" in with_called_methods(messaging)
    assert "g.id=fg.guardian_id AND g.school_id=fg.school_id" in with_called_methods(messaging)


def test_communications_preview_rejects_in_app_only_draft():
    from fastapi import HTTPException
    from edusync.modules.communications.api.router import Draft, preview
    draft = Draft(audience_type="INDIVIDUAL", channel="IN_APP",
                  body="Message", idempotency_key="preview-123456")
    try:
        preview(draft, actor=object(), services=object())
    except HTTPException as exc:
        assert exc.status_code == 422
        assert "canal" in str(exc.detail)
    else:
        raise AssertionError("A preview without an external channel must be rejected")


def test_director_studies_cannot_send_bulk_sms_without_capability():
    from fastapi import HTTPException
    from edusync.modules.communications.api.router import Draft, _authorize

    class Actor:
        def require(self, capability):
            if capability not in {"communications.compose", "communications.send.class",
                                  "communications.sms.send"}:
                raise PermissionError(capability)

    draft = Draft(audience_type="CLASS", channel="SMS",
                  body="Réunion", idempotency_key="studies-123456")
    try:
        _authorize(Actor(), draft, ["SMS"])
    except HTTPException as exc:
        assert exc.status_code == 403
    else:
        raise AssertionError("Bulk SMS must require communications.sms.bulk_send")


def test_director_discipline_bulk_sms_capability_allows_class_audience():
    from edusync.modules.communications.api.router import Draft, _authorize

    class Actor:
        def require(self, capability):
            assert capability in {"communications.compose", "communications.send.class",
                                  "communications.sms.bulk_send"}

    draft = Draft(audience_type="CLASS", channel="SMS",
                  body="Réunion", idempotency_key="discipline-123456")
    assert _authorize(Actor(), draft, ["SMS"]) == "communications.send.class"


PERSONNEL = (ROOT / "src/edusync/modules/personnel/api/router.py").read_text(encoding="utf-8")


def test_directors_staff_directory_and_profile_use_read_scopes():
    assert "_need(actor,'personnel.read');scopes=_scopes(actor,'personnel.read')" in PERSONNEL
    assert "repo.list_staff(actor.school_id,query=q,status=status,category=category,scopes=scopes" in PERSONNEL
    assert "repo.count_staff(actor.school_id,query=q,status=status,category=category,scopes=scopes)" in PERSONNEL
    assert "get_staff(actor.school_id,staff_id,scopes=scopes)" in PERSONNEL


def test_directors_staff_assignments_and_summary_use_independent_scopes():
    assert "_need(actor,'personnel.assignments.read');scopes=_scopes(actor,'personnel.assignments.read')" in PERSONNEL
    assert "list_assignments(actor.school_id,staff_id,scopes=scopes" in PERSONNEL
    assert "_need(actor,'personnel.summary.read');scopes=_scopes(actor,'personnel.summary.read')" in PERSONNEL
    assert "summary(actor.school_id,scopes=scopes)" in PERSONNEL


def test_directors_cannot_see_staff_account_links_without_separate_permission():
    assert "if 'personnel.access_link.read' not in actor.permissions: item['access_links']=[]" in PERSONNEL
    for role in ("DIRECTEUR_ETUDES", "DIRECTEUR_DISCIPLINE"):
        assert "personnel.access_link.read" not in _grants(role)


def test_staff_assignment_scope_options_are_filtered_by_capability():
    endpoint = PERSONNEL.split("def scope_options(", 1)[1].split("\n@router.", 1)[0]
    # merged with PR #27: options come from the grants of the capability used to assign, never a broad read grant
    assert "'personnel.assignments.add', 'personnel.create'," in endpoint
    assert "destinations(_places(conn,actor),tuple(grants))" in endpoint          # filtered by the rule the write uses (tested there)


def test_staff_scope_options_joins_belong_to_same_school():
    endpoint = (ROOT / "src/edusync/adapters/postgres_staff_places.py").read_text(encoding="utf-8")
    assert "s.id=c.section_id AND s.school_id=c.school_id" in endpoint
    assert "y.id=c.academic_year_id AND y.school_id=c.school_id" in endpoint


def test_communication_delivery_history_joins_tenant_message_and_recipient():
    endpoint = COMMUNICATIONS.split("def deliveries(", 1)[1].split("\n@router.", 1)[0]
    assert "m.id=d.message_id AND m.school_id=d.school_id" in with_called_methods(endpoint)
    assert "r.id=d.recipient_id AND r.school_id=d.school_id AND r.message_id=d.message_id" in with_called_methods(endpoint)
    assert "WHERE d.message_id=:m AND d.school_id=:s" in with_called_methods(endpoint)


DOCUMENTS = (ROOT / "src/edusync/modules/documents/api/router.py").read_text(encoding="utf-8")
DOCUMENT_SHELF = (ROOT / "src/edusync/adapters/postgres_documents.py").read_text(encoding="utf-8")
AUDIT = (ROOT / "src/edusync/modules/audit/api/router.py").read_text(encoding="utf-8")
NOTIFICATIONS = (ROOT / "src/edusync/modules/notifications/api/router.py").read_text(encoding="utf-8")


def test_current_documents_history_joins_generations_in_same_tenant():
    assert "g.id=c.latest_generation_id AND g.school_id=c.school_id" in DOCUMENT_SHELF
    assert "g.required_capability=ANY(CAST(:caps AS text[]))" in DOCUMENT_SHELF
    assert "object_store.school_wide_capabilities(actor)" in DOCUMENTS


def test_notifications_are_scoped_to_actor_and_school():
    assert "WHERE school_id=:sid AND user_id=:uid" in with_called_methods(NOTIFICATIONS)
    assert "WHERE id=:id AND school_id=:sid AND user_id=:uid" in with_called_methods(NOTIFICATIONS)


def test_audit_entity_history_has_school_and_capability_guard():
    assert "need(actor,'audit.entity.history.read')" in AUDIT
    assert "WHERE e.school_id=:sid AND e.entity_type=:et AND e.entity_id=:eid" in with_called_methods(AUDIT)
    # domain and section scope are checked before old/new values are read (certification 2026-10-30)
    queries = (ROOT / "src/edusync/modules/audit/application/queries.py").read_text(encoding="utf-8")
    history = queries[queries.index("def entity_history("):]
    assert "queries.entity_history(" in AUDIT
    assert history.index("if not entity_visible(conn, actor, entity_type, entity_id):") < history.index("select_audit_events(")


def test_communication_history_aggregates_deliveries_in_same_school():
    endpoint = COMMUNICATIONS.split("def history(", 1)[1].split("\n@router.", 1)[0]
    assert "d.message_id=m.id AND d.school_id=m.school_id" in with_called_methods(endpoint)
    assert "WHERE m.school_id=:sid" in with_called_methods(endpoint)
