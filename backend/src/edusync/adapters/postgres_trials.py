"""The free trials on PostgreSQL (platform role only)."""
from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import text

from edusync.adapters.postgres_school_modules import PostgresSchoolModules
from edusync.modules.subscriptions.application.trial import BeginTrialHandler, TrialQueries
from edusync.modules.subscriptions.domain.trial import Trial


def today_in_congo() -> date:
    return datetime.now(ZoneInfo("Africa/Lubumbashi")).date()


class PostgresTrialBook:
    def __init__(self, connection):
        self.connection = connection

    def begin(self, school_id, trial):
        self.connection.execute(text("INSERT INTO saas_trials(school_id,starts_on,ends_on) VALUES(:s,:a,:b) ON CONFLICT (school_id) DO NOTHING"),
                                {"s": str(school_id), "a": trial.starts_on, "b": trial.ends_on})


class PostgresTrialReads:
    def __init__(self, connection):
        self.connection = connection

    def of(self, school_id):
        row = self.connection.execute(text("SELECT starts_on,ends_on FROM saas_trials WHERE school_id=:s"), {"s": str(school_id)}).first()
        return Trial(*row) if row else None

    def modules(self, school_id):
        return PostgresSchoolModules(self.connection).active_codes(school_id)

    def all(self):
        rows = self.connection.execute(text("""SELECT t.school_id,s.name,t.starts_on,t.ends_on,
              coalesce(nullif(s.contact_phone,''),s.phone) AS phone,
              coalesce((SELECT array_agg(e.module_code::text) FROM saas_entitlements e WHERE e.school_id=t.school_id AND e.status='ACTIVE'
                          AND e.starts_at<=now() AND (e.ends_at IS NULL OR e.ends_at>now())),'{}') AS modules
            FROM saas_trials t JOIN schools s ON s.id=t.school_id
            WHERE NOT EXISTS (SELECT 1 FROM saas_subscriptions b WHERE b.school_id=t.school_id AND b.status NOT IN ('CANCELLED','EXPIRED'))""")).mappings()
        return [{**r, "trial": Trial(r["starts_on"], r["ends_on"])} for r in rows]


def begin_trial(connection, school_id) -> None:
    BeginTrialHandler(PostgresTrialBook(connection)).begin(school_id, today_in_congo())


def trial_queries(connection) -> TrialQueries:
    return TrialQueries(PostgresTrialReads(connection))
