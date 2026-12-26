"""The platform's audit log on PostgreSQL (append-only: read here, never changed)."""
from __future__ import annotations

from sqlalchemy import text

_FILTER_SQL = """
  FROM audit_events a LEFT JOIN schools s ON s.id=a.school_id LEFT JOIN users u ON u.id=a.actor_user_id
 WHERE (CAST(:action AS text) IS NULL OR a.action=:action)
   AND (CAST(:school AS text) IS NULL OR s.code=upper(:school) OR CAST(a.school_id AS text)=:school)
   AND (CAST(:scope AS text) IS NULL OR (:scope='PLATFORM' AND a.school_id IS NULL) OR (:scope='SCHOOL' AND a.school_id IS NOT NULL))
   AND (CAST(:actor AS text) IS NULL OR u.full_name ILIKE '%'||:actor||'%' OR u.email::text ILIKE '%'||:actor||'%')
   AND (CAST(:result AS text) IS NULL OR a.result=:result)
   AND (CAST(:dfrom AS timestamptz) IS NULL OR a.occurred_at>=:dfrom)
   AND (CAST(:dto AS timestamptz) IS NULL OR a.occurred_at<:dto)
   AND (CAST(:corr AS uuid) IS NULL OR a.correlation_id=:corr)
   AND (CAST(:entity AS uuid) IS NULL OR a.entity_id=:entity)
   AND (CAST(:q AS text) IS NULL
        OR (CAST(:quuid AS uuid) IS NOT NULL AND (a.entity_id=CAST(:quuid AS uuid) OR a.correlation_id=CAST(:quuid AS uuid) OR a.id=CAST(:quuid AS uuid)))
        OR (CAST(:quuid AS uuid) IS NULL AND (
             edusync_search_key(a.action || ' ' || a.entity_type || ' ' || coalesce(a.reason, '')) LIKE '%' || edusync_search_key(CAST(:q AS text)) || '%'
             OR a.actor_user_id IN (SELECT su.id FROM users su
                                     WHERE edusync_search_key(su.full_name || ' ' || su.email::text) LIKE '%' || edusync_search_key(CAST(:q AS text)) || '%'))))
   AND (CAST(:cat AS text) IS NULL OR (:cat='FAILURES' AND a.result<>'SUCCESS') OR (:cat='SECURITY' AND a.entity_type='UserSecurity')
        OR (:cat='PLATFORM' AND a.school_id IS NULL) OR (:cat='SCHOOLS' AND a.school_id IS NOT NULL))
"""


class PostgresPlatformJournal:
    def __init__(self, connection):
        self.connection = connection

    def _run(self, sql, params):
        return self.connection.execute(text(sql), params)

    def page(self, filters, *, newest_first, after, limit):
        position, order = ("<", "DESC") if newest_first else (">", "ASC")
        at, last_id = after or (None, None)
        return [dict(r) for r in self._run("""SELECT a.id,a.occurred_at,a.school_id,s.code school_code,s.name school_name,a.actor_user_id,u.full_name actor,
              a.action,a.entity_type,a.entity_id,a.source,a.result,a.reason,a.correlation_id,(a.old_json IS NOT NULL OR a.new_json IS NOT NULL) has_changes
            """ + _FILTER_SQL + " AND (CAST(:ca AS timestamptz) IS NULL OR (a.occurred_at,a.id)" + position + """(:ca,:cid))
            ORDER BY a.occurred_at """ + order + ",a.id " + order + " LIMIT :lim", {**filters, "ca": at, "cid": last_id, "lim": limit}).mappings()]

    def known_actions(self):
        return [r[0] for r in self._run("SELECT DISTINCT action FROM audit_events ORDER BY 1 LIMIT 500", {})]

    def export(self, filters, limit):
        return self._run("""SELECT a.occurred_at,coalesce(s.code,'PLATEFORME') school,coalesce(u.full_name,'Système') actor,a.action,
              a.entity_type,a.entity_id,a.result,a.source,coalesce(a.reason,'') reason,a.correlation_id
            """ + _FILTER_SQL + " ORDER BY a.occurred_at DESC,a.id DESC LIMIT :lim", {**filters, "lim": limit}).all()

    def event(self, event_id):
        found = self._run("""SELECT a.*, s.code school_code, s.name school_name, u.full_name actor, u.email actor_email
            FROM audit_events a LEFT JOIN schools s ON s.id=a.school_id LEFT JOIN users u ON u.id=a.actor_user_id WHERE a.id=:id""", {"id": str(event_id)}).mappings().first()
        return dict(found) if found else None

    def same_correlation(self, correlation_id, *, except_id):
        return [dict(r) for r in self._run("""SELECT id,occurred_at,action,result FROM audit_events
                WHERE correlation_id=:c AND id<>:id ORDER BY occurred_at LIMIT 20""", {"c": correlation_id, "id": str(except_id)}).mappings()]

    def still_exists(self, event):
        value = lambda key: str(event[key]) if event[key] else None
        return dict(self._run("""SELECT
              EXISTS (SELECT 1 FROM schools WHERE id=CAST(:sid AS uuid)) school_exists,
              EXISTS (SELECT 1 FROM users WHERE id=CAST(:aid AS uuid)) actor_exists,
              EXISTS (SELECT 1 FROM rbac_assignments x JOIN rbac_roles r ON r.id=x.role_id WHERE x.user_id=CAST(:aid AS uuid)
                      AND x.school_id IS NULL AND x.active AND r.level='PLATFORM') actor_is_member,
              EXISTS (SELECT 1 FROM users WHERE id=CAST(:eid AS uuid)) entity_is_user,
              EXISTS (SELECT 1 FROM schools WHERE id=CAST(:eid AS uuid)) entity_is_school,
              EXISTS (SELECT 1 FROM platform_system_notifications WHERE id=CAST(:eid AS uuid)) entity_is_campaign""",
                              {"sid": value("school_id"), "aid": value("actor_user_id"), "eid": value("entity_id")}).mappings().one())
