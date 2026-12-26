"""The school role policies on PostgreSQL."""
from __future__ import annotations

from sqlalchemy import text

from edusync.adapters.rbac_effective import ALIAS_EXPANSION, ASSIGNMENT_CAPABILITIES
from edusync.modules.access.application.policies import RolePolicies


class PostgresRolePolicyBook:
    def __init__(self, connection):
        self.connection = connection

    def _run(self, sql, **params):
        return self.connection.execute(text(sql), {k: str(v) if k in ("s", "r", "m", "u", "id", "req") and v is not None else v for k, v in params.items()})

    def baseline(self, role_id):
        return {r[0] for r in self._run("SELECT capability_code FROM rbac_role_capabilities WHERE role_id=:r", r=role_id)}

    def catalog(self):
        return {r["code"]: dict(r) for r in self._run("""SELECT code,domain_name,group_name,label,risk,lifecycle,alias_of,school_adjustable,scope_types
           FROM capability_catalog WHERE code NOT LIKE 'platform.%'""").mappings()}

    def locked(self, role_id):
        return {r[0] for r in self._run("SELECT capability_code FROM rbac_role_constraints WHERE role_id=:r AND kind='LOCKED'", r=role_id)}

    def active(self, school_id, role_id):
        return [dict(r) for r in self._run("""SELECT id,capability_code,effect,reason,created_at,created_by_user_id,request_id
        FROM rbac_school_role_policies WHERE active AND school_id=:s AND role_id=:r ORDER BY capability_code""", s=school_id, r=role_id).mappings()]

    def held_by(self, school_id, membership_id):
        return {r[0] for r in self._run(f"""
        WITH held(code) AS (
            SELECT ac.capability_code FROM rbac_assignments a
              JOIN rbac_roles r ON r.id=a.role_id AND r.status='ACTIVE'
              CROSS JOIN LATERAL ({ASSIGNMENT_CAPABILITIES}) ac
             WHERE a.school_id=:s AND a.membership_id=:m AND a.active AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())
            UNION SELECT eg.capability_code FROM rbac_exception_grants eg
             WHERE eg.school_id=:s AND eg.membership_id=:m AND eg.active AND eg.valid_from<=now() AND eg.valid_until>now()
        ){ALIAS_EXPANSION}""", s=school_id, m=membership_id)}

    def holders(self, school_id, role_id):
        return [str(r[0]) for r in self._run("""SELECT DISTINCT a.membership_id FROM rbac_assignments a
        JOIN school_memberships m ON m.id=a.membership_id AND m.active
        WHERE a.school_id=:s AND a.role_id=:r AND a.active AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())""", s=school_id, r=role_id)]

    def rules(self, school_id):
        return [dict(r) for r in self._run("""SELECT r.code,r.kind,r.effect default_effect,r.school_overridable,r.label,r.description,r.capabilities,r.match_prefix,
            o.effect override_effect,o.reason override_reason,o.updated_at,o.version
          FROM rbac_sod_rules r LEFT JOIN rbac_school_sod_overrides o ON o.rule_code=r.code AND o.school_id=:s ORDER BY r.code""", s=school_id).mappings()]

    def withdraw(self, policy_id, user_id, reason):
        self._run("""UPDATE rbac_school_role_policies SET active=false, revoked_at=now(), revoked_by_user_id=:u, revoke_reason=:why
            WHERE id=:id AND active""", id=policy_id, u=user_id, why=reason)

    def add(self, school_id, role_id, capability, effect, *, reason, user_id, request_id):
        self._run("""INSERT INTO rbac_school_role_policies(school_id,role_id,capability_code,effect,reason,created_by_user_id,request_id)
            VALUES(:s,:r,:c,:e,:reason,:u,:req)""", s=school_id, r=role_id, c=capability, e=effect, reason=reason, u=user_id, req=request_id)

    def holders_of(self, school_id, capability):
        return self._run(f"""SELECT count(DISTINCT a.membership_id) FROM rbac_assignments a
          JOIN rbac_roles r ON r.id=a.role_id AND r.status='ACTIVE'
          JOIN school_memberships m ON m.id=a.membership_id AND m.active=true
          CROSS JOIN LATERAL ({ASSIGNMENT_CAPABILITIES}) ac
          WHERE a.school_id=:s AND a.active=true AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())
            AND ac.capability_code=:cap""", s=school_id, cap=capability).scalar_one()


def role_policies(connection, school_id) -> RolePolicies:
    return RolePolicies(PostgresRolePolicyBook(connection), school_id)
