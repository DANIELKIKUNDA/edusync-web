"""Équipe plateforme (lot 2026-10): governance contracts. The live behaviour (RBAC over HTTP, same user_id, races,
last Manager under real concurrency, expiry, audit) is proven by tools/local/team_probe.py against a real database."""
from pathlib import Path

from edusync.modules.platform_team.api.router import GrantInput, MemberAdd, UserCreate

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "backend/src/edusync"
ROUTER = (SRC / "modules/platform_team/api/router.py").read_text(encoding="utf-8")
DEPS = (SRC / "bootstrap/dependencies.py").read_text(encoding="utf-8")
MIG = (ROOT / "backend/migrations/0080_platform_capability_grants.sql").read_text(encoding="utf-8")
TEAM = (ROOT / "frontend/src/platform/team.tsx").read_text(encoding="utf-8")
TEAM_API = (ROOT / "frontend/src/platform/team_api.ts").read_text(encoding="utf-8")


def test_effective_capabilities_are_a_deterministic_union_recomputed_each_request():
    body = DEPS[DEPS.index("def platform_permissions("):DEPS.index("def platform_account_suspended(")]
    assert "frozenset({code for role in roles for code in role.capability_codes} | set(grants))" in body
    assert "if not roles:\n        return frozenset()" in body                     # a grant never works without a role
    assert "valid_until IS NULL OR valid_until>now()" in body                      # a temporary grant ends by itself
    assert "cache" not in body.lower().replace("no cache", "")


def test_migration_guards_grants_in_the_database():
    assert "0080_platform_capability_grants.sql" in (ROOT / "backend/scripts/provision_database.py").read_text(encoding="utf-8")
    for x in ("ux_platform_capability_grants_active", "WHERE active", "platform_reserved_capabilities", "scope_types ? 'PLATFORM'",
              "FORCE ROW LEVEL SECURITY", "CHECK (valid_until IS NULL OR valid_until > valid_from)", "end_kind IN ('REVOKED','EXPIRED','ACCESS_REMOVED')"):
        assert x in MIG, x
    assert "DELETE" not in MIG.split("GRANT", 1)[1].split(";", 1)[0]               # grants are ended, never deleted
    naming = MIG.split("-- Naming", 1)[1]
    assert naming.count("SET description = '") == 2 and naming.count("Plateforme EduSync") == 2 and "kind = 'PLATFORM_STANDARD'" in naming


def test_the_forms_of_the_team_never_ask_someone_elses_password():
    """The rules themselves (last Manager, delegation, replay, expiry): test_team_rules_20261226.py."""
    assert "password" not in UserCreate.model_fields and UserCreate.model_fields["delivery"].default == "INVITATION"
    assert set(MemberAdd.model_fields) == {"role_codes", "reason"} and set(GrantInput.model_fields) == {"capability_code", "reason", "valid_until"}
    book = (SRC / "adapters/postgres_platform_team.py").read_text(encoding="utf-8")
    assert "pg_advisory_xact_lock(hashtext('edusync:platform:managers'))" in book and "DELETE FROM users" not in book and "DELETE FROM rbac_assignments" not in book and "UPDATE school_memberships" not in book
    assert "WHERE active AND valid_until IS NOT NULL AND valid_until<=now()" in book


def test_no_atelier_pro_remainder_in_the_module():
    for text in (ROUTER, TEAM, TEAM_API):
        assert "Atelier Pro" not in text
    for msg in ("Jeton Atelier Pro", "Accès Atelier Pro", "rôle Atelier Pro"):
        assert msg not in DEPS


def test_frontend_two_paths_preview_and_read_only_directory():
    for x in ("Nouvelle identité", "Utilisateur existant", "Vérifier avant validation", "Capacités héritées du rôle", "Capacités supplémentaires",
              "Total effectif", "Capacités critiques non délégables", "Attribution individuelle", "Avant", "Après",
              "Retirer l’accès plateforme", "Suspension temporaire", "Retrait définitif", "Renvoyer l’invitation", "Activation en attente",
              "Je confirme la promotion au rôle Manager Système.", "Cette modification affectera", "Standard · non modifiable", "Cloner"):
        assert x in TEAM or x in TEAM_API, x
    assert "useRef(newKey())" in TEAM and "'Idempotency-Key': key" in TEAM_API          # one key per user action
    assert "Rechercher</button>" not in TEAM and "window.setTimeout(() => set({q: qInput}), 300)" in TEAM
    identities = (ROOT / "frontend/src/platform/identities.tsx").read_text(encoding="utf-8")
    assert "platformGrantCollaborator" not in identities and "onOpenTeam({openMember" in identities
