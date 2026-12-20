"""Report d'un frais d'inscription (juin) — propriétaire, 29/11/2026, reprise Riziki : contrat statique (migration, droits)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_migration_is_additive_tenant_isolated_and_registered():
    sql = (ROOT / "backend/migrations/0137_finance_enrollment_deferrals.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS finance_charge_deferrals" in sql and "FORCE ROW LEVEL SECURITY" in sql
    assert "DROP " not in sql.upper().replace("DROP POLICY", "") and "DELETE FROM" not in sql.upper() and "GRANT DELETE" not in sql.upper()  # never deleted: ended
    assert "GRANT UPDATE (ended_at, ended_by, end_reason)" in sql                                    # nothing else changes
    assert (ROOT / "backend/migrations/rollback/0137_finance_enrollment_deferrals.down.sql").exists()
    assert '"0137_finance_enrollment_deferrals.sql"' in (ROOT / "backend/scripts/provision_database.py").read_text(encoding="utf-8")


def test_only_the_direction_defers_and_the_cashier_is_told_how():
    r = (ROOT / "backend/src/edusync/modules/finance_controls/api/router.py").read_text(encoding="utf-8")
    assert "need(actor,'finance.decisions.create')" in r.split("def create_deferral")[1].split("@router")[0]
    assert "need(actor,'finance.decisions.cancel')" in r.split("def end_deferral")[1].split("@router")[0]
    c = (ROOT / "backend/src/edusync/modules/finance_checkout/domain/payment.py").read_text(encoding="utf-8")
    assert "la direction peut les reporter depuis la fiche de l'élève" in c
