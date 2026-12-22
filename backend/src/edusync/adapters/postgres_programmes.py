"""Programmes of the school on PostgreSQL (V2 lot 2): official lines, the classes linked to official classes, the
programmes of the year, their lines and their life (draft → validated → archived).

The route decides; only this adapter speaks SQL (architecture of 20/12/2026). Column names come from fixed constants."""
from __future__ import annotations

from sqlalchemy import text

from edusync.modules.pedagogy.domain.referential import CURRENT_VERSION

LINE_COLS = "course_code,sort_order,source,mandatory,has_exam,calculable,domain,subdomain,max_p1,max_p2,max_ex1,max_p3,max_p4,max_ex2,max_p5,max_p6,max_ex3"


class PostgresProgrammeDesk:
    def __init__(self, connection):
        self.connection = connection

    def _run(self, sql: str, **params):
        return self.connection.execute(text(sql), params)

    # --- the national referential -------------------------------------------------------------------------------------
    def official_lines(self, ref_class: str) -> list[dict]:
        return [dict(r) for r in self._run("""SELECT course_code,sort_order,'OFFICIEL' AS source,mandatory,has_exam,calculable,domain,subdomain,
              max_p1,max_p2,max_ex1,max_p3,max_p4,max_ex2,max_p5,max_p6,max_ex3
            FROM ref_programme_lines WHERE version_code=:v AND class_code=:c ORDER BY sort_order""", v=CURRENT_VERSION, c=ref_class).mappings()]

    def is_national(self, ref_class: str) -> bool:
        return self._run("SELECT 1 FROM ref_programme_lines WHERE class_code=:c LIMIT 1", c=ref_class).first() is not None

    def course_exists(self, course: str) -> bool:
        return self._run("SELECT 1 FROM ref_courses WHERE code=:c", c=course).first() is not None

    def course_label(self, course: str):
        return self._run("SELECT label FROM ref_courses WHERE code=:c", c=course).scalar()

    def search_courses(self, needle: str) -> list[dict]:
        return [dict(r) for r in self._run("""SELECT code,label FROM ref_courses WHERE lower(label) LIKE :q OR lower(code) LIKE :q
            ORDER BY (lower(label) LIKE :start) DESC, label LIMIT 30""", q=needle, start=needle[1:]).mappings().all()]

    # --- the school's classes and programmes of the year ------------------------------------------------------------
    def linked_classes(self, school_id, year_id):
        return self._run("""SELECT rc.code,rc.label,rc.structure,rc.section_code,c.label AS class_label,
              (SELECT count(*) FROM ref_programme_lines l WHERE l.version_code=:v AND l.class_code=rc.code) AS official_lines
            FROM pedagogy_class_links pl JOIN school_classes c ON c.id=pl.class_id JOIN ref_classes rc ON rc.code=pl.ref_class_code
            JOIN ref_sections rs ON rs.code=rc.section_code LEFT JOIN ref_options o ON o.code=rc.option_code
            WHERE pl.school_id=:s AND c.academic_year_id=:y
            ORDER BY rs.sort_order, o.sort_order NULLS FIRST, rc.level_order, c.label""", s=str(school_id), y=str(year_id), v=CURRENT_VERSION).mappings()

    def programmes_of_year(self, school_id, year_id):
        return self._run("""SELECT p.id,p.ref_class_code,p.status,p.validated_at,p.created_at,
              (SELECT count(*) FROM pedagogy_programme_lines l WHERE l.programme_id=p.id) AS lines
            FROM pedagogy_programmes p WHERE p.school_id=:s AND p.academic_year_id=:y AND p.status<>'ARCHIVED'""",
                         s=str(school_id), y=str(year_id)).mappings()

    def programme(self, school_id, programme_id, *, for_update: bool = False):
        return self._run("""SELECT p.id,p.ref_class_code,p.structure,p.status,p.academic_year_id,p.validated_at,p.replaces_id,rc.label,rc.section_code
            FROM pedagogy_programmes p JOIN ref_classes rc ON rc.code=p.ref_class_code WHERE p.id=:id AND p.school_id=:s""" + (" FOR UPDATE OF p" if for_update else ""),
                         id=str(programme_id), s=str(school_id)).mappings().first()

    def labelled_lines(self, programme_id) -> list[dict]:
        return [dict(r) for r in self._run("SELECT " + LINE_COLS + """,k.label FROM pedagogy_programme_lines l JOIN ref_courses k ON k.code=l.course_code
            WHERE l.programme_id=:p ORDER BY l.sort_order""", p=str(programme_id)).mappings()]

    def lines(self, programme_id) -> list[dict]:
        return [dict(r) for r in self._run("SELECT " + LINE_COLS + " FROM pedagogy_programme_lines WHERE programme_id=:p ORDER BY sort_order", p=str(programme_id)).mappings()]

    def line(self, programme_id, course: str):
        return self._run("SELECT source,mandatory FROM pedagogy_programme_lines WHERE programme_id=:p AND course_code=:c", p=str(programme_id), c=course).mappings().first()

    def last_sort_order(self, programme_id) -> int:
        return self._run("SELECT coalesce(max(sort_order),0) FROM pedagogy_programme_lines WHERE programme_id=:p", p=str(programme_id)).scalar()

    def course_order(self, programme_id) -> list[str]:
        return [r[0] for r in self._run("SELECT course_code FROM pedagogy_programme_lines WHERE programme_id=:p ORDER BY sort_order", p=str(programme_id))]

    def line_count(self, programme_id) -> int:
        return self._run("SELECT count(*) FROM pedagogy_programme_lines WHERE programme_id=:p", p=str(programme_id)).scalar()

    # --- writes -------------------------------------------------------------------------------------------------------
    def insert_lines(self, school_id, programme_id, structure: str, lines: list[dict]) -> None:
        for i, line in enumerate(lines, start=1):
            self.connection.execute(text("""INSERT INTO pedagogy_programme_lines(programme_id,school_id,course_code,sort_order,source,mandatory,has_exam,calculable,
                  semester_structure,domain,subdomain,max_p1,max_p2,max_ex1,max_p3,max_p4,max_ex2,max_p5,max_p6,max_ex3)
                VALUES(:p,:s,:course_code,:o,:source,:mandatory,:has_exam,:calculable,:sem,:domain,:subdomain,
                  :max_p1,:max_p2,:max_ex1,:max_p3,:max_p4,:max_ex2,:max_p5,:max_p6,:max_ex3)"""),
                {**line, "p": str(programme_id), "s": str(school_id), "o": i, "sem": structure == "SEMESTRIEL"})

    def adopt_official(self, *, school_id, year_id, ref_class: str, structure: str, user_id):
        return self._run("""INSERT INTO pedagogy_programmes(school_id,academic_year_id,ref_class_code,structure,status,based_on_version,
              created_by,validated_by,validated_at) VALUES(:s,:y,:c,:t,'VALIDATED',:v,:u,:u,now()) RETURNING id""",
                         s=str(school_id), y=str(year_id), c=ref_class, t=structure, v=CURRENT_VERSION, u=str(user_id)).scalar()

    def open_draft(self, *, school_id, year_id, ref_class: str, structure: str, replaces_id, user_id):
        return self._run("""INSERT INTO pedagogy_programmes(school_id,academic_year_id,ref_class_code,structure,based_on_version,replaces_id,created_by)
            VALUES(:s,:y,:c,:t,:v,:r,:u) RETURNING id""", s=str(school_id), y=str(year_id), c=ref_class, t=structure,
                         v=CURRENT_VERSION, r=replaces_id, u=str(user_id)).scalar()

    def set_sort_order(self, programme_id, course: str, order: int) -> None:
        self._run("UPDATE pedagogy_programme_lines SET sort_order=:o WHERE programme_id=:p AND course_code=:c", o=order, p=str(programme_id), c=course)

    def update_line(self, programme_id, course: str, *, mandatory: bool, has_exam: bool, maxima: dict) -> None:
        self._run("""UPDATE pedagogy_programme_lines SET mandatory=:m, has_exam=:e, max_p1=:max_p1, max_p2=:max_p2, max_ex1=:max_ex1,
              max_p3=:max_p3, max_p4=:max_p4, max_ex2=:max_ex2, max_p5=:max_p5, max_p6=:max_p6, max_ex3=:max_ex3
            WHERE programme_id=:p AND course_code=:c""", m=mandatory, e=has_exam, p=str(programme_id), c=course, **maxima)

    def remove_line(self, programme_id, course: str) -> None:
        self._run("DELETE FROM pedagogy_programme_lines WHERE programme_id=:p AND course_code=:c", p=str(programme_id), c=course)

    def validate(self, *, school_id, year_id, ref_class: str, programme_id, user_id):
        """The draft replaces the programme in use (archived, never deleted); returns the archived programme, if any."""
        old = self._run("""UPDATE pedagogy_programmes SET status='ARCHIVED', archived_at=now(), version=version+1
            WHERE school_id=:s AND academic_year_id=:y AND ref_class_code=:c AND status='VALIDATED' RETURNING id""",
                        s=str(school_id), y=str(year_id), c=ref_class).scalar()
        self._run("""UPDATE pedagogy_programmes SET status='VALIDATED', validated_by=:u, validated_at=now(), version=version+1 WHERE id=:id""",
                  u=str(user_id), id=str(programme_id))
        return old

    def discard_draft(self, programme_id) -> None:
        self._run("DELETE FROM pedagogy_programmes WHERE id=:id AND status='DRAFT'", id=str(programme_id))
