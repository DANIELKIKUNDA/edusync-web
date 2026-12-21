"""Annuler une ligne de reprise (propriétaire, 01/12/2026) : migration additive, contre-écriture, droits, écran."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_migration_is_additive_and_registered():
    sql = (ROOT / "backend/migrations/0138_finance_history_line_cancellations.sql").read_text(encoding="utf-8")
    assert "DROP TABLE" not in sql and "DELETE FROM" not in sql and "TRUNCATE" not in sql
    assert "reverses_id" in sql and "amount < 0" in sql and "uq_finance_regularization_reversal" in sql
    assert "REVOKE UPDATE, DELETE ON financial_history_cancellations" in sql
    assert (ROOT / "backend/migrations/rollback/0138_finance_history_line_cancellations.down.sql").exists()
    assert "0138_finance_history_line_cancellations.sql" in (ROOT / "backend/scripts/provision_database.py").read_text(encoding="utf-8")


def test_route_needs_the_responsible_right_and_a_reason():
    src = (ROOT / "backend/src/edusync/modules/finance_controls/api/router.py").read_text(encoding="utf-8")
    i = src.index("@router.post('/history-lines/{ledger_id}/cancel')")
    body = src[i:i + 2500]
    assert "need(actor,'finance.payments.reverse.supervisor')" in body
    assert "CANCEL_FINANCE_HISTORY_LINE" in (ROOT / "backend/src/edusync/modules/finance_controls/application/cancel_history_line.py").read_text(encoding="utf-8") and "reason:str=Field(min_length=3" in src


def test_cancelled_takeover_lines_leave_the_money_totals():
    for rel in ("backend/src/edusync/modules/finance_recovery/api/router.py", "backend/src/edusync/modules/finance_recovery/application/by_fee.py"):
        assert "financial_history_cancellations" in (ROOT / rel).read_text(encoding="utf-8"), rel


def test_pupil_screen_offers_the_cancel_button_to_responsibles_only():
    tsx = (ROOT / "frontend/src/student_finance.tsx").read_text(encoding="utf-8")
    assert "cancelHistoryLine" in tsx and "can('finance.payments.reverse.supervisor')" in tsx and "t.kind === 'REPRISE'" in tsx
