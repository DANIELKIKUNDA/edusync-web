"""The school's audit journal on PostgreSQL (append-only: read here, never changed)."""
from __future__ import annotations

from sqlalchemy import text

_SCOPED_SQL = {
    'student': """SELECT 1 AS found FROM enrollments e JOIN school_classes sc ON sc.id=e.class_id AND sc.school_id=e.school_id
                  JOIN school_sections ss ON ss.id=sc.section_id AND ss.school_id=sc.school_id
                  JOIN academic_years y ON y.id=e.academic_year_id AND y.school_id=e.school_id AND y.status='ACTIVE'
                  WHERE e.school_id=:sid AND e.student_id=:eid AND e.status<>'CANCELLED' AND (upper(ss.code)=ANY(:secs) OR upper(sc.code)=ANY(:cls)) LIMIT 1""",
    'family': """SELECT 1 AS found FROM students s JOIN enrollments e ON e.student_id=s.id AND e.school_id=s.school_id
                 JOIN school_classes sc ON sc.id=e.class_id AND sc.school_id=e.school_id JOIN school_sections ss ON ss.id=sc.section_id AND ss.school_id=sc.school_id
                 JOIN academic_years y ON y.id=e.academic_year_id AND y.school_id=e.school_id AND y.status='ACTIVE'
                 WHERE s.school_id=:sid AND s.family_id=:eid AND e.status<>'CANCELLED' AND (upper(ss.code)=ANY(:secs) OR upper(sc.code)=ANY(:cls)) LIMIT 1""",
    'staff': """SELECT 1 AS found FROM staff_assignments a LEFT JOIN school_classes sc ON sc.id=a.class_id AND sc.school_id=a.school_id
                LEFT JOIN school_sections ss ON ss.id=sc.section_id AND ss.school_id=sc.school_id
                WHERE a.school_id=:sid AND a.staff_id=:eid AND a.end_date IS NULL
                  AND ((a.scope_type='SECTION' AND upper(a.scope_value)=ANY(:secs)) OR (a.scope_type='CLASS' AND (upper(a.scope_value)=ANY(:cls) OR upper(ss.code)=ANY(:secs)))) LIMIT 1""",
    'assignment': """SELECT 1 AS found FROM staff_assignments a LEFT JOIN school_classes sc ON sc.id=a.class_id AND sc.school_id=a.school_id
                LEFT JOIN school_sections ss ON ss.id=sc.section_id AND ss.school_id=sc.school_id
                WHERE a.school_id=:sid AND a.id=:eid
                  AND ((a.scope_type='SECTION' AND upper(a.scope_value)=ANY(:secs)) OR (a.scope_type='CLASS' AND (upper(a.scope_value)=ANY(:cls) OR upper(ss.code)=ANY(:secs)))) LIMIT 1""",
}

_SELECT = 'SELECT e.id,e.occurred_at,e.actor_user_id,e.membership_id,e.action,e.entity_type,e.entity_id,e.source,e.result,e.reason,e.correlation_id FROM audit_events e WHERE '


class PostgresJournalReader:
    def __init__(self, connection):
        self.connection = connection

    def _rows(self, sql, params):
        return [dict(r) for r in self.connection.execute(text(sql), params).mappings()]

    def names(self, school_id, user_ids):
        """Members of THIS school only (platform connection: the tenant role reads only its own users row)."""
        return {str(r['id']): r['full_name'] for r in self._rows("""SELECT DISTINCT u.id,u.full_name FROM users u JOIN school_memberships m ON m.user_id=u.id
                WHERE m.school_id=:sid AND u.id = ANY(CAST(:ids AS uuid[]))""", {'sid': str(school_id), 'ids': list(user_ids)})}

    def events(self, school_id, wanted, *, after, limit):
        where, p = ['e.school_id=:sid'], {'sid': str(school_id), 'lim': limit}
        for value, condition, name in ((wanted.action, 'e.action=:action', 'action'), (wanted.entity_type, 'e.entity_type=:et', 'et'),
                                       (list(wanted.entity_types), 'e.entity_type = ANY(:ets)', 'ets'),
                                       (wanted.actor_user_id and str(wanted.actor_user_id), 'e.actor_user_id=:uid', 'uid'),
                                       (wanted.date_from, 'e.occurred_at>=:df', 'df'), (wanted.date_to, 'e.occurred_at<=:dt', 'dt')):
            if value:
                where.append(condition); p[name] = value
        if after is not None:
            where.append('(e.occurred_at,e.id) < (:cursor_at,:cursor_id)'); p['cursor_at'], p['cursor_id'] = after[0], str(after[1])
        return self._rows(_SELECT + ' AND '.join(where) + ' ORDER BY e.occurred_at DESC,e.id DESC LIMIT :lim', p)

    def within(self, school_id, reach, entity_id):
        return bool(self._rows(_SCOPED_SQL[reach.kind], {'sid': str(school_id), 'eid': str(entity_id), 'secs': list(reach.sections), 'cls': list(reach.classes)}))

    def history(self, school_id, entity_type, entity_id):
        return self._rows('SELECT e.id,e.occurred_at,e.actor_user_id,e.action,e.source,e.result,e.old_json,e.new_json,e.reason,e.correlation_id FROM audit_events e WHERE e.school_id=:sid AND e.entity_type=:et AND e.entity_id=:eid ORDER BY e.occurred_at DESC LIMIT 300',
                          {'sid': str(school_id), 'et': entity_type, 'eid': str(entity_id)})
