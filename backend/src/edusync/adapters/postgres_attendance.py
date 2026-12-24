"""The roll calls in PostgreSQL. Only this file speaks SQL for them."""
from __future__ import annotations

from datetime import date

from sqlalchemy import text

from edusync.adapters.postgres_report_desk import people_names
from edusync.modules.attendance.domain.school_days import DayOff, SchoolDays
from edusync.modules.attendance.ports.register import ClassRoom
from edusync.shared.infrastructure.school_time import school_time

_NAME = "concat_ws(' ',nullif(st.last_name,''),nullif(st.middle_name,''),nullif(st.first_name,''))"


class PostgresRegister:
    """`platform_db` only turns the accounts already read in this school into names (a school connection sees its own account alone)."""

    def __init__(self, conn, actor, platform_db):
        self.conn, self.actor, self.platform_db = conn, actor, platform_db
        self._year = self._classes = None

    def _run(self, sql: str, **params):
        return self.conn.execute(text(sql), {"s": str(self.actor.school_id), **params})

    def year(self) -> dict:
        if self._year is None:
            row = self._run("SELECT id,start_date,end_date FROM academic_years WHERE school_id=:s AND status='ACTIVE'").mappings().first()
            if row is None:
                raise LookupError("Aucune année scolaire active")
            self._year = {"id": str(row["id"]), "start": row["start_date"], "end": row["end_date"]}
        return self._year

    def _names(self, ids) -> dict[str, str]:
        wanted = {str(i) for i in ids if i}
        return {str(k): v for k, v in people_names(self.platform_db, wanted).items()} if wanted else {}

    # --- school days --------------------------------------------------------------------------------------------------
    def days(self) -> SchoolDays:
        y = self.year()
        s = self._run("SELECT saturday,twice_sections FROM attendance_settings WHERE school_id=:s").first()
        off = tuple(DayOff(d["label"], date.fromisoformat(d["starts_on"]), date.fromisoformat(d["ends_on"])) for d in self.days_off())
        return SchoolDays(y["start"], y["end"], bool(s and s[0]), frozenset(s[1] if s else ()), off)

    def days_off(self) -> list[dict]:
        return [{"id": str(r[0]), "label": r[1], "starts_on": r[2].isoformat(), "ends_on": r[3].isoformat()} for r in self._run(
            """SELECT id,label,starts_on,ends_on FROM attendance_closures WHERE school_id=:s AND academic_year_id=:y AND removed_at IS NULL
               ORDER BY starts_on,ends_on""", y=self.year()["id"])]

    def save_settings(self, saturday, twice):
        self._run("""INSERT INTO attendance_settings(school_id,saturday,twice_sections,updated_by) VALUES(:s,:sat,CAST(:t AS text[]),:u)
            ON CONFLICT (school_id) DO UPDATE SET saturday=EXCLUDED.saturday,twice_sections=EXCLUDED.twice_sections,updated_by=EXCLUDED.updated_by,updated_at=now()""",
                  sat=saturday, t=sorted(twice), u=str(self.actor.user_id))
        return self.actor.school_id

    def add_day_off(self, d: DayOff) -> str:
        return str(self._run("""INSERT INTO attendance_closures(school_id,academic_year_id,label,starts_on,ends_on,created_by)
            VALUES(:s,:y,:l,:a,:b,:u) RETURNING id""", y=self.year()["id"], l=d.label, a=d.starts_on, b=d.ends_on, u=str(self.actor.user_id)).scalar_one())

    def withdraw_day_off(self, day_off_id) -> str | None:
        return self._run("""UPDATE attendance_closures SET removed_at=now(),removed_by=:u WHERE id=:i AND school_id=:s AND removed_at IS NULL
            RETURNING label""", i=str(day_off_id), u=str(self.actor.user_id)).scalar()

    # --- classes and pupils -------------------------------------------------------------------------------------------
    def classes(self) -> list[ClassRoom]:
        if self._classes is None:
            rows = self._run(
                """SELECT c.id,c.label,s.code AS section_code,s.label AS section_label,sm.user_id AS titular,t.membership_id=:m AS mine,
                     (SELECT count(*) FROM enrollments e JOIN students st ON st.id=e.student_id WHERE e.school_id=c.school_id AND e.class_id=c.id
                        AND e.academic_year_id=c.academic_year_id AND e.status IN ('VALIDATED','COMPLETED') AND st.status NOT IN ('ABANDON','TRANSFERRED')) AS pupils
                   FROM school_classes c JOIN school_sections s ON s.id=c.section_id LEFT JOIN pedagogy_class_titulars t ON t.class_id=c.id
                   LEFT JOIN school_memberships sm ON sm.id=t.membership_id
                   WHERE c.school_id=:s AND c.academic_year_id=:y AND c.enabled
                   ORDER BY s.code,(c.reference_code LIKE 'H%') NULLS LAST,c.reference_code NULLS LAST,c.code""",
                y=self.year()["id"], m=str(self.actor.membership_id)).mappings().all()
            names = self._names(r["titular"] for r in rows)
            self._classes = [ClassRoom(str(r["id"]), r["label"], r["section_code"], r["section_label"], names.get(str(r["titular"])), bool(r["mine"]), r["pupils"]) for r in rows]
        return self._classes

    def pupils(self, class_id) -> list[dict]:
        return [{"student_id": str(r[0]), "name": r[1], "gender": r[2]} for r in self._run(f"""SELECT st.id,{_NAME},st.gender
            FROM enrollments e JOIN students st ON st.id=e.student_id
            WHERE e.school_id=:s AND e.class_id=:c AND e.academic_year_id=:y AND e.status IN ('VALIDATED','COMPLETED') AND st.status NOT IN ('ABANDON','TRANSFERRED')
            ORDER BY st.last_name,st.middle_name NULLS FIRST,st.first_name""", c=str(class_id), y=self.year()["id"])]

    # --- calls --------------------------------------------------------------------------------------------------------
    def rolls(self, since, until, class_ids) -> list[dict]:
        rows = self._run("""SELECT r.id,r.class_id,r.day,r.moment,r.taken_at,r.taken_by FROM attendance_rolls r
               WHERE r.school_id=:s AND r.academic_year_id=:y AND r.day BETWEEN :a AND :b AND r.class_id=ANY(CAST(:c AS uuid[]))""",
            y=self.year()["id"], a=since, b=until, c=class_ids).mappings().all()
        names = self._names(r["taken_by"] for r in rows)
        return [{"id": str(r["id"]), "class_id": str(r["class_id"]), "day": r["day"], "moment": r["moment"], "taken_by": names.get(str(r["taken_by"])),
                 "taken_at": school_time(r["taken_at"]).isoformat()} for r in rows]

    def roll(self, class_id, day, moment) -> dict | None:
        return next((r for r in self.rolls(day, day, [str(class_id)]) if r["moment"] == moment), None)

    def marks(self, roll_ids) -> list[dict]:
        if not roll_ids:
            return []
        return [{"roll_id": str(r[0]), "student_id": str(r[1]), "name": r[2], "status": r[3]} for r in self._run(
            f"""SELECT m.roll_id,m.student_id,{_NAME},m.status FROM attendance_marks m JOIN students st ON st.id=m.student_id
                WHERE m.school_id=:s AND m.roll_id=ANY(CAST(:r AS uuid[]))""", r=roll_ids)]

    def tallies(self, class_ids) -> list[dict]:
        return [dict(r) for r in self._run("""SELECT r.class_id,r.day,count(*) AS called,count(*) FILTER (WHERE m.status='ABSENT') AS absent,
              count(*) FILTER (WHERE m.status='LATE') AS late
            FROM attendance_rolls r JOIN attendance_marks m ON m.roll_id=r.id
            WHERE r.school_id=:s AND r.academic_year_id=:y AND r.class_id=ANY(CAST(:c AS uuid[])) GROUP BY r.id,r.class_id,r.day""",
                                           y=self.year()["id"], c=class_ids).mappings()]

    def keep(self, class_id, day, moment, marks, taken_at) -> str | None:
        roll = self._run("""INSERT INTO attendance_rolls(school_id,academic_year_id,class_id,day,moment,taken_by,taken_at) VALUES(:s,:y,:c,:d,:m,:u,:t)
            ON CONFLICT (class_id,day,moment) DO NOTHING RETURNING id""", y=self.year()["id"], c=str(class_id), d=day, m=moment, u=str(self.actor.user_id), t=taken_at).scalar()
        if roll is None:
            return None
        self._run("""INSERT INTO attendance_marks(roll_id,school_id,student_id,status)
            SELECT :r,:s,p,x FROM unnest(CAST(:p AS uuid[]),CAST(:x AS text[])) AS t(p,x)""", r=str(roll), p=list(marks), x=list(marks.values()))
        return str(roll)

    def correct(self, roll_id, student_id, old, new, reason) -> None:
        self._run("UPDATE attendance_marks SET status=:n WHERE roll_id=:r AND student_id=:p AND school_id=:s", n=new, r=roll_id, p=student_id)
        self._run("""INSERT INTO attendance_corrections(school_id,roll_id,student_id,old_status,new_status,reason,corrected_by)
            VALUES(:s,:r,:p,:o,:n,:w,:u)""", r=roll_id, p=student_id, o=old, n=new, w=reason, u=str(self.actor.user_id))
