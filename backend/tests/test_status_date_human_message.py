"""2026-12-16 (production, propriétaire) : un abandon daté avant l'inscription de l'élève dans sa classe affichait
« (psycopg.errors.CheckViolation) … UPDATE class_assignments … ». L'utilisateur doit lire une phrase, jamais du SQL."""
from datetime import date
from pathlib import Path

import pytest

from edusync.adapters.postgres_schooling import PostgresSchoolingRepository
from edusync.shared.user_messages import database_refusal, to_french

RAW = ("(psycopg.errors.CheckViolation) new row for relation \"class_assignments\" violates check constraint "
       "\"class_assignments_check\" [SQL: UPDATE class_assignments SET effective_until=%(d)s,reason=%(reason)s WHERE "
       "school_id=%(sid)s AND student_id=%(student)s AND effective_until IS NULL] [parameters: {'d': datetime.date(2026, 9, 14)}]")


def test_raw_database_refusal_never_reaches_the_screen():
    out = to_french(RAW)
    assert "SQL" not in out and "class_assignments" not in out and "psycopg" not in out
    assert out.startswith("Date refusée")
    assert to_french("(psycopg.errors.UniqueViolation) duplicate key value violates unique constraint \"x\"").startswith("Cet élément existe déjà")
    assert to_french("(psycopg.errors.ForeignKeyViolation) insert violates foreign key constraint \"y\"").startswith("Enregistrement refusé")
    assert database_refusal("Motif obligatoire") is None and to_french("Motif obligatoire") == "Motif obligatoire"


class _Res:
    def __init__(self, v): self.v = v
    def scalar(self): return self.v


class _Conn:
    def __init__(self, start): self.start = start
    def execute(self, *_a, **_k): return _Res(self.start)


def _repo(start):
    r = PostgresSchoolingRepository.__new__(PostgresSchoolingRepository)
    r.connection = _Conn(start)
    return r


def test_abandon_before_class_entry_is_refused_with_both_dates():
    with pytest.raises(ValueError) as e:
        _repo(date(2026, 9, 20))._effective_date_after_class_entry("s", "e", date(2026, 9, 14), "ABANDON")
    msg = str(e.value)
    assert msg.startswith("L’abandon ne peut pas être daté du 14/09/2026") and "depuis le 20/09/2026" in msg
    _repo(date(2026, 9, 1))._effective_date_after_class_entry("s", "e", date(2026, 9, 14), "ABANDON")   # après : accepté
    _repo(None)._effective_date_after_class_entry("s", "e", date(2026, 9, 14), "REINTEGRATE")          # pas de classe ouverte


def test_guard_runs_before_any_write():
    src = (Path(__file__).resolve().parents[1] / "src/edusync/adapters/postgres_schooling.py").read_text(encoding="utf-8")
    body = src[src.index("    def change_status("):src.index("    def change_class(")]
    assert body.index("_effective_date_after_class_entry") < body.index("INSERT INTO student_status_events")
    cls = src[src.index("    def change_class("):]
    assert cls.index("_effective_date_after_class_entry") < cls.index("UPDATE class_assignments")
