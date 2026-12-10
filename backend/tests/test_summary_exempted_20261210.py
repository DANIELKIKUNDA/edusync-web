"""Propriétaire, 10/12/2026 : « sur le graphique on montre 396 élèves concernés et dans le tableau autre chose… comme si
dans le tableau on comptait même les élèves exonérés ». Toutes les vues du recouvrement comptent les mêmes élèves : ceux
qui doivent encore quelque chose sur le frais (montant net > 0). Un élève exonéré (net ramené à 0) n'est ni concerné, ni
« en ordre ». Les vues parlent aussi le même langage : « Élèves concernés / en ordre / non en ordre »."""
import inspect
import re
from pathlib import Path

from edusync.adapters.postgres_finance_recovery import PostgresFinanceRecoveryRepository as R

ROOT = Path(__file__).resolve().parents[2]


def test_section_and_school_summaries_leave_out_exempted_pupils():
    sql = inspect.getsource(R.scope_summary)
    assert "fc.effective_net_amount>0" in sql.replace(" ", "")


def test_every_counting_recovery_view_keeps_only_positive_obligations():
    for name in ("monthly", "scope_summary"):
        assert "effective_net_amount>0" in inspect.getsource(getattr(R, name)).replace(" ", ""), name


def test_same_words_everywhere():
    screen = (ROOT / "frontend/src/recovery.tsx").read_text(encoding="utf-8")
    chart = (ROOT / "frontend/src/platform/recovery_chart.tsx").read_text(encoding="utf-8")
    docs = (ROOT / "backend/src/edusync/modules/finance_recovery/application/documents.py").read_text(encoding="utf-8")
    offline = (ROOT / "frontend/src/offline/recovery_exports.ts").read_text(encoding="utf-8")
    for text in (screen, chart, docs, offline):
        assert "Élèves concernés" in text
    for text in (screen, docs, offline):
        assert not re.search(r"['>]Redevables['<]", text)
        assert "Élèves redevables" not in text
