"""The national referential and the links « class of the school → official class » on PostgreSQL (V2 lot 1).

The route decides (rights, scope, suggestions); only this adapter speaks SQL (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text

from edusync.modules.pedagogy.domain.referential import CURRENT_VERSION, MAX_KEYS

LINE_MAXIMA = "l.max_p1,l.max_p2,l.max_ex1,l.max_p3,l.max_p4,l.max_ex2,l.max_p5,l.max_p6,l.max_ex3"
assert LINE_MAXIMA == ",".join("l." + k for k in MAX_KEYS)


class PostgresClassLinkDesk:
    def __init__(self, connection):
        self.connection = connection

    def _run(self, sql: str, **params):
        return self.connection.execute(text(sql), params)

    # --- the national referential -------------------------------------------------------------------------------------
    def version(self):
        return self._run("SELECT code,reference_year,published_on FROM ref_programme_versions WHERE code=:v", v=CURRENT_VERSION).mappings().first()

    def sections(self):
        return self._run("SELECT code,label FROM ref_sections ORDER BY sort_order").mappings().all()

    def options(self):
        return self._run("SELECT code,sigle,label,option_group FROM ref_options ORDER BY sort_order").mappings().all()

    def official_classes(self):
        return self._run("""SELECT c.code,c.label,c.section_code,c.option_code,c.cycle,c.structure,c.level_order,
              (SELECT count(*) FROM ref_programme_lines l WHERE l.version_code=:v AND l.class_code=c.code) AS courses
            FROM ref_classes c JOIN ref_sections s ON s.code=c.section_code LEFT JOIN ref_options o ON o.code=c.option_code
            ORDER BY s.sort_order, o.sort_order NULLS FIRST, c.level_order""", v=CURRENT_VERSION).mappings().all()

    def official_class(self, code: str):
        return self._run("""SELECT c.code,c.label,c.section_code,c.cycle,c.structure,o.code AS option_code,o.sigle,o.label AS option_label,o.option_group
            FROM ref_classes c LEFT JOIN ref_options o ON o.code=c.option_code WHERE c.code=:c""", c=code).mappings().first()

    def official_lines(self, code: str):
        return self._run("SELECT l.sort_order,l.course_code,k.label,l.domain,l.subdomain,l.mandatory,l.has_exam,l.calculable,"
                         + LINE_MAXIMA + """ FROM ref_programme_lines l JOIN ref_courses k ON k.code=l.course_code
            WHERE l.version_code=:v AND l.class_code=:c ORDER BY l.sort_order""", v=CURRENT_VERSION, c=code).mappings().all()

    def option_sigles(self) -> set[str]:
        return {r[0] for r in self._run("SELECT sigle FROM ref_options")}

    def official_codes(self) -> set[str]:
        return {r[0] for r in self._run("SELECT code FROM ref_classes")}

    def official_labels(self) -> dict[str, tuple]:
        """{code: (label, number of programme lines)}."""
        return {r[0]: (r[1], r[2]) for r in self._run(
            "SELECT c.code,c.label,(SELECT count(*) FROM ref_programme_lines l WHERE l.version_code=:v AND l.class_code=c.code) FROM ref_classes c",
            v=CURRENT_VERSION)}

    def official_exists(self, code: str) -> bool:
        return self._run("SELECT 1 FROM ref_classes WHERE code=:c", c=code).first() is not None

    # --- the school's classes and their links -------------------------------------------------------------------------
    def school_classes(self, school_id, class_id=None):
        """Enabled classes of the active year (or one class by id), 7e/8e EB before the humanities."""
        return self._run("""SELECT c.id,c.code,c.label,c.reference_code,s.code AS section_code,s.label AS section_label,
              o.code AS option_code,o.label AS option_label,l.ref_class_code,l.linked_at,l.version AS link_version,rc.label AS ref_label,
              (SELECT count(*) FROM ref_programme_lines pl WHERE pl.version_code=:v AND pl.class_code=l.ref_class_code) AS ref_courses
            FROM school_classes c JOIN academic_years y ON y.id=c.academic_year_id JOIN school_sections s ON s.id=c.section_id
            LEFT JOIN school_options o ON o.id=c.option_id LEFT JOIN pedagogy_class_links l ON l.class_id=c.id
            LEFT JOIN ref_classes rc ON rc.code=l.ref_class_code
            WHERE c.school_id=:s AND (CASE WHEN CAST(:id AS uuid) IS NULL THEN y.status='ACTIVE' AND c.enabled ELSE c.id=CAST(:id AS uuid) END)
            ORDER BY s.code, (c.reference_code LIKE 'H%') NULLS LAST, c.reference_code NULLS LAST, c.code""",
                         s=str(school_id), id=str(class_id) if class_id else None, v=CURRENT_VERSION).mappings().all()

    def link(self, school_id, class_id, code: str, user_id, *, replace: bool = True) -> None:
        """replace=False keeps a link already there (accepting the suggestions is safe to repeat)."""
        conflict = ("DO UPDATE SET ref_class_code=EXCLUDED.ref_class_code, linked_by=EXCLUDED.linked_by, linked_at=now(), "
                    "version=pedagogy_class_links.version+1" if replace else "DO NOTHING")
        self._run("""INSERT INTO pedagogy_class_links(class_id,school_id,ref_class_code,linked_by)
            VALUES(:id,:s,:c,:u) ON CONFLICT (class_id) """ + conflict, id=str(class_id), s=str(school_id), c=code, u=str(user_id))

    def unlink(self, school_id, class_id) -> None:
        self._run("DELETE FROM pedagogy_class_links WHERE class_id=:id AND school_id=:s", id=str(class_id), s=str(school_id))
