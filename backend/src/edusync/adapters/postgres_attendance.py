"""The roll calls in PostgreSQL. Only this file speaks SQL for them."""
from __future__ import annotations

from datetime import date

from sqlalchemy import text

from edusync.adapters.postgres_report_desk import people_names
from edusync.adapters.postgres_teaching import PostgresTeachingDesk
from edusync.modules.attendance.domain.classroom import ClassRoom, Cover
from edusync.modules.attendance.domain.absence import Excuse
from edusync.modules.attendance.domain.roster import Pupil, Stay
from edusync.modules.attendance.domain.school_days import DayOff, SchoolDays
from edusync.shared.infrastructure.school_time import school_time

_NAME = "concat_ws(' ',nullif(st.last_name,''),nullif(st.middle_name,''),nullif(st.first_name,''))"


class PostgresRegister:
    """`platform_db` only turns the accounts already read in this school into names (a school connection sees its own account alone)."""

    def __init__(self, conn, actor, platform_db):
        self.conn, self.actor, self.platform_db = conn, actor, platform_db
        self._year, self._classes = None, {}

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
    def classes(self, day) -> list[ClassRoom]:
        if day not in self._classes:
            rows = self._run(
                """SELECT c.id,c.label,s.code AS section_code,s.label AS section_label,sm.user_id AS titular,t.membership_id=:m AS mine,
                     (SELECT count(*) FROM enrollments e JOIN students st ON st.id=e.student_id WHERE e.school_id=c.school_id AND e.class_id=c.id
                        AND e.academic_year_id=c.academic_year_id AND e.status IN ('VALIDATED','COMPLETED') AND st.status NOT IN ('ABANDON','TRANSFERRED')) AS pupils
                   FROM school_classes c JOIN school_sections s ON s.id=c.section_id LEFT JOIN pedagogy_class_titulars t ON t.class_id=c.id
                   LEFT JOIN school_memberships sm ON sm.id=t.membership_id
                   WHERE c.school_id=:s AND c.academic_year_id=:y AND c.enabled
                   ORDER BY s.code,(c.reference_code LIKE 'H%') NULLS LAST,c.reference_code NULLS LAST,c.code""",
                y=self.year()["id"], m=str(self.actor.membership_id)).mappings().all()
            covers = {str(r["class_id"]): r for r in self._run(
                """SELECT v.id,v.class_id,v.starts_on,v.ends_on,v.membership_id=:m AS mine,m.user_id FROM attendance_covers v
                   JOIN school_memberships m ON m.id=v.membership_id
                   WHERE v.school_id=:s AND v.removed_at IS NULL AND :d BETWEEN v.starts_on AND v.ends_on ORDER BY v.created_at""",
                d=day, m=str(self.actor.membership_id)).mappings()}
            names = self._names([r["titular"] for r in rows] + [r["user_id"] for r in covers.values()])

            def cover(class_id: str) -> Cover | None:
                v = covers.get(class_id)
                return Cover(str(v["id"]), names.get(str(v["user_id"])), bool(v["mine"]), v["starts_on"], v["ends_on"]) if v else None
            self._classes[day] = [ClassRoom(str(r["id"]), r["label"], r["section_code"], r["section_label"], names.get(str(r["titular"])), bool(r["mine"]), r["pupils"], cover(str(r["id"]))) for r in rows]
        return self._classes[day]

    def members(self, class_id) -> list[Pupil]:
        """The stays come from class_assignments; an enrolment without them (imported data) starts on its own date."""
        rows = self._run(f"""SELECT e.student_id,{_NAME} AS name,st.gender,st.status IN ('ABANDON','TRANSFERRED') AS gone,e.enrolled_on,
              a.effective_from,a.effective_until,a.reason,a.effective_from=(SELECT min(x.effective_from) FROM class_assignments x WHERE x.enrollment_id=e.id) AS is_first,
              (SELECT max(v.effective_date) FROM student_status_events v WHERE v.school_id=e.school_id AND v.student_id=e.student_id AND v.event_type IN ('ABANDON','TRANSFER')) AS left_on,
              (SELECT coalesce(v.cause,v.event_type) FROM student_status_events v WHERE v.school_id=e.school_id AND v.student_id=e.student_id AND v.event_type IN ('ABANDON','TRANSFER')
                 ORDER BY v.effective_date DESC,v.created_at DESC LIMIT 1) AS left_how
            FROM enrollments e JOIN students st ON st.id=e.student_id LEFT JOIN class_assignments a ON a.enrollment_id=e.id AND a.class_id=:c
            WHERE e.school_id=:s AND e.academic_year_id=:y AND e.status IN ('VALIDATED','COMPLETED') AND (a.id IS NOT NULL OR e.class_id=:c)
            ORDER BY st.last_name,st.middle_name NULLS FIRST,st.first_name,e.student_id,a.effective_from""", c=str(class_id), y=self.year()["id"]).mappings()
        people: dict[str, tuple[str, str | None, list[Stay]]] = {}
        for r in rows:
            start, end = r["effective_from"] or r["enrolled_on"], r["effective_until"]
            why = str(r["reason"] or "").split(":")[0] if end else ""
            if r["is_first"]:
                start = min(start, r["enrolled_on"])
            if end is None and r["gone"]:                                       # gone, but the stay was never closed
                end, why = r["left_on"] or start, r["left_how"] or ""
            people.setdefault(str(r["student_id"]), (r["name"], r["gender"], []))[2].append(Stay(start, end, why))
        elsewhere: dict[str, list[Stay]] = {}
        for r in self._run("""SELECT a.student_id,a.effective_until,
              CASE WHEN a.effective_from=(SELECT min(x.effective_from) FROM class_assignments x WHERE x.enrollment_id=e.id) THEN least(a.effective_from,e.enrolled_on) ELSE a.effective_from END AS since
            FROM class_assignments a JOIN enrollments e ON e.id=a.enrollment_id
            WHERE a.school_id=:s AND e.academic_year_id=:y AND e.status IN ('VALIDATED','COMPLETED') AND a.class_id<>:c AND a.student_id=ANY(CAST(:p AS uuid[]))""",
                           y=self.year()["id"], c=str(class_id), p=list(people)).mappings():
            elsewhere.setdefault(str(r["student_id"]), []).append(Stay(r["since"], r["effective_until"]))
        return [Pupil(i, name, gender, tuple(stays), tuple(elsewhere.get(i, ()))) for i, (name, gender, stays) in people.items()]

    def marks_of(self, student_ids) -> list[dict]:
        if not student_ids:
            return []
        return [{**r, "class_id": str(r["class_id"]), "student_id": str(r["student_id"])} for r in self._run(
            """SELECT r.class_id,m.student_id,r.day,r.moment,m.status FROM attendance_marks m JOIN attendance_rolls r ON r.id=m.roll_id
               WHERE r.school_id=:s AND r.academic_year_id=:y AND m.student_id=ANY(CAST(:p AS uuid[]))""", y=self.year()["id"], p=student_ids).mappings()]

    # --- justified absences, replacement of the titular ---------------------------------------------------------------
    def excuses(self, since, until, student_ids) -> list[dict]:
        if not student_ids:
            return []
        return [{**r, "id": str(r["id"]), "student_id": str(r["student_id"])} for r in self._run(
            """SELECT id,student_id,starts_on,ends_on,reason,note FROM attendance_excuses
               WHERE school_id=:s AND removed_at IS NULL AND starts_on<=:b AND ends_on>=:a AND student_id=ANY(CAST(:p AS uuid[])) ORDER BY created_at DESC""",
            a=since, b=until, p=student_ids).mappings()]

    def excuse(self, student_id, e: Excuse) -> str:
        return str(self._run("""INSERT INTO attendance_excuses(school_id,student_id,starts_on,ends_on,reason,note,created_by)
            VALUES(:s,:p,:a,:b,:r,:n,:u) RETURNING id""", p=student_id, a=e.starts_on, b=e.ends_on, r=e.reason, n=e.note, u=str(self.actor.user_id)).scalar_one())

    def withdraw_excuse(self, excuse_id, student_id) -> bool:
        return self._run("""UPDATE attendance_excuses SET removed_at=now(),removed_by=:u WHERE id=:i AND student_id=:p AND school_id=:s AND removed_at IS NULL""",
                         i=str(excuse_id), p=student_id, u=str(self.actor.user_id)).rowcount == 1

    def callers(self) -> list[dict]:
        rows = PostgresTeachingDesk(self.conn).teachers(self.actor.school_id, "pedagogy.attendance.take")
        names = self._names(r["user_id"] for r in rows)
        return sorted(({"membership_id": str(r["membership_id"]), "name": names.get(str(r["user_id"])) or "Membre"} for r in rows), key=lambda p: p["name"].lower())

    def entrust(self, class_id, membership_id, starts_on, ends_on) -> str:
        self._run("""UPDATE attendance_covers SET removed_at=now(),removed_by=:u WHERE class_id=:c AND school_id=:s AND removed_at IS NULL
            AND starts_on<=:b AND ends_on>=:a""", c=class_id, a=starts_on, b=ends_on, u=str(self.actor.user_id))
        return str(self._run("""INSERT INTO attendance_covers(school_id,class_id,membership_id,starts_on,ends_on,created_by) VALUES(:s,:c,:m,:a,:b,:u) RETURNING id""",
                             c=class_id, m=str(membership_id), a=starts_on, b=ends_on, u=str(self.actor.user_id)).scalar_one())

    def withdraw_cover(self, class_id, cover_id) -> bool:
        return self._run("UPDATE attendance_covers SET removed_at=now(),removed_by=:u WHERE id=:i AND class_id=:c AND school_id=:s AND removed_at IS NULL",
                         i=str(cover_id), c=class_id, u=str(self.actor.user_id)).rowcount == 1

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

    def presences(self, roll_ids) -> list[dict]:
        if not roll_ids:
            return []
        return [{**r, "student_id": str(r["student_id"])} for r in self._run("""SELECT to_char(r.day,'YYYY-MM') AS month,m.student_id,
              count(*) FILTER (WHERE m.status<>'ABSENT') AS present,count(*) FILTER (WHERE m.status='LATE') AS late
            FROM attendance_rolls r JOIN attendance_marks m ON m.roll_id=r.id WHERE r.school_id=:s AND r.id=ANY(CAST(:r AS uuid[])) GROUP BY 1,2""", r=roll_ids).mappings()]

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
