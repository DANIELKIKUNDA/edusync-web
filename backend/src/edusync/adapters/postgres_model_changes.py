"""« Le bulletin de cette année est arrivé » on PostgreSQL: the drafts of a new State bulletin, their lines, the marks
they convert, the programme they replace and what other schools reported (V2 lot 4c).

The route decides; only this adapter speaks SQL (architecture of 20/12/2026). Column names come from fixed constants:
no user value is ever formatted into a statement."""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy import text

from edusync.modules.pedagogy.domain.referential import MAX_KEYS

COLS = "course_code,sort_order,source,mandatory,has_exam,calculable,taught," + ",".join(MAX_KEYS)
_MAX, _MAXP = ",".join(MAX_KEYS), ",".join(":" + k for k in MAX_KEYS)
SQL_CHANGE_LINES = "SELECT " + COLS + " FROM pedagogy_model_change_lines WHERE change_id=:v ORDER BY sort_order"
SQL_PROGRAMME_LINES = "SELECT " + COLS + " FROM pedagogy_programme_lines WHERE programme_id=:v ORDER BY sort_order"
SQL_COPY_PROGRAMME = ("INSERT INTO pedagogy_model_change_lines(change_id,school_id," + COLS + ") SELECT :c,school_id,course_code,sort_order,"
                      "CASE WHEN source='ECOLE' THEN 'AJOUT_ETAT' ELSE source END,mandatory,has_exam,calculable,taught," + _MAX
                      + " FROM pedagogy_programme_lines WHERE programme_id=:p")
SQL_ADD_LINE = ("INSERT INTO pedagogy_model_change_lines(change_id,school_id,course_code,sort_order,source,mandatory,has_exam,calculable,taught,"
                + _MAX + ") VALUES(:c,:s,:k,:o,:src,true,:e,:calc,:t," + _MAXP + ")")
SQL_NEW_PROGRAMME_LINE = ("INSERT INTO pedagogy_programme_lines(programme_id,school_id,course_code,sort_order,source,mandatory,has_exam,calculable,taught,"
                          "semester_structure,domain,subdomain," + _MAX + ") VALUES(:p,:s,:k,:o,:src,:m,:e,:calc,:t,:sem,:d,:sd," + _MAXP + ")")


class PostgresModelChangeDesk:
    def __init__(self, connection):
        self.connection = connection

    def _run(self, sql: str, **params):
        return self.connection.execute(text(sql), params)

    # --- reads ------------------------------------------------------------------------------------------------------------
    def locked_change(self, school_id, change_id):
        return self._run("""SELECT c.*, rc.label, rc.section_code, rc.structure FROM pedagogy_model_changes c
            JOIN ref_classes rc ON rc.code=c.ref_class_code WHERE c.id=:id AND c.school_id=:s FOR UPDATE OF c""",
                         id=str(change_id), s=str(school_id)).mappings().first()

    def change_lines(self, change_id) -> list[dict]:
        return [dict(r) for r in self._run(SQL_CHANGE_LINES, v=str(change_id)).mappings()]

    def programme_lines(self, programme_id) -> list[dict]:
        return [dict(r) for r in self._run(SQL_PROGRAMME_LINES, v=str(programme_id)).mappings()]

    def class_grades(self, school_id, academic_year_id, ref_class_code) -> list[dict]:
        return [dict(r) for r in self._run("""SELECT g.id,g.course_code,g.period_code,g.status,g.value,g.max_value,g.version
            FROM pedagogy_grades g JOIN pedagogy_class_links k ON k.class_id=g.class_id
            WHERE g.school_id=:s AND g.academic_year_id=:y AND k.ref_class_code=:c""",
            s=str(school_id), y=str(academic_year_id), c=ref_class_code).mappings()]

    def course_labels(self) -> dict:
        return dict(self._run("SELECT code,label FROM ref_courses").all())

    def course_exists(self, course: str) -> bool:
        return self._run("SELECT 1 FROM ref_courses WHERE code=:c", c=course).first() is not None

    def year_label(self, academic_year_id):
        return self._run("SELECT label FROM academic_years WHERE id=:y", y=str(academic_year_id)).scalar()

    def suggestions(self, ref_class_code: str, year_label: str, school_id) -> list:
        return self._run("SELECT * FROM pedagogy_model_suggestions(:c, :y, :s)", c=ref_class_code, y=year_label, s=str(school_id)).all()

    def changes_of_year(self, school_id, academic_year_id):
        return self._run("""SELECT c.id,c.ref_class_code,rc.label,rc.section_code,c.status,c.origin,c.opened_at,c.decided_at,c.summary,
              mo.user_id AS opened_by_user, md.user_id AS decided_by_user
            FROM pedagogy_model_changes c JOIN ref_classes rc ON rc.code=c.ref_class_code
            LEFT JOIN school_memberships mo ON mo.id=c.opened_by
            LEFT JOIN school_memberships md ON md.id=c.decided_by
            WHERE c.school_id=:s AND c.academic_year_id=:y ORDER BY c.opened_at DESC""", s=str(school_id), y=str(academic_year_id)).mappings().all()

    def titular_ref_classes(self, school_id, membership_id, academic_year_id) -> set[str]:
        """The official classes of the school classes this member is titular of, this year."""
        return {r[0] for r in self._run("""SELECT DISTINCT pl.ref_class_code FROM pedagogy_class_titulars t
            JOIN school_classes c ON c.id=t.class_id JOIN pedagogy_class_links pl ON pl.class_id=t.class_id AND pl.school_id=t.school_id
            WHERE t.school_id=:s AND t.membership_id=:m AND c.academic_year_id=:y""",
            s=str(school_id), m=str(membership_id), y=str(academic_year_id)).all()}

    def open_draft(self, school_id, academic_year_id, ref_class_code):
        return self._run("""SELECT id FROM pedagogy_model_changes WHERE school_id=:s AND academic_year_id=:y AND ref_class_code=:c
            AND status='DRAFT'""", s=str(school_id), y=str(academic_year_id), c=ref_class_code).scalar()

    def line_exists(self, change_id, course: str) -> bool:
        return self._run("SELECT 1 FROM pedagogy_model_change_lines WHERE change_id=:c AND course_code=:k", c=str(change_id), k=course).first() is not None

    def last_sort_order(self, change_id) -> int:
        return self._run("SELECT coalesce(max(sort_order),0) FROM pedagogy_model_change_lines WHERE change_id=:c", c=str(change_id)).scalar()

    def course_order(self, change_id) -> list[str]:
        return [r[0] for r in self._run("SELECT course_code FROM pedagogy_model_change_lines WHERE change_id=:c ORDER BY sort_order", c=str(change_id)).all()]

    def taught_courses(self, change_id) -> dict:
        return {r[0]: r[1] for r in self._run("SELECT course_code,taught FROM pedagogy_model_change_lines WHERE change_id=:c", c=str(change_id)).all()}

    def locked_programme_in_use(self, school_id, academic_year_id, ref_class_code):
        return self._run("""SELECT id FROM pedagogy_programmes WHERE school_id=:s AND academic_year_id=:y AND ref_class_code=:c
            AND status='VALIDATED' FOR UPDATE""", s=str(school_id), y=str(academic_year_id), c=ref_class_code).scalar()

    def official_domains(self, ref_class_code) -> dict:
        return {r[0]: (r[1], r[2]) for r in self._run("SELECT course_code,domain,subdomain FROM ref_programme_lines WHERE class_code=:c", c=ref_class_code).all()}

    # --- the draft --------------------------------------------------------------------------------------------------------
    def create_draft(self, *, school_id, academic_year_id, ref_class_code, from_programme_id, membership_id):
        cid = self._run("""INSERT INTO pedagogy_model_changes(school_id,academic_year_id,ref_class_code,from_programme_id,opened_by)
            VALUES(:s,:y,:c,:p,:m) RETURNING id""", s=str(school_id), y=str(academic_year_id), c=ref_class_code, p=from_programme_id,
                        m=str(membership_id)).scalar()
        self._run(SQL_COPY_PROGRAMME, c=str(cid), p=from_programme_id)
        return cid

    def update_line(self, params: dict) -> None:
        self.connection.execute(text("""UPDATE pedagogy_model_change_lines SET has_exam=:e, taught=:t, calculable=:t, max_p1=:max_p1, max_p2=:max_p2,
              max_ex1=:max_ex1, max_p3=:max_p3, max_p4=:max_p4, max_ex2=:max_ex2, max_p5=:max_p5, max_p6=:max_p6, max_ex3=:max_ex3
            WHERE change_id=:c AND course_code=:k"""), params)

    def add_line(self, params: dict) -> None:
        self.connection.execute(text(SQL_ADD_LINE), params)

    def remove_line(self, change_id, course: str) -> int:
        return self._run("DELETE FROM pedagogy_model_change_lines WHERE change_id=:c AND course_code=:k", c=str(change_id), k=course).rowcount

    def set_sort_order(self, change_id, course: str, order: int) -> None:
        self._run("UPDATE pedagogy_model_change_lines SET sort_order=:o WHERE change_id=:c AND course_code=:k", o=order, c=str(change_id), k=course)

    def clear_lines(self, change_id) -> None:
        self._run("DELETE FROM pedagogy_model_change_lines WHERE change_id=:c", c=str(change_id))

    def mark_shared(self, change_id) -> None:
        self._run("UPDATE pedagogy_model_changes SET origin='SHARED', version=version+1 WHERE id=:c", c=str(change_id))

    def cancel(self, change_id, membership_id) -> None:
        self._run("""UPDATE pedagogy_model_changes SET status='CANCELLED', decided_by=:m, decided_at=now(), version=version+1 WHERE id=:c""",
                  m=str(membership_id), c=str(change_id))

    # --- applying ---------------------------------------------------------------------------------------------------------
    def convert_mark(self, *, school_id, change_id, membership_id, cv) -> bool:
        """The mark converted with the parent's formula, its old value kept in the history and the conversion traced;
        False when a teacher changed it in the meantime."""
        done = self._run("""UPDATE pedagogy_grades SET value=:v, max_value=:mx, version=version+1 WHERE id=:g AND value=:old AND max_value=:omx""",
                         v=cv.new_value, mx=cv.new_max, g=cv.grade_id, old=cv.old_value, omx=cv.old_max).rowcount
        if not done:
            return False
        self._run("""INSERT INTO pedagogy_grade_history(school_id,grade_id,old_status,old_value,new_status,new_value,changed_by,source)
            VALUES(:s,:g,'NOTE',:ov,'NOTE',:nv,:m,'CONVERSION')""", s=str(school_id), g=cv.grade_id, ov=cv.old_value, nv=cv.new_value, m=str(membership_id))
        self._run("""INSERT INTO pedagogy_grade_conversions(school_id,change_id,grade_id,old_value,old_max,new_value,new_max)
            VALUES(:s,:c,:g,:ov,:om,:nv,:nm)""", s=str(school_id), c=str(change_id), g=cv.grade_id, ov=cv.old_value, om=cv.old_max, nv=cv.new_value, nm=cv.new_max)
        return True

    def set_grade_maximum(self, grade_id, new_max: int) -> None:
        self._run("UPDATE pedagogy_grades SET max_value=:mx, version=version+1 WHERE id=:g", mx=new_max, g=str(grade_id))

    def archive_programme(self, programme_id) -> None:
        self._run("UPDATE pedagogy_programmes SET status='ARCHIVED', archived_at=now(), version=version+1 WHERE id=:p", p=str(programme_id))

    def create_programme(self, *, school_id, academic_year_id, ref_class_code, structure, based_on_version, replaces_id, user_id):
        return self._run("""INSERT INTO pedagogy_programmes(school_id,academic_year_id,ref_class_code,structure,status,based_on_version,replaces_id,
              created_by,validated_by,validated_at) VALUES(:s,:y,:c,:t,'VALIDATED',:v,:r,:u,:u,now()) RETURNING id""",
            s=str(school_id), y=str(academic_year_id), c=ref_class_code, t=structure, v=based_on_version, r=str(replaces_id), u=str(user_id)).scalar()

    def add_programme_line(self, params: dict) -> None:
        self.connection.execute(text(SQL_NEW_PROGRAMME_LINE), params)

    def mark_applied(self, *, change_id, programme_id, membership_id, summary: dict) -> None:
        self._run("""UPDATE pedagogy_model_changes SET status='APPLIED', to_programme_id=:p, decided_by=:m, decided_at=now(), summary=CAST(:sm AS jsonb),
            version=version+1 WHERE id=:c""", p=str(programme_id), m=str(membership_id), sm=json.dumps(summary), c=str(change_id))

    def report(self, *, school_id, change_id, ref_class_code, school_year: str, signature: str, lines: list[dict[str, Any]]) -> None:
        """What the other schools will see: the lines of this bulletin, never who reported it."""
        self._run("""INSERT INTO pedagogy_model_reports(school_id,change_id,ref_class_code,school_year,signature,lines)
            VALUES(:s,:c,:r,:y,:sig,CAST(:l AS jsonb))""", s=str(school_id), c=str(change_id), r=ref_class_code, y=school_year,
                  sig=signature, l=json.dumps(lines))
