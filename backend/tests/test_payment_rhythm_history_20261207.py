"""Plan de paiement : versements passés et rythme détecté — propriétaire, 07/12/2026 (données fictives)."""
from decimal import Decimal
from pathlib import Path

from edusync.adapters.payment_rhythm_history import detect

ROOT = Path(__file__).resolve().parents[2]
ROUTER = ROOT / "backend/src/edusync/modules/finance_controls/api/router.py"
P = lambda d, a, cur="CDF": {"date": d, "amount": a, "currency": cur, "kind": "REPRISE"}


def test_a_family_paying_the_same_amount_twice_is_recognised_from_its_first_passage():
    found = detect([P("2026-08-31", "55000"), P("2026-09-25", "69000"), P("2026-10-26", "69000")], {"CDF": Decimal("55000")})
    assert found == {"amount": "69000", "currency": "CDF", "start_month": "2026-09", "dates": ["2026-09-25", "2026-10-26"]}


def test_normal_months_or_several_months_at_once_are_not_a_plan():
    monthly = {"CDF": Decimal("83000")}
    assert detect([P("2026-09-07", "83000"), P("2026-10-07", "83000")], monthly) is None       # mois normal
    assert detect([P("2026-09-07", "166000"), P("2026-11-07", "166000")], monthly) is None     # deux mois d'un coup
    assert detect([P("2026-09-07", "70000")], monthly) is None                                 # un seul versement


def test_the_most_frequent_amount_wins_and_currencies_stay_apart():
    got = detect([P("2026-09-01", "40000"), P("2026-10-01", "40000"), P("2026-10-15", "30000"),
                  P("2026-11-01", "40000"), P("2026-11-15", "30000"), P("2026-11-20", "25", "USD")],
                 {"CDF": Decimal("55000"), "USD": Decimal("20")})
    assert got["amount"] == "40000" and got["start_month"] == "2026-09" and len(got["dates"]) == 3


def test_start_month_is_stored_checked_and_detected_plans_are_never_created_alone():
    sql = (ROOT / "backend/migrations/0141_finance_payment_rhythm_start.sql").read_text(encoding="utf-8")
    assert "ADD COLUMN IF NOT EXISTS start_month" in sql and "DROP " not in sql.upper()
    assert (ROOT / "backend/migrations/rollback/0141_finance_payment_rhythm_start.down.sql").exists()
    assert '"0141_finance_payment_rhythm_start.sql"' in (ROOT / "backend/scripts/provision_database.py").read_text(encoding="utf-8")
    r = ROUTER.read_text(encoding="utf-8")
    body = lambda name: r.split(f"def {name}(")[1].split("@router")[0]
    assert "ne peut pas commencer dans le futur" in body("set_rhythm") and "avant l'année scolaire" in body("set_rhythm")
    sug = body("rhythm_suggestions")
    assert "need(actor,'finance.decisions.read')" in sug and "scope(c,actor,'finance.decisions.read')" in sug
    assert "INSERT" not in sug                                                          # proposé, jamais créé tout seul
    assert "'passages':past" in body("student_rhythm") and "'suggestion':H.detect(" in body("student_rhythm")
