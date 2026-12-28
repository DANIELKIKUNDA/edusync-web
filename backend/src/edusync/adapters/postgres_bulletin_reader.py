"""What the bulletins are filled from, on PostgreSQL."""
from __future__ import annotations

from datetime import date

from edusync.adapters.exam_frame_read_model import PostgresExamFrameReader
from edusync.adapters.postgres_attendance_conduct import PostgresCallsForConduct
from edusync.adapters.postgres_pedagogy_bulletins import PostgresBulletinsDesk
from edusync.adapters.postgres_pedagogy_calendar import PostgresCalendarReader
from edusync.modules.attendance.application.conduct import ConductFromCalls
from edusync.modules.pedagogy.application.class_results import PeriodQueries
from edusync.modules.pedagogy.domain import conduct as cd
from edusync.modules.pedagogy.domain.bulletin import SchoolHeader
from edusync.modules.pedagogy.domain.referential import CURRENT_VERSION
from edusync.shared.application.context import ActorContext

MAXIMA = ("max_p1", "max_p2", "max_ex1", "max_p3", "max_p4", "max_ex2", "max_p5", "max_p6", "max_ex3")


class PostgresBulletinReader:
    def __init__(self, conn, actor: ActorContext, today: date):
        self.conn, self.actor, self.today = conn, actor, today
        self.s, self.desk = str(actor.school_id), PostgresBulletinsDesk(conn)

    def conduct(self, class_id, year_id, structure, periods):
        """The computed conduct (points licence, lot 3a), with what the roll call takes off while a period is open."""
        periods, ids = list(periods), {"s": self.s, "y": str(year_id)}
        settings = dict(self.desk.conduct_settings({"s": self.s}) or cd.DEFAULT_SETTINGS)
        facts: dict[tuple[str, str], list[dict]] = {}
        for f in self.desk.conduct_facts({**ids, "c": str(class_id), "p": periods}):
            facts.setdefault((str(f["student_id"]), f["period_code"]), []).append({"code": f["rule_code"], "points": f["points"]})
        states = PeriodQueries(PostgresCalendarReader(self.conn, self.actor.school_id)).states(year_id, structure, self.today)
        for f in ConductFromCalls(PostgresCallsForConduct(self.conn, self.actor), states, self.today).open_facts(str(class_id)):
            if f["period"] in periods:
                facts.setdefault((f["student_id"], f["period"]), []).append({"code": f["code"], "points": f["points"]})
        adjust = {(str(r[0]), r[1]): int(r[2]) for r in self.desk.conduct_adjustments({**ids, "p": periods})}
        return {sid: {p: cd.compute(facts.get((sid, p), []), adjustment=adjust.get((sid, p), 0), **settings)["points"] for p in periods}
                for sid in {k[0] for k in facts} | {k[0] for k in adjust}}

    def school(self):
        row = self.desk.school_identity({"s": self.s})
        return SchoolHeader(name=row["name"] or "", city=row["city"] or "", commune=row["commune"] or "", educational_province=row["educational_province"] or "",
                            code=row["mineduc_code"] or "") if row else SchoolHeader()

    def identities(self, class_id, year_id):
        return {str(r["id"]): dict(r) for r in self.desk.pupil_identities({"s": self.s, "c": str(class_id), "y": str(year_id)})}

    def official(self, ref_class):
        return {r["course_code"]: ([int(r[k]) for k in MAXIMA], bool(r["has_exam"]))
                for r in self.desk.national_lines({"c": ref_class or "", "v": CURRENT_VERSION})}

    def rounds(self, class_id):
        return {r["round"]: {p["student_id"]: p for p in r["proposals"]} for r in self.desk.deliberated_rounds({"s": self.s, "c": str(class_id)})}

    def exam(self, class_id, year_id):
        return PostgresExamFrameReader(self.conn).frame(school_id=self.actor.school_id, academic_year_id=year_id, class_id=class_id)
