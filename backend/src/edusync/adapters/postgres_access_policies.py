"""SQL of policies.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text
from edusync.adapters.rbac_effective import ALIAS_EXPANSION, ASSIGNMENT_CAPABILITIES



class PostgresAccessPolicyDesk:
    def __init__(self, connection):
        self.connection = connection

    def role_capability_codes(self, params):
        return self.connection.execute(text("SELECT capability_code FROM rbac_role_capabilities WHERE role_id=:r"), params)

    def adjustable_catalog(self):
        return self.connection.execute(text("""SELECT code,domain_name,group_name,label,risk,lifecycle,alias_of,school_adjustable,scope_types
           FROM capability_catalog WHERE code NOT LIKE 'platform.%'""")).mappings()

    def locked_capabilities(self, params):
        return self.connection.execute(text("SELECT capability_code FROM rbac_role_constraints WHERE role_id=:r AND kind='LOCKED'"), params)

    def active_policies(self, params):
        return self.connection.execute(text("""SELECT id,capability_code,effect,reason,created_at,created_by_user_id,request_id
        FROM rbac_school_role_policies WHERE active AND school_id=:s AND role_id=:r ORDER BY capability_code"""), params).mappings()

    def held_capabilities(self, params):
        return self.connection.execute(text(f"""
        WITH held(code) AS (
            SELECT ac.capability_code FROM rbac_assignments a
              JOIN rbac_roles r ON r.id=a.role_id AND r.status='ACTIVE'
              CROSS JOIN LATERAL ({ASSIGNMENT_CAPABILITIES}) ac
             WHERE a.school_id=:s AND a.membership_id=:m AND a.active AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())
            UNION SELECT eg.capability_code FROM rbac_exception_grants eg
             WHERE eg.school_id=:s AND eg.membership_id=:m AND eg.active AND eg.valid_from<=now() AND eg.valid_until>now()
        ){ALIAS_EXPANSION}"""), params)

    def holders(self, params):
        return self.connection.execute(text("""SELECT DISTINCT a.membership_id FROM rbac_assignments a
        JOIN school_memberships m ON m.id=a.membership_id AND m.active
        WHERE a.school_id=:s AND a.role_id=:r AND a.active AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())"""), params)

    def sod_rules(self, params):
        return self.connection.execute(text("""SELECT r.code,r.kind,r.effect default_effect,r.school_overridable,r.label,r.description,r.capabilities,r.match_prefix,
            o.effect override_effect,o.reason override_reason,o.updated_at,o.version
          FROM rbac_sod_rules r LEFT JOIN rbac_school_sod_overrides o ON o.rule_code=r.code AND o.school_id=:s ORDER BY r.code"""), params).mappings()

    def revoke_policy(self, params):
        return self.connection.execute(text("""UPDATE rbac_school_role_policies SET active=false, revoked_at=now(), revoked_by_user_id=:u, revoke_reason=:r
            WHERE id=:id AND active"""), params)

    def add_policy(self, params):
        return self.connection.execute(text("""INSERT INTO rbac_school_role_policies(school_id,role_id,capability_code,effect,reason,created_by_user_id,request_id)
            VALUES(:s,:r,:c,:e,:reason,:u,:req)"""), params)

    def remaining_holders(self, params):
        return self.connection.execute(text(f"""SELECT count(DISTINCT a.membership_id) FROM rbac_assignments a
          JOIN rbac_roles r ON r.id=a.role_id AND r.status='ACTIVE'
          JOIN school_memberships m ON m.id=a.membership_id AND m.active=true
          CROSS JOIN LATERAL ({ASSIGNMENT_CAPABILITIES}) ac
          WHERE a.school_id=:sid AND a.active=true AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())
            AND ac.capability_code=:cap"""), params).scalar_one()
