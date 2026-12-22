"""First installation on PostgreSQL: transaction-scoped advisory lock, the platform_setup_completion singleton
(irreversible lock, migration 0047) and the creation of the first Manager Système with its PLATFORM scope and audit."""
from __future__ import annotations

from sqlalchemy import text

LOCK = "edusync:platform:first-manager-setup"


class PostgresFirstSetupDesk:
    def __init__(self, connection):
        self.connection = connection

    def lock(self) -> None:
        self.connection.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k,0))"), {"k": LOCK})

    def completed(self) -> bool:
        return self.connection.execute(text("SELECT 1 FROM platform_setup_completion LIMIT 1")).first() is not None

    def email_taken(self, email: str) -> bool:
        return self.connection.execute(text("SELECT 1 FROM users WHERE lower(email)=:e"), {"e": email}).first() is not None

    def manager_role(self):
        row = self.connection.execute(text("SELECT id FROM rbac_roles WHERE code='MANAGER_SYSTEME' AND kind='PLATFORM_STANDARD' AND status='ACTIVE'")).first()
        return None if row is None else row[0]

    def create_first_manager(self, *, email: str, full_name: str, password_hash: str, role_id) -> None:
        conn = self.connection
        user_id = conn.execute(text("""INSERT INTO users(email,full_name,password_hash,active,is_platform_admin,version)
            VALUES(:e,:n,:h,true,true,1) RETURNING id"""), {"e": email, "n": full_name, "h": password_hash}).scalar_one()
        aid = conn.execute(text("""INSERT INTO rbac_assignments(user_id,role_id,school_id,membership_id,active,reason)
            VALUES(:u,:r,NULL,NULL,true,'PLATFORM_FIRST_SETUP') RETURNING id"""), {"u": str(user_id), "r": role_id}).scalar_one()
        conn.execute(text("INSERT INTO rbac_assignment_scopes(assignment_id,scope_type,scope_value) VALUES(:a,'PLATFORM',NULL)"), {"a": aid})
        conn.execute(text("INSERT INTO platform_setup_completion(singleton,manager_user_id,method) VALUES(true,:u,'SETUP_PAGE')"), {"u": str(user_id)})
        conn.execute(text("""INSERT INTO audit_events(action,entity_type,entity_id,actor_user_id,source,new_json,reason)
            VALUES('PLATFORM_FIRST_MANAGER_CREATED','User',:u,:u,'WEB',jsonb_build_object('email',CAST(:e AS text),'method','SETUP_PAGE'),'Première installation')"""),
            {"u": str(user_id), "e": email})
