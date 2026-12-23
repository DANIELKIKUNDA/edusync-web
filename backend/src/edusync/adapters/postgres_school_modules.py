"""SQL of service.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text



class PostgresSchoolModulesDesk:
    def __init__(self, connection):
        self.connection = connection

    def select_saas_entitlements(self, params):
        return self.connection.execute(text("""SELECT module_code FROM saas_entitlements
        WHERE school_id=:s AND status='ACTIVE' AND starts_at<=now() AND (ends_at IS NULL OR ends_at>now())"""), params)

    def select_saas_entitlements_2(self, params):
        return self.connection.execute(text("""SELECT 1 FROM saas_entitlements WHERE school_id=:s AND module_code=:m AND status='ACTIVE'
        AND starts_at<=now() AND (ends_at IS NULL OR ends_at>now()) LIMIT 1"""), params).first()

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

    def record_not_taken(self, school_id, code: str, reason: str) -> None:
        """A module the school did not take at its creation: a closed row, so the history says why it is off."""
        self.connection.execute(text("""INSERT INTO saas_entitlements(school_id,module_code,source,status,starts_at,ends_at,reason)
            VALUES(:s,:m,'MANUAL','REVOKED',now(),now()+interval '1 millisecond',:r)"""), {"s": str(school_id), "m": code, "r": reason})

    def select_saas_modules(self):
        return self.connection.execute(text("SELECT code,label,description,status,dependencies FROM saas_modules ORDER BY code")).mappings()

    def insert_saas_entitlements(self, params):
        return self.connection.execute(text("""INSERT INTO saas_entitlements(school_id,module_code,source,status,reason)
            SELECT CAST(:s AS uuid),CAST(:m AS varchar),'MANUAL','ACTIVE',CAST(:r AS text) WHERE NOT EXISTS
              (SELECT 1 FROM saas_entitlements WHERE school_id=CAST(:s AS uuid) AND module_code=CAST(:m AS varchar) AND status='ACTIVE')"""), params).rowcount

    def select_saas_entitlements_3(self, params):
        return self.connection.execute(text("""SELECT DISTINCT ON (module_code) id,module_code,source,status,starts_at,ends_at,reason,subscription_id,updated_at
        FROM saas_entitlements WHERE school_id=:s
        ORDER BY module_code,(status='ACTIVE') DESC,updated_at DESC"""), params).mappings().all()

    def insert_saas_entitlements_2(self, params):
        return self.connection.execute(text("""INSERT INTO saas_entitlements(school_id,module_code,source,status,reason)
        VALUES(:s,:m,'MANUAL','ACTIVE',:r) RETURNING id,module_code,source,status,starts_at"""), params).mappings().one()

    def update_saas_entitlements(self, params):
        return self.connection.execute(text("""UPDATE saas_entitlements SET status='REVOKED',
            ends_at=greatest(clock_timestamp(), starts_at + interval '1 millisecond'),
            reason=:r, version=version+1, updated_at=now()
        WHERE school_id=:s AND module_code=:m AND status='ACTIVE' RETURNING id,module_code,status,ends_at,subscription_id"""), params).mappings().first()
