"""SQL of router.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text

VISIBLE = """i.school_id=:s AND i.required_capability=ANY(CAST(:caps AS text[])) AND
 (i.scope_type IS NULL OR i.scope_value IS NULL OR
  NOT EXISTS (SELECT 1 FROM rbac_assignments a JOIN rbac_role_capabilities rc ON rc.role_id=a.role_id
    WHERE a.school_id=:s AND a.user_id=:u AND a.active AND rc.capability_code=i.required_capability
      AND EXISTS (SELECT 1 FROM rbac_assignment_scopes x WHERE x.assignment_id=a.id AND x.scope_type=i.scope_type)
      AND NOT EXISTS (SELECT 1 FROM rbac_assignment_scopes x WHERE x.assignment_id=a.id AND x.scope_type=i.scope_type
                      AND upper(x.scope_value)=upper(i.scope_value))))"""


class PostgresAlertsAdminDesk:
    def __init__(self, connection):
        self.connection = connection

    def select_supervision_incidents(self, params):
        return self.connection.execute(text("SELECT i.* FROM supervision_incidents i WHERE " + VISIBLE + """
          AND (:state='all' OR (:state='active' AND i.condition_status='OPEN') OR (:state='resolved' AND i.condition_status='RESOLVED'))
          AND (CAST(:domain AS text) IS NULL OR i.domain=:domain) AND (CAST(:severity AS text) IS NULL OR i.severity=:severity)
          ORDER BY CASE i.severity WHEN 'CRITICAL' THEN 0 WHEN 'WARNING' THEN 1 ELSE 2 END,i.last_seen_at DESC LIMIT 200"""), params).mappings().all()

    def count_supervision_incidents(self, params):
        return self.connection.execute(text("""SELECT count(*) FILTER(WHERE i.condition_status='OPEN') active,
          count(*) FILTER(WHERE i.condition_status='OPEN' AND i.severity='CRITICAL') critical,
          count(*) FILTER(WHERE i.condition_status='OPEN' AND i.response_status='NEW') new
          FROM supervision_incidents i WHERE """ + VISIBLE), params).mappings().one()

    def select_supervision_incidents_2(self, params):
        return self.connection.execute(text("SELECT i.id,i.condition_status,i.response_status FROM supervision_incidents i WHERE i.id=:id AND " + VISIBLE + " FOR UPDATE"), params).mappings().first()

    def update_supervision_incidents(self, params):
        return self.connection.execute(text("""UPDATE supervision_incidents SET response_status='ACKNOWLEDGED',acknowledged_at=now(),acknowledged_by=:u
              WHERE id=:id AND response_status='NEW'"""), params)

    def update_supervision_incidents_2(self, params):
        return self.connection.execute(text("""UPDATE supervision_incidents SET response_status='IN_PROGRESS',acknowledged_at=coalesce(acknowledged_at,now()),
              acknowledged_by=coalesce(acknowledged_by,CAST(:u AS uuid)) WHERE id=:id AND condition_status='OPEN'"""), params)

    def update_supervision_incidents_3(self, params):
        return self.connection.execute(text("UPDATE supervision_incidents SET response_status='CLOSED',closed_at=now(),closed_by=:u WHERE id=:id"), params)
