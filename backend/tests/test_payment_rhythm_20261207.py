"""Plan de paiement d'un élève — propriétaire, 07/12/2026 : contrat statique (migration, droits, caisse)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ROUTER = ROOT / "backend/src/edusync/modules/finance_controls/api/router.py"
PLANS = ROOT / "backend/src/edusync/modules/finance_controls/application/payment_plans.py"


def test_migration_is_additive_tenant_isolated_and_registered():
    sql = (ROOT / "backend/migrations/0140_finance_payment_rhythms.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS finance_payment_rhythms" in sql and "FORCE ROW LEVEL SECURITY" in sql
    assert "DROP " not in sql.upper() and "DELETE FROM" not in sql.upper() and "GRANT DELETE" not in sql.upper()  # never deleted: ended
    assert "GRANT UPDATE (ended_at, ended_by, end_reason)" in sql                                                   # the amount never changes
    assert "uq_finance_payment_rhythm_open" in sql                                                                  # one open plan per pupil
    assert (ROOT / "backend/migrations/rollback/0140_finance_payment_rhythms.down.sql").exists()
    assert '"0140_finance_payment_rhythms.sql"' in (ROOT / "backend/scripts/provision_database.py").read_text(encoding="utf-8")


def test_only_the_direction_sets_or_ends_a_plan_and_everything_is_traced():
    r = ROUTER.read_text(encoding="utf-8")
    body = lambda name: r.split(f"def {name}(")[1].split("@router")[0]
    assert "need(actor,'finance.decisions.read')" in body("student_rhythm")
    assert "need(actor,'finance.decisions.create')" in body("set_rhythm")
    assert "need(actor,'finance.decisions.cancel')" in body("end_rhythm")
    plans = PLANS.read_text(encoding="utf-8")
    assert '"SET_PAYMENT_RHYTHM"' in plans and '"END_PAYMENT_RHYTHM"' in plans and plans.count("scope.require_pupil(") == 3
    assert "Remplacé par un nouveau plan" in plans                       # a new plan ends the old one, never erases it
    for name in ("set_rhythm", "end_rhythm"):
        assert "PostgresPupilScope(" in body(name) and "_once(" in body(name)               # scope + offline replay once


def test_the_cash_desk_receives_the_plan_with_the_charges():
    c = (ROOT / "backend/src/edusync/modules/finance_checkout/api/router.py").read_text(encoding="utf-8")
    assert "'rhythm':open_rhythm(conn,actor.school_id,enrollment_id)" in c.split("def balance(")[1].split("@router")[0]


def test_the_school_plan_part_joins_the_month_at_the_main_cash_desk():
    ui = (ROOT / "frontend/src/finance.tsx").read_text(encoding="utf-8")
    pay = ui.split("async function pay(o?:")[1].split("const sig=JSON.stringify(body)")[0]
    assert "if(planMode&&partHere)" in pay and "checkoutCollectPlan(token,pb" in pay   # paid through the plan, once (same key)
    assert "!planMode?" in ui                                                          # never spread AND plan part together
    assert "Part du plan · " in ui and "onPreview={setSchoolPart}" in ui


def test_the_plan_schedule_warns_before_saving():
    panel = (ROOT / "frontend/src/payment_rhythm_panel.tsx").read_text(encoding="utf-8")
    assert "Répartir également" in panel and "export function rhythmSchedule" in panel
    assert '"owed": owed_by_plan(' in PLANS.read_text(encoding="utf-8")
