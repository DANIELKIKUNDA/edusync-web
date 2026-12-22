"""SQL of router.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text

_SCOPED_SQL = {
    'student': """SELECT 1 FROM enrollments e JOIN school_classes sc ON sc.id=e.class_id AND sc.school_id=e.school_id
                  JOIN school_sections ss ON ss.id=sc.section_id AND ss.school_id=sc.school_id
                  JOIN academic_years y ON y.id=e.academic_year_id AND y.school_id=e.school_id AND y.status='ACTIVE'
                  WHERE e.school_id=:sid AND e.student_id=:eid AND e.status<>'CANCELLED' AND (upper(ss.code)=ANY(:secs) OR upper(sc.code)=ANY(:cls)) LIMIT 1""",
    'family': """SELECT 1 FROM students s JOIN enrollments e ON e.student_id=s.id AND e.school_id=s.school_id
                 JOIN school_classes sc ON sc.id=e.class_id AND sc.school_id=e.school_id JOIN school_sections ss ON ss.id=sc.section_id AND ss.school_id=sc.school_id
                 JOIN academic_years y ON y.id=e.academic_year_id AND y.school_id=e.school_id AND y.status='ACTIVE'
                 WHERE s.school_id=:sid AND s.family_id=:eid AND e.status<>'CANCELLED' AND (upper(ss.code)=ANY(:secs) OR upper(sc.code)=ANY(:cls)) LIMIT 1""",
    'staff': """SELECT 1 FROM staff_assignments a LEFT JOIN school_classes sc ON sc.id=a.class_id AND sc.school_id=a.school_id
                LEFT JOIN school_sections ss ON ss.id=sc.section_id AND ss.school_id=sc.school_id
                WHERE a.school_id=:sid AND a.staff_id=:eid AND a.end_date IS NULL
                  AND ((a.scope_type='SECTION' AND upper(a.scope_value)=ANY(:secs)) OR (a.scope_type='CLASS' AND (upper(a.scope_value)=ANY(:cls) OR upper(ss.code)=ANY(:secs)))) LIMIT 1""",
    'assignment': """SELECT 1 FROM staff_assignments a LEFT JOIN school_classes sc ON sc.id=a.class_id AND sc.school_id=a.school_id
                LEFT JOIN school_sections ss ON ss.id=sc.section_id AND ss.school_id=sc.school_id
                WHERE a.school_id=:sid AND a.id=:eid
                  AND ((a.scope_type='SECTION' AND upper(a.scope_value)=ANY(:secs)) OR (a.scope_type='CLASS' AND (upper(a.scope_value)=ANY(:cls) OR upper(ss.code)=ANY(:secs)))) LIMIT 1""",
}

SCOPED_KINDS = frozenset(_SCOPED_SQL)


class PostgresAuditReadDesk:
    def __init__(self, connection):
        self.connection = connection

    def select_users(self, params):
        return self.connection.execute(text("""SELECT DISTINCT u.id,u.full_name FROM users u JOIN school_memberships m ON m.user_id=u.id
                WHERE m.school_id=:sid AND u.id = ANY(CAST(:ids AS uuid[]))"""), params).all()

    def events(self, params, *, where):
        sql = 'SELECT e.id,e.occurred_at,e.actor_user_id,e.membership_id,e.action,e.entity_type,e.entity_id,e.source,e.result,e.reason,e.correlation_id FROM audit_events e WHERE '+' AND '.join(where)+' ORDER BY e.occurred_at DESC,e.id DESC LIMIT :lim'
        return self.connection.execute(text(sql), params).all()

    def run_entity_visible(self, params, *, kind):
        return self.connection.execute(text(_SCOPED_SQL[kind]), params).first()

    def select_audit_events(self, params):
        return self.connection.execute(text('SELECT e.id,e.occurred_at,e.actor_user_id,e.action,e.source,e.result,e.old_json,e.new_json,e.reason,e.correlation_id FROM audit_events e WHERE e.school_id=:sid AND e.entity_type=:et AND e.entity_id=:eid ORDER BY e.occurred_at DESC LIMIT 300'), params).all()
