"""Load test of 20/12/2026: the dashboard and the monthly recovery were the two reads that gave way first. They now settle the
pupils in scope once, and the server keeps its connections instead of opening ten at every rush."""
from contextlib import contextmanager
from types import SimpleNamespace
from uuid import uuid4

import pytest

from edusync.adapters.postgres_finance_recovery import PostgresFinanceRecoveryRepository
from edusync.shared.infrastructure.postgres import DatabaseRuntime, connections_kept

SCOPES = (("SECTION", "SECONDAIRE"), ("CLASS", "3SC"))


def _repo(log):
    class Cursor:
        def execute(self, sql, params=()):
            assert sql.replace("%%", "").count("%s") == len(params), "one value per placeholder"
            log.append((sql, params))
            return self

        def fetchall(self):
            return []

    @contextmanager
    def cursor(**_):
        yield Cursor()

    conn = SimpleNamespace(cursor=cursor, execute=lambda sql: log.append((sql, ())))
    return PostgresFinanceRecoveryRepository(SimpleNamespace(connection=SimpleNamespace(driver_connection=conn)))


@pytest.mark.parametrize("read", ["monthly", "remaining_by_fee"])
def test_the_scope_is_settled_once_and_the_planner_setting_is_given_back(read):
    log, school, year = [], uuid4(), uuid4()
    assert getattr(_repo(log), read)(school, year, "USD", scopes=SCOPES) == []
    (before, _), (sql, params), (after, _) = log
    assert before == "SET LOCAL enable_nestloop=off; SET LOCAL jit=off"
    assert after == "SET LOCAL enable_nestloop TO DEFAULT; SET LOCAL jit TO DEFAULT"
    assert sql.startswith("WITH scope AS MATERIALIZED") and sql.count("JOIN school_classes") == 1
    assert params[:4] == (school, year, ["SECONDAIRE"], ["3SC"]) and params[-2:] == (school, "USD")


def test_connections_are_kept_and_never_exceed_what_postgresql_accepts():
    assert [connections_kept(n) for n in ("1", "2", "4", "8", "", "x", "0")] == [15, 15, 10, 5, 15, 15, 15]
    for processes in range(1, 13):  # two roles per process, 100 connections in all, some left for the workers
        assert connections_kept(str(processes)) * 2 * processes <= 80


def test_the_engine_opens_no_connection_beyond_those_it_keeps(monkeypatch):
    monkeypatch.setenv("WEB_CONCURRENCY", "2")
    pool = DatabaseRuntime.from_url("postgresql+psycopg://u@127.0.0.1/x", role_kind="tenant").engine.pool
    assert pool.size() == 15 and pool._max_overflow == 0
