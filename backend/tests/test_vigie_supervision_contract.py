from datetime import datetime, timedelta, timezone
from pathlib import Path

from edusync.modules.alerts.domain.supervision import SchoolFacts, anomalies

ROOT = Path(__file__).resolve().parents[1]


def test_vigie_schema_has_incident_and_human_response_lifecycles():
    sql = (ROOT / "migrations/0111_vigie_edusync_supervision.sql").read_text()
    assert "condition_status" in sql and "OPEN','RESOLVED" in sql
    assert "response_status" in sql and "ACKNOWLEDGED" in sql and "IN_PROGRESS" in sql
    assert "supervision_one_open_incident" in sql
    assert "required_capability" in sql and "scope_type" in sql and "scope_value" in sql


def test_vigie_routes_by_capability_not_role_name():
    rules = (ROOT / "src/edusync/modules/alerts/domain/supervision.py").read_text(encoding="utf-8")
    people = (ROOT / "src/edusync/adapters/postgres_school_alerts.py").read_text(encoding="utf-8")
    assert "rc.capability_code = ANY(" in people and "rbac_assignment_scopes" in people
    for role in ("PROMOTEUR", "GESTIONNAIRE", "CAISSIER", "PREFET_ETUDES"):
        assert role not in rules


def test_vigie_rules_are_measured_and_actionable():
    now = datetime(2026, 12, 26, tzinfo=timezone.utc)
    found = anomalies(SchoolFacts(
        late_classes=[{"id": "c", "label": "6e A", "late": 4, "total": 10, "rate": 40.0, "section_code": "PRI"}],
        forgotten_sessions=[{"id": "s", "opened_at": now - timedelta(hours=20), "cashier": "Caisse 1"}], without_charges=1,
        waiting_dossiers={"n": 1, "oldest": now - timedelta(days=3)}, unprinted_receipts={"n": 1, "failed": 1}, failed_messages={"n": 3, "attempts": 3},
        sync_conflicts=3, reversals={"n": 3, "amount": 1}), now)
    assert [f.rule for f in found] == ["FINANCE_CLASS_INSOLVENCY", "CASH_SESSION_NOT_CLOSED", "ENROLLMENTS_WITHOUT_CHARGES", "STALE_ENROLLMENT_DOSSIERS",
                                       "RECEIPT_PRINT_BACKLOG", "COMMUNICATION_DELIVERY_FAILURES", "SYNC_CONFLICT_BACKLOG", "PAYMENT_REVERSAL_SPIKE"]
    assert found[0].target == "/finance?view=recovery&class=c" and "au moins deux mensualités impayées" in found[0].summary and found[0].scope_value == "PRI"
    assert all(f.recommendation and f.capability and f.target.startswith("/") for f in found)


def test_push_click_is_connected_to_school_navigation():
    main = (ROOT.parent / "frontend/src/main.tsx").read_text()
    app = (ROOT.parent / "frontend/src/App.tsx").read_text()
    sw = (ROOT.parent / "frontend/public/sw.js").read_text()
    assert "edusync-push-open" in sw and "edusync-push-open" in main
    assert "edusync:navigate" in main and "edusync:navigate" in app
