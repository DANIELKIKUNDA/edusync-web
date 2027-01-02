"""The organisations on PostgreSQL, reading side: the platform's register, who may enter, the schools of one organisation,
and what a school reads about its own. Nothing here writes."""
from __future__ import annotations

from sqlalchemy import text

from edusync.modules.organisations.application.queries import AccessQueries
from edusync.modules.organisations.domain.policy import Policy

# The finance of a school in service without a row counts (0148): the same answer as the school itself gets.
_MODULES = """coalesce((SELECT array_agg(DISTINCT e.module_code::text) FROM saas_entitlements e WHERE e.school_id=s.id AND e.status='ACTIVE' AND e.starts_at<=now()
                 AND (e.ends_at IS NULL OR e.ends_at>now())), '{}'::text[]) || CASE WHEN school_finance_active(s.id) THEN '{FINANCE}'::text[] ELSE '{}'::text[] END AS modules"""
_SCHOOL = f"""SELECT s.id,s.code,s.name,s.city,s.commune,s.province,s.educational_province,s.status,l.attached_at,{_MODULES}
                FROM organisation_schools l JOIN schools s ON s.id=l.school_id WHERE l.organisation_id=:o AND l.detached_at IS NULL"""
_LIVE_MEMBER = "FROM organisation_members m JOIN organisations o ON o.id=m.organisation_id AND o.status='ACTIVE' JOIN users u ON u.id=m.user_id AND u.active WHERE m.withdrawn_at IS NULL"


def policy_of(row) -> Policy:
    return Policy(row["kind"], frozenset(row["subjects"]), row["dropout_alert"], row["payment_alert"], row["policy_version"])


def _like(q: str) -> str:
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


class _Reader:
    def __init__(self, connection):
        self.connection = connection

    def _rows(self, sql: str, **params):
        return self.connection.execute(text(sql), params).mappings().all()

    def _first(self, sql: str, **params):
        return self.connection.execute(text(sql), params).mappings().first()

    def policy(self, organisation_id) -> Policy:
        return policy_of(self._first("""SELECT o.kind,p.subjects,p.dropout_alert,p.payment_alert,p.version AS policy_version
                                          FROM organisation_policies p JOIN organisations o ON o.id=p.organisation_id WHERE o.id=:o""", o=organisation_id))


class PostgresOrganisationDirectory(_Reader):
    def search(self, q, kind, status):
        return self._rows("""SELECT o.id,o.code,o.name,o.kind,o.status,o.created_at,
              (SELECT count(*) FROM organisation_schools l WHERE l.organisation_id=o.id AND l.detached_at IS NULL)::int AS schools,
              (SELECT count(*) FROM organisation_members m WHERE m.organisation_id=o.id AND m.withdrawn_at IS NULL)::int AS members
            FROM organisations o WHERE (CAST(:q AS text) IS NULL OR o.name ILIKE :q OR o.code ILIKE :q) AND (CAST(:k AS text) IS NULL OR o.kind=:k)
              AND (CAST(:st AS text) IS NULL OR o.status=:st) ORDER BY lower(o.name),o.id LIMIT 200""", q=_like(q) if q else None, k=kind, st=status)

    def sheet(self, organisation_id):
        return self._first("SELECT id,code,name,kind,contact_name,contact_phone,contact_email,status,version,created_at FROM organisations WHERE id=:o", o=organisation_id)

    def schools(self, organisation_id):
        return self._rows("""SELECT s.id,s.code,s.name,s.city,s.province,s.status,l.attached_at FROM organisation_schools l JOIN schools s ON s.id=l.school_id
                              WHERE l.organisation_id=:o AND l.detached_at IS NULL ORDER BY lower(s.name),s.id""", o=organisation_id)

    def members(self, organisation_id):
        return self._rows("""SELECT u.id,u.email::text AS email,u.full_name,u.active,m.role,m.added_at,coalesce(u.must_change_password,false) AS waiting,
                                (SELECT max(d.last_seen_at) FROM user_device_sessions d WHERE d.user_id=u.id AND d.organisation_id=m.organisation_id) AS last_seen_at
                               FROM organisation_members m JOIN users u ON u.id=m.user_id WHERE m.organisation_id=:o AND m.withdrawn_at IS NULL
                              ORDER BY m.role DESC,lower(u.full_name),u.id""", o=organisation_id)

    def history(self, organisation_id):
        return self._rows("""SELECT a.occurred_at,a.action,a.reason,u.full_name AS actor,s.name AS school FROM audit_events a LEFT JOIN users u ON u.id=a.actor_user_id
                               LEFT JOIN schools s ON s.id=a.school_id WHERE a.entity_type='Organisation' AND a.entity_id=:o
                              ORDER BY a.occurred_at DESC LIMIT 30""", o=organisation_id)

    def free_schools(self, q, limit):
        return self._rows("""SELECT s.id,s.code,s.name,s.city,s.province FROM schools s WHERE s.status<>'DISABLED'
                                AND NOT EXISTS (SELECT 1 FROM organisation_schools l WHERE l.school_id=s.id AND l.detached_at IS NULL)
                                AND (CAST(:q AS text) IS NULL OR s.name ILIKE :q OR s.code ILIKE :q OR s.city ILIKE :q)
                              ORDER BY lower(s.name),s.id LIMIT :n""", q=_like(q) if q else None, n=limit)


class PostgresOrganisationAccess(_Reader):
    def of_person(self, user_id):
        return self._rows(f"SELECT o.id,o.code,o.name,m.role {_LIVE_MEMBER} AND m.user_id=:u ORDER BY lower(o.name),o.id", u=user_id)

    def member(self, organisation_id, user_id):
        return self._first(f"SELECT o.code,o.name,m.role {_LIVE_MEMBER} AND m.user_id=:u AND o.id=:o", u=user_id, o=organisation_id)


class PostgresModulesInService(_Reader):
    def active_codes(self, school_id):
        row = self._first(f"SELECT {_MODULES} FROM schools s WHERE s.id=:s", s=school_id)
        return set(row["modules"]) if row else set()


class PostgresPortfolio(_Reader):
    def schools(self, organisation_id, q=None):
        return self._rows(_SCHOOL + " AND (CAST(:q AS text) IS NULL OR s.name ILIKE :q OR s.code ILIKE :q OR s.city ILIKE :q) ORDER BY lower(s.name),s.id",
                          o=organisation_id, q=_like(q) if q else None)

    def school(self, organisation_id, school_id):
        return self._first(_SCHOOL + " AND s.id=:s", o=organisation_id, s=school_id)


class PostgresOwnOrganisation(_Reader):
    """On the school's own connection: the row-level rules show it its attachment of today, and nothing else."""
    def of_school(self, school_id):
        row = self._first("""SELECT o.id,o.name,o.kind,o.status,l.attached_at,p.subjects,p.dropout_alert,p.payment_alert,p.version AS policy_version
                               FROM organisation_schools l JOIN organisations o ON o.id=l.organisation_id JOIN organisation_policies p ON p.organisation_id=o.id
                              WHERE l.school_id=:s AND l.detached_at IS NULL""", s=school_id)
        return (row, policy_of(row)) if row else None


def organisation_access(connection) -> AccessQueries:
    return AccessQueries(PostgresOrganisationAccess(connection))
