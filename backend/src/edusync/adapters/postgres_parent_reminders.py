"""The fees reminders, on two connections: the worker (who owes what, every school) and the school (its choices)."""
from __future__ import annotations

from sqlalchemy import text

from edusync.adapters.charge_balance import outside_cash, still_owed
from edusync.adapters.postgres_parent_notices import _OPEN, _READERS, _WHO, PostgresNoticeWork
from edusync.modules.attendance.domain.school_days import DayOff, SchoolDays
from edusync.modules.parents.domain.money import Charge
from edusync.modules.parents.domain.reminders import FROM_HOUR, UNTIL_HOUR, Family, Rhythm
from edusync.modules.parents.ports.notices import Reader
from edusync.modules.parents.ports.reminders import Owing


def _rhythm(conn, school_id) -> Rhythm:
    row = conn.execute(text("SELECT fee_reminders,reminder_day,stop_day,turns_away FROM parent_portal_settings WHERE school_id=:s"), {"s": str(school_id)}).first()
    return Rhythm(*row) if row else Rhythm()


def school_days(conn, school_id, *, calls: bool = False) -> SchoolDays | None:
    year = conn.execute(text("SELECT id,start_date,end_date FROM academic_years WHERE school_id=:s AND status='ACTIVE'"), {"s": str(school_id)}).first()
    if year is None or year[1] is None or year[2] is None:
        return None
    # The number of calls a day only for who counts calls: the reminders' worker has no right to it, and no need.
    chosen = conn.execute(text(f"SELECT saturday{',twice_sections' if calls else ''} FROM attendance_settings WHERE school_id=:s"), {"s": str(school_id)}).first()
    off = conn.execute(text("SELECT label,starts_on,ends_on FROM attendance_closures WHERE school_id=:s AND academic_year_id=:y AND removed_at IS NULL"), {"s": str(school_id), "y": year[0]})
    return SchoolDays(year[1], year[2], bool(chosen and chosen[0]), frozenset(chosen[1] if chosen and calls else ()), off=tuple(DayOff(*r) for r in off))


# One line per charge still owed: the same balance as the cash desk, without what somebody else pays nor what was put off.
_OWED = f"""SELECT {_WHO},st.family_id::text AS family_id,e.id::text AS enrollment_id,e.academic_year_id::text AS year_id,coalesce(fc.period_label,fc.label) AS label,fc.currency,fc.due_date,
         greatest(fc.net_amount-finance_charge_decision_amount(fc.id),0) AS expected,
         fc.paid_amount+{outside_cash('fc')}+coalesce((SELECT sum(t.amount) FROM finance_advance_targets t WHERE t.school_id=fc.school_id AND t.charge_id=fc.id),0) AS settled
    FROM finance_charges fc JOIN enrollments e ON e.id=fc.enrollment_id AND e.status='VALIDATED' JOIN academic_years y ON y.id=e.academic_year_id AND y.status='ACTIVE'
    JOIN students st ON st.id=e.student_id AND st.status='ACTIVE' {_READERS} {_OPEN}
   WHERE fc.school_id=:s AND fc.status='ACTIVE' AND coalesce(o.payments,true) AND {still_owed('fc')}>0
     AND NOT EXISTS(SELECT 1 FROM finance_charge_deferrals d WHERE d.school_id=fc.school_id AND d.charge_id=fc.id AND d.ended_at IS NULL AND d.until_date>=:d)
     AND NOT EXISTS(SELECT 1 FROM finance_charge_responsibilities cr WHERE cr.school_id=fc.school_id AND cr.charge_id=fc.id AND cr.status='PLANNED'
                    AND cr.responsibility_type<>'FAMILY_CASH' AND cr.planned_amount>={still_owed('fc')})
   ORDER BY st.id,fc.due_date NULLS FIRST,fc.created_at,fc.id"""


class PostgresReminderWork(PostgresNoticeWork):
    """The worker."""
    def waiting(self, now):
        if not FROM_HOUR <= now.hour < UNTIL_HOUR:
            return []
        return [r[0] for r in self._run("""SELECT o.school_id::text FROM parent_portal_settings o JOIN saas_entitlements m ON m.school_id=o.school_id AND m.module_code='PARENT_PORTAL'
              AND m.status='ACTIVE' AND m.starts_at<=now() AND (m.ends_at IS NULL OR m.ends_at>now())
            WHERE o.fee_reminders AND o.payments AND school_finance_active(o.school_id)
              AND NOT EXISTS(SELECT 1 FROM parent_reminder_runs r WHERE r.school_id=o.school_id AND r.day=:d) ORDER BY 1""", d=now.date())]

    def take_evening(self, school_id, day):
        self.today = day
        return self._run("INSERT INTO parent_reminder_runs(school_id,day) VALUES(:s,:d) ON CONFLICT DO NOTHING", s=school_id, d=day).rowcount == 1

    def close_evening(self, school_id, day, step, told):
        self._run("UPDATE parent_reminder_runs SET step=:t,told=:n WHERE school_id=:s AND day=:d", s=school_id, d=day, t=step, n=told)

    def rhythm(self, school_id):
        return _rhythm(self.conn, school_id)

    def days(self, school_id):
        return school_days(self.conn, school_id)

    def owing(self, school_id):
        salary = {r[0] for r in self._run("""SELECT l.student_id::text FROM staff_student_links l JOIN staff_student_finance_preferences p ON p.staff_student_link_id=l.id AND p.school_id=l.school_id
            WHERE l.school_id=:s AND l.active AND p.responsibility_mode<>'FAMILY' AND p.effective_from<=:d AND (p.effective_until IS NULL OR p.effective_until>=:d)""", s=school_id, d=self.today)}
        answers = {(r[0], r[1]): (r[2], r[3]) for r in self._run("""SELECT DISTINCT ON (c.academic_year_id,c.family_id) c.academic_year_id::text,c.family_id::text,c.outcome,c.promised_on
            FROM finance_family_contacts c WHERE c.school_id=:s ORDER BY c.academic_year_id,c.family_id,c.answered_at DESC,c.created_at DESC""", s=school_id)}
        plans = {r[0] for r in self._run("""SELECT enrollment_id::text FROM finance_payment_rhythms WHERE school_id=:s AND ended_at IS NULL
            AND (until_month IS NULL OR until_month>=date_trunc('month',CAST(:d AS date)))""", s=school_id, d=self.today)}
        pupils: dict[str, dict] = {}
        for r in self._run(_OWED, s=school_id, d=self.today).mappings():
            p = pupils.setdefault(r["student_id"], {"readers": {}, "charges": {}, "row": r})
            p["readers"][r["guardian_id"]] = Reader(r["school_id"], r["guardian_id"], r["student_id"], r["child"])
            p["charges"].setdefault(r["guardian_id"], []).append(Charge(r["label"], r["currency"], r["expected"], min(r["settled"], r["expected"]), r["due_date"]))
        out = []
        for student, p in pupils.items():
            outcome, promised = answers.get((p["row"]["year_id"], p["row"]["family_id"]), (None, None))
            family = Family(student in salary, promised, outcome == "DISPUTE" or p["row"]["enrollment_id"] in plans)
            out.append(Owing(tuple(p["readers"].values()), tuple(next(iter(p["charges"].values()))), family))
        return out


class PostgresReminderChoices:
    """The school."""
    def __init__(self, conn, school_id, user_id):
        self.conn, self.school_id, self.user_id = conn, str(school_id), str(user_id)

    def rhythm(self):
        return _rhythm(self.conn, self.school_id)

    def days(self):
        return school_days(self.conn, self.school_id)

    def save_rhythm(self, r):
        self.conn.execute(text("""INSERT INTO parent_portal_settings(school_id,fee_reminders,reminder_day,stop_day,turns_away,updated_by) VALUES(:s,:o,:r,:d,:t,:u)
            ON CONFLICT(school_id) DO UPDATE SET fee_reminders=:o,reminder_day=:r,stop_day=:d,turns_away=:t,updated_by=:u,updated_at=now()"""),
                          {"s": self.school_id, "o": r.on, "r": r.reminder_day, "d": r.stop_day, "t": r.turns_away, "u": self.user_id})
