"""The school's side of the parents' portal (the school's own connection: row security applies)."""
from __future__ import annotations

from sqlalchemy import text

from edusync.adapters.postgres_family_read_model import opening_of
from edusync.modules.parents.ports.school import Guardian

# The first responsible of the family; without one marked, the oldest recorded.
FIRST_RESPONSIBLE = """LEFT JOIN LATERAL (SELECT g.id,g.full_name,coalesce(nullif(g.phone,''),g.normalized_phone) AS phone FROM family_guardians fg
              JOIN guardians g ON g.id=fg.guardian_id AND g.school_id=fg.school_id
              WHERE fg.family_id=st.family_id AND fg.school_id=st.school_id AND fg.active ORDER BY fg.is_primary DESC,fg.created_at,g.id LIMIT 1) g ON true"""
_NAME = "concat_ws(' ',st.last_name,st.middle_name,st.first_name)"


class PostgresParentRegister:
    def __init__(self, conn, school_id, user_id):
        self.conn, self.ids = conn, {"s": str(school_id), "u": str(user_id)}

    def _run(self, sql: str, **params):
        return self.conn.execute(text(sql), {**self.ids, **params})

    def classes(self):
        return [dict(r) for r in self._run(f"""SELECT c.id::text AS id,c.label,upper(sec.code) AS section_code,sec.label AS section_label,count(st.id) AS pupils,
                 count(st.id) FILTER (WHERE EXISTS(SELECT 1 FROM parent_links l WHERE l.guardian_id=g.id AND l.withdrawn_at IS NULL)) AS entered
            FROM school_classes c JOIN school_sections sec ON sec.id=c.section_id JOIN academic_years y ON y.id=c.academic_year_id AND y.status='ACTIVE'
            LEFT JOIN enrollments e ON e.class_id=c.id AND e.status='VALIDATED' LEFT JOIN students st ON st.id=e.student_id AND st.status='ACTIVE' {FIRST_RESPONSIBLE}
            WHERE c.school_id=:s GROUP BY c.id,c.label,sec.code,sec.label HAVING count(st.id)>0 ORDER BY sec.code,c.label""").mappings()]

    def section_of(self, class_id):
        return self._run("""SELECT upper(sec.code) FROM school_classes c JOIN school_sections sec ON sec.id=c.section_id
            WHERE c.id=:c AND c.school_id=:s""", c=class_id).scalar_one_or_none()

    def pupils(self, class_id):
        return [dict(r) for r in self._run(f"""SELECT st.id::text AS student_id,{_NAME} AS name,g.id::text AS guardian_id,g.full_name AS guardian,g.phone,
                 EXISTS(SELECT 1 FROM parent_links l WHERE l.guardian_id=g.id AND l.withdrawn_at IS NULL) AS linked,
                 EXISTS(SELECT 1 FROM parent_codes k WHERE k.guardian_id=g.id AND k.used_at IS NULL AND k.cancelled_at IS NULL AND k.expires_at>now()) AS waiting
            FROM enrollments e JOIN students st ON st.id=e.student_id AND st.status='ACTIVE' {FIRST_RESPONSIBLE}
            WHERE e.school_id=:s AND e.class_id=:c AND e.status='VALIDATED' ORDER BY st.last_name,st.middle_name,st.first_name""", c=class_id).mappings()]

    def guardians(self, class_id, student_ids):
        rows = self._run(f"""SELECT DISTINCT ON (g.id) g.id::text AS id,g.full_name,g.phone,st.last_name,
                 (SELECT array_agg(concat_ws(' ',k.last_name,k.middle_name,k.first_name) ORDER BY k.last_name,k.first_name) FROM students k
                    JOIN family_guardians f ON f.family_id=k.family_id AND f.guardian_id=g.id AND f.active
                    WHERE k.school_id=:s AND k.status='ACTIVE' AND EXISTS(SELECT 1 FROM enrollments e2 JOIN academic_years y ON y.id=e2.academic_year_id AND y.status='ACTIVE'
                                                                          WHERE e2.student_id=k.id AND e2.status='VALIDATED')) AS children
            FROM enrollments e JOIN students st ON st.id=e.student_id AND st.status='ACTIVE' {FIRST_RESPONSIBLE}
            WHERE e.school_id=:s AND e.class_id=:c AND e.status='VALIDATED' AND st.id=ANY(CAST(:p AS uuid[])) AND g.id IS NOT NULL
            ORDER BY g.id,st.last_name""", c=class_id, p=student_ids).mappings().all()
        return [(Guardian(r["id"], r["full_name"], r["phone"]), list(r["children"] or [])) for r in sorted(rows, key=lambda r: r["last_name"])]

    def _cancel_code(self, guardian_id):
        return self._run("UPDATE parent_codes SET cancelled_at=now() WHERE guardian_id=:g AND school_id=:s AND used_at IS NULL AND cancelled_at IS NULL", g=guardian_id).rowcount

    def keep_code(self, guardian, phone, fingerprint, expires_at):
        self._cancel_code(guardian.id)
        return str(self._run("""INSERT INTO parent_codes(school_id,guardian_id,full_name,phone,code_hash,expires_at,created_by)
            VALUES(:s,:g,:n,:p,:h,:e,:u) RETURNING id""", g=guardian.id, n=guardian.full_name, p=phone, h=fingerprint, e=expires_at).scalar_one())

    def withdraw(self, guardian_id, class_id):
        known = self._run("""SELECT 1 FROM family_guardians f JOIN students st ON st.family_id=f.family_id AND st.school_id=f.school_id
            JOIN enrollments e ON e.student_id=st.id WHERE f.guardian_id=:g AND f.school_id=:s AND e.class_id=:c LIMIT 1""", g=guardian_id, c=class_id).first()
        if not known:
            return False
        cancelled = self._cancel_code(guardian_id)
        return bool(self._run("""UPDATE parent_links SET withdrawn_at=now(),withdrawn_by=:u,withdrawn_reason='SCHOOL'
            WHERE guardian_id=:g AND school_id=:s AND withdrawn_at IS NULL""", g=guardian_id).rowcount + cancelled)

    def opening(self):
        return opening_of(self.conn, self.ids["s"])

    def save_opening(self, o):
        self._run("""INSERT INTO parent_portal_settings(school_id,payments,bulletins,attendance,conduct,homework,bulletin_rule,updated_by) VALUES(:s,:p,:b,:a,:c,:h,:r,:u)
            ON CONFLICT(school_id) DO UPDATE SET payments=:p,bulletins=:b,attendance=:a,conduct=:c,homework=:h,bulletin_rule=:r,updated_by=:u,updated_at=now()""",
                  p=o.payments, b=o.bulletins, a=o.attendance, c=o.conduct, h=o.homework, r=o.bulletin_rule)
