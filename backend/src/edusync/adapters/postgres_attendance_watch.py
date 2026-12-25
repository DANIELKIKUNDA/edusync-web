"""« Élèves à suivre » in PostgreSQL. Only this file speaks SQL for it."""
from __future__ import annotations

from sqlalchemy import text

from edusync.adapters.postgres_parent_register import FIRST_RESPONSIBLE
from edusync.adapters.postgres_report_desk import people_names
from edusync.modules.attendance.domain.family_letter import School
from edusync.modules.attendance.ports.watch import Called, Contact, Family


class PostgresWatchDesk:
    def __init__(self, conn, actor, platform_db):
        self.conn, self.actor, self.platform_db = conn, actor, platform_db

    def _run(self, sql: str, **params):
        return self.conn.execute(text(sql), {"s": str(self.actor.school_id), **params})

    def called(self, class_ids):
        """Marks are counted with the pupil, whatever class he was in that day; one line per pupil."""
        rows = self._run("""WITH d AS (SELECT m.student_id,r.day,bool_and(m.status='ABSENT') AS absent,bool_or(m.status='LATE') AS late
              FROM attendance_marks m JOIN attendance_rolls r ON r.id=m.roll_id JOIN academic_years y ON y.id=r.academic_year_id AND y.status='ACTIVE'
              WHERE r.school_id=:s GROUP BY m.student_id,r.day)
            SELECT st.id,concat_ws(' ',nullif(st.last_name,''),nullif(st.middle_name,''),nullif(st.first_name,'')) AS name,e.class_id,
              array_agg(d.day ORDER BY d.day) AS days,array_agg(d.absent ORDER BY d.day) AS absent,array_agg(d.late ORDER BY d.day) AS late
            FROM d JOIN students st ON st.id=d.student_id AND st.status NOT IN ('ABANDON','TRANSFERRED')
            JOIN enrollments e ON e.student_id=st.id AND e.status IN ('VALIDATED','COMPLETED') AND e.class_id=ANY(CAST(:c AS uuid[]))
            JOIN academic_years y ON y.id=e.academic_year_id AND y.status='ACTIVE'
            WHERE e.school_id=:s GROUP BY st.id,e.class_id HAVING count(*) FILTER (WHERE d.absent OR d.late)>=2""", c=class_ids).mappings()
        return [Called(str(r["id"]), r["name"], str(r["class_id"]), tuple(zip(r["days"], r["absent"], r["late"]))) for r in rows]

    def excuses(self, student_ids):
        return [(str(r[0]), r[1], r[2], r[3]) for r in self._run("""SELECT student_id,starts_on,ends_on,reason FROM attendance_excuses
            WHERE school_id=:s AND removed_at IS NULL AND student_id=ANY(CAST(:p AS uuid[])) ORDER BY created_at DESC""", p=student_ids)]

    def contacts(self, student_ids):
        if not student_ids:
            return {}
        rows = self._run("""SELECT DISTINCT ON (k.student_id) k.student_id,k.contacted_on,k.how,k.note,k.created_by FROM attendance_family_contacts k
            JOIN academic_years y ON y.id=k.academic_year_id AND y.status='ACTIVE'
            WHERE k.school_id=:s AND k.student_id=ANY(CAST(:p AS uuid[])) ORDER BY k.student_id,k.created_at DESC""", p=student_ids).all()
        names = {str(k): v for k, v in people_names(self.platform_db, {str(r[4]) for r in rows}).items()} if rows else {}
        return {str(r[0]): Contact(r[1], r[2], r[3], names.get(str(r[4]))) for r in rows}

    def told(self, student_ids):
        return {str(r[0]): r[1] for r in self._run("""SELECT student_id,CAST(max(created_at) AT TIME ZONE 'Africa/Lubumbashi' AS date) FROM parent_notices
            WHERE school_id=:s AND kind IN ('ABSENCE','LATE') AND student_id=ANY(CAST(:p AS uuid[])) GROUP BY student_id""", p=student_ids)} if student_ids else {}

    def families(self, student_ids):
        if not student_ids:
            return {}
        return {str(r[0]): Family(r[1] or "", r[2] or "", r[3]) for r in self._run(f"""SELECT st.id,coalesce(g.full_name,f.display_name),coalesce(nullif(g.phone,''),f.phone),
              EXISTS(SELECT 1 FROM parent_links l WHERE l.guardian_id=g.id AND l.school_id=st.school_id AND l.withdrawn_at IS NULL)
            FROM students st LEFT JOIN families f ON f.id=st.family_id AND f.school_id=st.school_id {FIRST_RESPONSIBLE}
            WHERE st.school_id=:s AND st.id=ANY(CAST(:p AS uuid[]))""", p=student_ids)}

    def school(self):
        return School(*self._run("SELECT name,coalesce(city,''),coalesce(nullif(trim(phone),''),nullif(trim(contact_phone),''),'') FROM schools WHERE id=:s").one())

    def keep(self, student_id, on, how, note):
        return str(self._run("""INSERT INTO attendance_family_contacts(school_id,academic_year_id,student_id,contacted_on,how,note,created_by)
            SELECT :s,id,:p,:d,:h,:n,:u FROM academic_years WHERE school_id=:s AND status='ACTIVE' RETURNING id""",
                             p=student_id, d=on, h=how, n=note, u=str(self.actor.user_id)).scalar_one())
