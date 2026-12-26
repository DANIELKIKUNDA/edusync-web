"""The incidents a person may see: the right they need, within the scope they hold."""
from __future__ import annotations

from sqlalchemy import text

VISIBLE = """i.school_id=:s AND i.required_capability=ANY(CAST(:caps AS text[])) AND
 (i.scope_type IS NULL OR i.scope_value IS NULL OR
  NOT EXISTS (SELECT 1 FROM rbac_assignments a JOIN rbac_role_capabilities rc ON rc.role_id=a.role_id
    WHERE a.school_id=:s AND a.user_id=:u AND a.active AND rc.capability_code=i.required_capability
      AND EXISTS (SELECT 1 FROM rbac_assignment_scopes x WHERE x.assignment_id=a.id AND x.scope_type=i.scope_type)
      AND NOT EXISTS (SELECT 1 FROM rbac_assignment_scopes x WHERE x.assignment_id=a.id AND x.scope_type=i.scope_type
                      AND upper(x.scope_value)=upper(i.scope_value))))"""
_ACTIONS = {
    "acknowledge": """UPDATE supervision_incidents SET response_status='ACKNOWLEDGED',acknowledged_at=now(),acknowledged_by=:u
              WHERE id=:id AND response_status='NEW'""",
    "start": """UPDATE supervision_incidents SET response_status='IN_PROGRESS',acknowledged_at=coalesce(acknowledged_at,now()),
              acknowledged_by=coalesce(acknowledged_by,CAST(:u AS uuid)) WHERE id=:id AND condition_status='OPEN'""",
    "close": "UPDATE supervision_incidents SET response_status='CLOSED',closed_at=now(),closed_by=:u WHERE id=:id",
}


class PostgresIncidentDesk:
    def __init__(self, connection, actor):
        self.connection, self.who = connection, {"s": str(actor.school_id), "u": str(actor.user_id), "caps": list(actor.permissions)}

    def visible(self, *, state, domain, severity):
        return [dict(r) for r in self.connection.execute(text("SELECT i.* FROM supervision_incidents i WHERE " + VISIBLE + """
          AND (:state='all' OR (:state='active' AND i.condition_status='OPEN') OR (:state='resolved' AND i.condition_status='RESOLVED'))
          AND (CAST(:domain AS text) IS NULL OR i.domain=:domain) AND (CAST(:severity AS text) IS NULL OR i.severity=:severity)
          ORDER BY CASE i.severity WHEN 'CRITICAL' THEN 0 WHEN 'WARNING' THEN 1 ELSE 2 END,i.last_seen_at DESC LIMIT 200"""), {**self.who, "domain": domain, "severity": severity, "state": state}).mappings()]

    def counts(self):
        return dict(self.connection.execute(text("""SELECT count(*) FILTER(WHERE i.condition_status='OPEN') active,
          count(*) FILTER(WHERE i.condition_status='OPEN' AND i.severity='CRITICAL') critical,
          count(*) FILTER(WHERE i.condition_status='OPEN' AND i.response_status='NEW') new
          FROM supervision_incidents i WHERE """ + VISIBLE), self.who).mappings().one())

    def locked(self, incident_id):
        return self.connection.execute(text("SELECT i.id,i.condition_status,i.response_status FROM supervision_incidents i WHERE i.id=:id AND " + VISIBLE + " FOR UPDATE"),
                                       {**self.who, "id": str(incident_id)}).mappings().first()

    def record(self, incident_id, action):
        self.connection.execute(text(_ACTIONS[action]), {"id": str(incident_id), "u": self.who["u"]})
