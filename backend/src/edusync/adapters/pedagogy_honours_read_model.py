"""The proclaimed lists, the decisions and the pupils of a section, reading side."""
from __future__ import annotations

from sqlalchemy import text


class PostgresHonoursReader:
    def __init__(self, connection, school_id):
        self.connection, self.s = connection, str(school_id)

    def _rows(self, sql: str, **params):
        return self.connection.execute(text(sql), {"s": self.s, **params}).mappings()

    def sections(self, year_id):
        return self._rows("""SELECT s.code,s.label,coalesce(rs.label,s.label) AS official,coalesce(rs.sort_order,500) AS rank,count(c.id)::int AS classes,max(rc.structure) AS structure FROM school_sections s
              JOIN school_classes c ON c.section_id=s.id AND c.academic_year_id=:y AND c.enabled LEFT JOIN pedagogy_class_links l ON l.class_id=c.id LEFT JOIN ref_classes rc ON rc.code=l.ref_class_code
              LEFT JOIN rdc_reference_sections rs ON rs.code=upper(s.code)
             WHERE s.school_id=:s GROUP BY s.code,s.label,rs.label,rs.sort_order ORDER BY coalesce(rs.sort_order,500),s.label""", y=year_id).all()

    def classes(self, year_id, section_code):
        return self._rows("""SELECT c.id,c.label,coalesce(r.label,'') AS level,o.label AS option,rc.cycle,rc.structure,
                 EXISTS(SELECT 1 FROM pedagogy_programmes p WHERE p.school_id=c.school_id AND p.academic_year_id=c.academic_year_id AND p.ref_class_code=l.ref_class_code AND p.status='VALIDATED') AS has_programme
              FROM school_classes c JOIN school_sections s ON s.id=c.section_id LEFT JOIN school_options o ON o.id=c.option_id
              LEFT JOIN pedagogy_class_links l ON l.class_id=c.id LEFT JOIN ref_classes rc ON rc.code=l.ref_class_code LEFT JOIN rdc_reference_classes r ON r.code=upper(c.reference_code)
             WHERE c.school_id=:s AND c.academic_year_id=:y AND c.enabled AND upper(s.code)=:sec ORDER BY rc.level_order NULLS LAST,r.sort_order NULLS LAST,c.label""", y=year_id, sec=section_code).all()

    def proclaimed(self, year_id):
        out: dict = {}
        for r in self._rows("""SELECT upper(s.code) AS section,p.column_code,count(*)::int AS classes FROM pedagogy_proclamations p JOIN school_classes c ON c.id=p.class_id AND c.enabled
              JOIN school_sections s ON s.id=c.section_id WHERE p.school_id=:s AND p.academic_year_id=:y AND p.status='PROCLAIMED' GROUP BY 1,2""", y=year_id):
            out.setdefault(r["section"], {})[r["column_code"]] = r["classes"]
        return out

    def lists(self, year_id, column):
        return {r["class_id"]: r for r in self._rows("""SELECT class_id,snapshot,proclaimed_at FROM pedagogy_proclamations
             WHERE school_id=:s AND academic_year_id=:y AND column_code=:c AND status='PROCLAIMED'""", y=year_id, c=column)}

    def decisions(self, year_id):
        out: dict = {}
        for r in self._rows("SELECT class_id,round,proposals FROM pedagogy_deliberations WHERE school_id=:s AND academic_year_id=:y AND status='APPLIED'", y=year_id):
            out.setdefault(r["class_id"], {})[r["round"]] = r["proposals"]
        return out

    def rolls(self, year_id, section_code):
        out: dict = {}
        for r in self._rows("""SELECT e.class_id,st.id::text AS student_id,concat_ws(' ',st.last_name,nullif(st.middle_name,''),nullif(st.first_name,'')) AS name,
                 CASE WHEN st.gender IN ('F','M') THEN st.gender END AS sex,CASE WHEN st.deceased THEN 'DECEASED' WHEN st.status IN ('ABANDON','TRANSFERRED') THEN st.status END AS left
              FROM enrollments e JOIN students st ON st.id=e.student_id JOIN school_classes c ON c.id=e.class_id JOIN school_sections s ON s.id=c.section_id
             WHERE e.school_id=:s AND e.academic_year_id=:y AND e.status IN ('VALIDATED','COMPLETED') AND upper(s.code)=:sec ORDER BY name""", y=year_id, sec=section_code):
            out.setdefault(r["class_id"], []).append(r)
        return out

    def titulars(self, year_id):
        return {r["class_id"]: str(r["user_id"]) for r in self._rows("""SELECT t.class_id,m.user_id FROM pedagogy_class_titulars t JOIN school_memberships m ON m.id=t.membership_id
             JOIN school_classes c ON c.id=t.class_id WHERE c.school_id=:s AND c.academic_year_id=:y""", y=year_id)}
