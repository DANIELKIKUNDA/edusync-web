"""The roll calls read for the conduct, in PostgreSQL."""
from __future__ import annotations

from sqlalchemy import text

from edusync.adapters.postgres_attendance import PostgresRegister
from edusync.adapters.postgres_conduct import PostgresConductDesk
from edusync.modules.attendance.domain.conduct import ABSENCE, LATE, Missed
from edusync.modules.attendance.ports.conduct import Price
from edusync.modules.pedagogy.domain.conduct import DEFAULT_RULES, DEFAULT_SETTINGS

ABSENCE_RULE = "ABSENCE"


class PostgresCallsForConduct:
    def __init__(self, conn, actor):
        self.conn, self.school_id = conn, actor.school_id
        self.register = PostgresRegister(conn, actor, None)
        settings = PostgresConductDesk(conn).settings(actor.school_id) or DEFAULT_SETTINGS
        self.codes = {ABSENCE_RULE: ABSENCE, settings["late_rule_code"]: LATE}

    def _run(self, sql: str, **params):
        return self.conn.execute(text(sql), {"s": str(self.school_id), "y": self.register.year()["id"], **params})

    def days(self):
        return self.register.days()

    def scale(self):
        rows = PostgresConductDesk(self.conn).rules(self.school_id)
        rules = [Price(r["code"], r["label"], r["points"]) for r in rows] or [Price(r.code, r.label, r.points) for r in DEFAULT_RULES]
        return {self.codes[r.code]: r for r in rules if r.code in self.codes and r.points < 0}

    def missed(self, class_ids, since, until):
        return [Missed(str(r[0]), str(r[1]), r[2], r[3], r[4]) for r in self._run(
            """SELECT m.student_id,e.class_id,r.day,bool_and(m.status='ABSENT'),bool_or(m.status='LATE')
               FROM enrollments e JOIN attendance_marks m ON m.student_id=e.student_id AND m.school_id=e.school_id
               JOIN attendance_rolls r ON r.id=m.roll_id AND r.academic_year_id=e.academic_year_id
               WHERE e.school_id=:s AND e.academic_year_id=:y AND e.class_id=ANY(CAST(:c AS uuid[])) AND e.status IN ('VALIDATED','COMPLETED')
                 AND r.day BETWEEN :a AND :b
               GROUP BY 1,2,3 HAVING bool_or(m.status<>'PRESENT')""", c=class_ids, a=since, b=until)]

    def excused(self, student_ids, since, until):
        return [(e["student_id"], e["starts_on"], e["ends_on"]) for e in self.register.excuses(since, until, student_ids)]

    def reported(self, student_ids, since, until):
        return {(str(r[0]), r[1], self.codes[r[2]]) for r in self._run(
            """SELECT student_id,occurred_on,rule_code FROM pedagogy_conduct_facts WHERE school_id=:s AND academic_year_id=:y AND cancelled_at IS NULL
                 AND origin='MEMBER' AND student_id=ANY(CAST(:p AS uuid[])) AND rule_code=ANY(:r) AND occurred_on BETWEEN :a AND :b""",
            p=student_ids, r=list(self.codes), a=since, b=until)}

    def classes_of(self, structure):
        return [str(r[0]) for r in self._run("""SELECT c.id FROM school_classes c JOIN pedagogy_class_links l ON l.class_id=c.id JOIN ref_classes rc ON rc.code=l.ref_class_code
            WHERE c.school_id=:s AND c.academic_year_id=:y AND rc.structure=:t""", t=structure)]

    def write(self, period, fact, price):
        self._run("""INSERT INTO pedagogy_conduct_facts(school_id,academic_year_id,class_id,student_id,period_code,rule_code,rule_label,points,occurred_on,origin)
            VALUES(:s,:y,:c,:p,:per,:r,:l,:pts,:d,'ATTENDANCE')""",
                  c=fact.class_id, p=fact.student_id, per=period, r=price.code, l=price.label, pts=price.points, d=fact.day)

    def withdraw(self, class_ids, period, reason):
        self._run("""UPDATE pedagogy_conduct_facts SET cancelled_at=now(),cancel_reason=:r WHERE school_id=:s AND academic_year_id=:y AND period_code=:per
            AND origin='ATTENDANCE' AND cancelled_at IS NULL AND class_id=ANY(CAST(:c AS uuid[]))""", c=class_ids, per=period, r=reason)
