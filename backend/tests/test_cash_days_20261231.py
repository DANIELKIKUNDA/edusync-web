"""L'argent des caisses jour par jour (propriétaire, 31/12/2026) : mêmes mouvements que les cartes du pilotage."""
from datetime import date
from decimal import Decimal
from uuid import uuid4

from edusync.adapters import postgres_recovery_cash as sqlmod
from edusync.modules.finance_recovery.application.queries import RecoveryQueries


def test_les_jours_reprennent_le_texte_meme_des_mouvements_des_cartes():
    assert sqlmod._MOVEMENTS in sqlmod.PILOTAGE_SQL and sqlmod._MOVEMENTS in sqlmod.DAILY_RECEIVED_SQL
    assert sqlmod._MOVEMENTS_BY_FEE in sqlmod.PILOTAGE_BY_FEE_SQL and sqlmod._MOVEMENTS_BY_FEE in sqlmod.DAILY_RECEIVED_BY_FEE_SQL
    assert "financial_history_import_ledger" in sqlmod._MOVEMENTS and "finance_payment_reversals" in sqlmod._MOVEMENTS


class Cash:
    def business_day(self): return date(2026, 12, 31)
    def daily(self, year_id, today, start):
        assert today == date(2026, 12, 31)
        return {"received": [{"day": date(2026, 12, 30), "currency": "CDF", "amount": Decimal("15000.00")}],
                "received_by_fee": [{"day": date(2026, 12, 30), "currency": "CDF", "fee": "Minerval", "amount": Decimal("15000.00")}],
                "expenses": []}


def test_la_query_rend_des_jours_et_des_montants_en_texte():
    year = {"id": uuid4(), "label": "2026-2027", "start_date": date(2026, 9, 1), "end_date": date(2027, 7, 2)}
    reads = type("Reads", (), {"year": lambda self, school_id, year_id: year})()
    out = RecoveryQueries(reads, uuid4(), None).cash_days(None, Cash())
    assert out["received"] == [{"day": "2026-12-30", "currency": "CDF", "amount": "15000.00"}]
    assert out["received_by_fee"][0]["fee"] == "Minerval" and out["to"] == "2026-12-31"


def test_les_comptes_de_l_annee_rendent_du_texte_et_suivent_le_perimetre():
    from edusync.modules.finance_reports.application.accounts import year_accounts

    class Book:
        def year_accounts(self, school_id, year_id, scopes=None):
            assert scopes == (("SECTION", "PRIMAIRE"),)
            return [{"student_id": uuid4(), "enrollment_id": uuid4(), "class_label": "1re A",
                     "charges": [{"id": "c1", "fee_name": "Septembre", "balance": "0.00", "due_date": date(2026, 9, 28), "settlements": []}]}]
    out = year_accounts(Book(), school_id=uuid4(), year_id=uuid4(), scopes=(("SECTION", "PRIMAIRE"),))
    assert out["items"][0]["charges"][0]["due_date"] == "2026-09-28" and "enrollment_id" not in out["items"][0]
