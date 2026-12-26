"""The modules of the schools on PostgreSQL (saas_entitlements).

The platform role reads and writes them; the school's own connection may only ask whether its finance is open.
One ACTIVE row per (school, module) is guaranteed by the unique index uq_saas_active_entitlement."""
from __future__ import annotations

import json

from sqlalchemy import text


class PostgresSchoolModules:
    def __init__(self, connection):
        self.connection = connection

    def _run(self, sql: str, **params):
        return self.connection.execute(text(sql), params)

    def finance_active(self, school_id) -> bool:
        """One boolean, readable by the school's own connection (migration 0148): off only after an explicit withdrawal."""
        return bool(self.connection.execute(text("SELECT school_finance_active(:s)"), {"s": str(school_id)}).scalar())

    def enroller_grants(self, school_id, user_id, *, role: str, rights, active_role: str | None = None) -> list[tuple]:
        """The enrollment rights of a member holding `role`, with the scopes of that role; a right the school revoked from
        the role stays revoked, and a member working in another of their roles does not get them."""
        rows = self.connection.execute(text("""SELECT DISTINCT c.code, sc.scope_type, sc.scope_value
              FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id AND r.status='ACTIVE' AND r.code=:role AND r.school_id IS NULL
              JOIN rbac_assignment_scopes sc ON sc.assignment_id=a.id
              CROSS JOIN unnest(CAST(:rights AS text[])) AS c(code)
             WHERE a.user_id=:u AND a.school_id=:s AND a.active AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())
               AND (CAST(:active AS text) IS NULL OR a.role_id::text=:active)
               AND NOT EXISTS (SELECT 1 FROM rbac_school_role_policies p WHERE p.active AND p.effect='REVOKE' AND p.school_id=a.school_id
                                 AND p.role_id=a.role_id AND p.capability_code=c.code)
             ORDER BY 1,2,3"""), {"role": role, "rights": list(rights), "u": str(user_id), "s": str(school_id), "active": active_role})
        return [tuple(r) for r in rows]

    def school(self, school_id):
        return self._run("SELECT id,code,name,status FROM schools WHERE id=:s", s=str(school_id)).mappings().first()

    def catalogue(self):
        rows = self._run("SELECT code,label,description,status,dependencies FROM saas_modules ORDER BY code").mappings()
        return {r["code"]: {**r, "dependencies": r["dependencies"] if isinstance(r["dependencies"], list) else json.loads(r["dependencies"] or "[]")} for r in rows}

    def active_codes(self, school_id):
        return {r[0] for r in self._run("""SELECT module_code FROM saas_entitlements
        WHERE school_id=:s AND status='ACTIVE' AND starts_at<=now() AND (ends_at IS NULL OR ends_at>now())""", s=str(school_id))}

    def has(self, school_id, code):
        return self._run("""SELECT 1 FROM saas_entitlements WHERE school_id=:s AND module_code=:m AND status='ACTIVE'
        AND starts_at<=now() AND (ends_at IS NULL OR ends_at>now()) LIMIT 1""", s=str(school_id), m=code).first() is not None

    def latest(self, school_id):
        return self._run("""SELECT DISTINCT ON (module_code) id,module_code,source,status,starts_at,ends_at,reason,subscription_id,updated_at
        FROM saas_entitlements WHERE school_id=:s
        ORDER BY module_code,(status='ACTIVE') DESC,updated_at DESC""", s=str(school_id)).mappings().all()

    def give(self, school_id, code, reason):
        # explicit types: the same parameter feeds the SELECT list and the WHERE (else « types incohérents » for $2)
        return self._run("""INSERT INTO saas_entitlements(school_id,module_code,source,status,reason)
            SELECT CAST(:s AS uuid),CAST(:m AS varchar),'MANUAL','ACTIVE',CAST(:r AS text) WHERE NOT EXISTS
              (SELECT 1 FROM saas_entitlements WHERE school_id=CAST(:s AS uuid) AND module_code=CAST(:m AS varchar) AND status='ACTIVE')""", s=str(school_id), m=code, r=reason).rowcount

    def open(self, school_id, code, reason):
        return self._run("""INSERT INTO saas_entitlements(school_id,module_code,source,status,reason)
            VALUES(:s,:m,'MANUAL','ACTIVE',:r) RETURNING id""", s=str(school_id), m=code, r=reason).scalar_one()

    def close(self, school_id, code, reason):
        return self._run("""UPDATE saas_entitlements SET status='REVOKED',
            ends_at=greatest(clock_timestamp(), starts_at + interval '1 millisecond'),
            reason=:r, version=version+1, updated_at=now()
        WHERE school_id=:s AND module_code=:m AND status='ACTIVE' RETURNING id,module_code,status,ends_at,subscription_id""", s=str(school_id), m=code, r=reason).mappings().first()

    def record_not_taken(self, school_id, code: str, reason: str) -> None:
        """A module the school did not take at its creation: a closed row, so the history says why it is off."""
        self.connection.execute(text("""INSERT INTO saas_entitlements(school_id,module_code,source,status,starts_at,ends_at,reason)
            VALUES(:s,:m,'MANUAL','REVOKED',now(),now()+interval '1 millisecond',:r)"""), {"s": str(school_id), "m": code, "r": reason})
