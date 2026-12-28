"""Homework on PostgreSQL: the desk of one teacher, and what the parents of a class read."""
from __future__ import annotations

from sqlalchemy import text

IN_PROGRESS = "JOIN school_classes c ON c.id=h.class_id JOIN academic_years y ON y.id=c.academic_year_id AND y.status='ACTIVE'"


class PostgresHomework:
    def __init__(self, conn, school_id, membership_id):
        self.conn, self.ids = conn, {"s": str(school_id), "m": str(membership_id)}

    def _run(self, sql: str, **params):
        return self.conn.execute(text(sql), {**self.ids, **params})

    def mine(self, since):
        return [dict(r) for r in self._run(f"""SELECT h.id::text AS id,h.class_id::text AS class_id,h.course_code,k.label AS course_label,h.body,h.given_on,h.due_on
            FROM pedagogy_homework h {IN_PROGRESS} JOIN ref_courses k ON k.code=h.course_code
            WHERE h.school_id=:s AND h.membership_id=:m AND h.withdrawn_at IS NULL AND h.given_on>=:since ORDER BY h.due_on DESC,h.created_at DESC""", since=since).mappings()]

    def teaches(self, class_id, course_code):
        return self._run("""SELECT 1 FROM pedagogy_teaching_assignments a JOIN school_classes c ON c.id=a.class_id JOIN academic_years y ON y.id=c.academic_year_id AND y.status='ACTIVE'
            WHERE a.school_id=:s AND a.membership_id=:m AND a.class_id=:c AND a.course_code=:k""", c=class_id, k=course_code).first() is not None

    def add(self, h):
        return str(self._run("""INSERT INTO pedagogy_homework(school_id,class_id,course_code,body,given_on,due_on,membership_id) VALUES(:s,:c,:k,:b,:g,:d,:m) RETURNING id""",
                             c=h.class_id, k=h.course_code, b=h.body, g=h.given_on, d=h.due_on).scalar_one())

    def withdraw(self, homework_id):
        return self._run("""UPDATE pedagogy_homework SET withdrawn_at=coalesce(withdrawn_at,now()) WHERE school_id=:s AND membership_id=:m AND id=:h""", h=homework_id).rowcount > 0


def homework_of_class(conn, school_id, class_id, since) -> list[dict]:
    return [dict(r) for r in conn.execute(text(f"""SELECT k.label AS course,h.body,h.given_on,h.due_on FROM pedagogy_homework h {IN_PROGRESS} JOIN ref_courses k ON k.code=h.course_code
        WHERE h.school_id=:s AND h.class_id=:c AND h.withdrawn_at IS NULL AND h.due_on>=:since ORDER BY h.due_on,k.label,h.created_at"""),
                                                {"s": str(school_id), "c": str(class_id), "since": since}).mappings()]
