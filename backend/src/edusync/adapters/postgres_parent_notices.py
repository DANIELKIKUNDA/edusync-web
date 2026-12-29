"""The notices of the parents, on three connections: the worker (facts and phones), the school (its sendings), the parent (his letters)."""
from __future__ import annotations

from sqlalchemy import text

from edusync.modules.parents.domain import notices as say
from edusync.modules.parents.domain.alert import alert
from edusync.modules.parents.ports.notices import Fact, Push, Reader

# Every parent who entered the portal of a school that has it, for one pupil (st) of a family he answers for.
_READERS = """JOIN family_guardians f ON f.family_id=st.family_id AND f.school_id=st.school_id AND f.active
              JOIN parent_links l ON l.guardian_id=f.guardian_id AND l.school_id=f.school_id AND l.withdrawn_at IS NULL"""
_OPEN = """JOIN saas_entitlements m ON m.school_id=st.school_id AND m.module_code='PARENT_PORTAL' AND m.status='ACTIVE' AND m.starts_at<=now() AND (m.ends_at IS NULL OR m.ends_at>now())
           LEFT JOIN parent_portal_settings o ON o.school_id=st.school_id"""
_WHO = "st.school_id::text AS school_id,l.guardian_id::text AS guardian_id,st.id::text AS student_id,concat_ws(' ',st.first_name,st.last_name) AS child"
_PAID = f"""SELECT {_WHO},p.id::text AS source_key,p.amount,p.currency,p.receipt_number AS receipt FROM finance_payments p
            JOIN enrollments e ON e.id=p.enrollment_id JOIN students st ON st.id=e.student_id {_READERS} {_OPEN}"""

_EXCUSED = "EXISTS(SELECT 1 FROM attendance_excuses x WHERE x.school_id=st.school_id AND x.student_id=st.id AND x.removed_at IS NULL AND {day} BETWEEN x.starts_on AND x.ends_on)"
# with the count of the last 30 days, so that the words get firmer without a second notice; {status} is ours, never a value received
_CALLED = f"""SELECT {_WHO},r.day::text AS source_key,r.day,
              (SELECT count(DISTINCT r2.day) FROM attendance_marks k2 JOIN attendance_rolls r2 ON r2.id=k2.roll_id AND r2.moment='ENTRY'
               WHERE k2.student_id=st.id AND k2.status='{{status}}' AND r2.school_id=st.school_id AND r2.day BETWEEN r.day-29 AND r.day AND NOT {_EXCUSED.format(day="r2.day")}) AS times
            FROM attendance_rolls r JOIN attendance_marks k ON k.roll_id=r.id AND k.status='{{status}}' JOIN students st ON st.id=k.student_id {_READERS} {_OPEN}
            WHERE r.created_at>:a AND r.created_at<=:b AND r.moment='ENTRY' AND r.day>current_date-4 AND coalesce(o.attendance,true) AND NOT {_EXCUSED.format(day="r.day")}"""

_FRESH = {
    "PAYMENTS": [(say.PAYMENT, _PAID + " WHERE p.created_at>:a AND p.created_at<=:b AND coalesce(o.payments,true)")],
    "REVERSALS": [
        (say.CANCELLED, _PAID + " JOIN finance_payment_reversals r ON r.payment_id=p.id WHERE r.performed_at>:a AND r.performed_at<=:b AND coalesce(o.payments,true)"),
        # a receipt moved to the right pupil keeps its first date: his own parent is told on the day of the correction
        (say.PAYMENT, _PAID + """ JOIN finance_payment_reversals r ON p.idempotency_key='reassign:'||r.payment_id::text AND r.school_id=p.school_id
                                  WHERE r.performed_at>:a AND r.performed_at<=:b AND coalesce(o.payments,true)""")],
    "ABSENCES": [(say.ABSENCE, _CALLED.format(status="ABSENT")), (say.LATE, _CALLED.format(status="LATE"))],
    "RESULTS": [(say.RESULTS, f"""SELECT {_WHO},p.id::text AS source_key,p.column_code AS period FROM pedagogy_proclamations p
            JOIN enrollments e ON e.class_id=p.class_id AND e.academic_year_id=p.academic_year_id AND e.status='VALIDATED' JOIN students st ON st.id=e.student_id {_READERS} {_OPEN}
            WHERE p.proclaimed_at>:a AND p.proclaimed_at<=:b AND p.status='PROCLAIMED' AND coalesce(o.bulletins,true)""")],
}
_WRITE = """INSERT INTO parent_notices(school_id,guardian_id,student_id,kind,title,body,source_key,sender_id) VALUES(:s,:g,:p,:k,:t,:b,:key,:u)
            ON CONFLICT(guardian_id,student_id,kind,source_key) DO NOTHING"""


class PostgresNoticeWork:
    """The worker."""
    def __init__(self, conn):
        self.conn = conn

    def _run(self, sql: str, **params):
        return self.conn.execute(text(sql), params)

    def now(self):
        return self._run("SELECT now()").scalar_one()

    def seen_until(self, source):
        return self._run("SELECT seen_until FROM parent_notice_progress WHERE source=:s FOR UPDATE", s=source).scalar_one_or_none()

    def remember(self, source, until):
        self._run("INSERT INTO parent_notice_progress(source,seen_until) VALUES(:s,:u) ON CONFLICT(source) DO UPDATE SET seen_until=greatest(parent_notice_progress.seen_until,:u)",
                  s=source, u=until)

    def fresh(self, source, since, until):
        out = []
        for kind, sql in _FRESH[source]:
            for row in self._run(sql, a=since, b=until).mappings():
                facts = dict(row)
                to = Reader(*(facts.pop(k) for k in ("school_id", "guardian_id", "student_id", "child")))
                out.append(Fact(kind, to, facts.pop("source_key"), facts))
        return out

    def write(self, fact, words):
        self._run(_WRITE, s=fact.to.school_id, g=fact.to.guardian_id, p=fact.to.student_id, k=fact.kind, t=words.title, b=words.body, key=fact.source_key, u=None)

    def take(self):
        row = self._run("""UPDATE parent_notices n SET push_next_at=now()+interval '2 minutes' FROM schools s
            WHERE s.id=n.school_id AND n.id=(SELECT id FROM parent_notices WHERE push_state='WAITING' AND push_next_at<=now() ORDER BY push_next_at LIMIT 1 FOR UPDATE SKIP LOCKED)
            RETURNING n.id::text AS id,n.school_id,n.guardian_id,n.student_id::text AS student_id,n.kind,n.title,n.source_key,n.push_attempts,s.name""").mappings().first()
        if row is None:
            return None
        phones = self._run("""SELECT d.id::text,d.token_ciphertext FROM parent_links l JOIN parent_accounts a ON a.id=l.account_id AND a.active
            JOIN parent_sessions s ON s.account_id=a.id AND s.revoked_at IS NULL AND s.account_version=a.version JOIN parent_devices d ON d.session_id=s.id AND d.revoked_at IS NULL
            WHERE l.school_id=:s AND l.guardian_id=:g AND l.withdrawn_at IS NULL""", s=row["school_id"], g=row["guardian_id"]).all()
        return Push(row["id"], alert(row["kind"], row["title"], row["name"], row["student_id"], row["source_key"]), row["push_attempts"], [(p[0], p[1]) for p in phones])

    def settle(self, notice_id, state, retry_in=None):
        self._run("UPDATE parent_notices SET push_state=:t,push_attempts=push_attempts+1,push_next_at=now()+make_interval(secs=>:r) WHERE id=:i", t=state, r=retry_in or 0, i=notice_id)

    def device_used(self, device_id):
        self._run("UPDATE parent_devices SET last_used_at=now() WHERE id=:i", i=device_id)

    def forget_device(self, device_id, reason):
        self._run("UPDATE parent_devices SET revoked_at=now(),revoked_reason=:r WHERE id=:i AND revoked_at IS NULL", i=device_id, r=reason)


class PostgresSchoolMail:
    def __init__(self, conn, school_id, user_id):
        self.conn, self.ids = conn, {"s": str(school_id), "u": str(user_id)}

    def _run(self, sql: str, **params):
        return self.conn.execute(text(sql), {**self.ids, **params})

    def readers(self, class_id, student_ids):
        return [Reader(**r) for r in self._run(f"""SELECT {_WHO} FROM enrollments e JOIN students st ON st.id=e.student_id AND st.status='ACTIVE' {_READERS}
            WHERE e.school_id=:s AND e.class_id=:c AND e.status='VALIDATED' AND st.id=ANY(CAST(:p AS uuid[])) ORDER BY st.last_name,st.id""", c=class_id, p=student_ids).mappings()]

    def households(self, class_ids):
        found = [Reader(**r) for r in self._run(f"""SELECT {_WHO} FROM enrollments e JOIN students st ON st.id=e.student_id AND st.status='ACTIVE' {_READERS}
            WHERE e.school_id=:s AND e.class_id=ANY(CAST(:c AS uuid[])) AND e.status='VALIDATED' ORDER BY l.guardian_id,st.id""", c=class_ids).mappings()]
        without = self._run(f"""SELECT count(DISTINCT st.id) FROM enrollments e JOIN students st ON st.id=e.student_id AND st.status='ACTIVE'
            WHERE e.school_id=:s AND e.class_id=ANY(CAST(:c AS uuid[])) AND e.status='VALIDATED'
              AND NOT EXISTS(SELECT 1 FROM family_guardians f JOIN parent_links l ON l.guardian_id=f.guardian_id AND l.school_id=f.school_id AND l.withdrawn_at IS NULL
                             WHERE f.family_id=st.family_id AND f.school_id=st.school_id AND f.active)""", c=class_ids).scalar_one()
        return found, without

    def send_all(self, kind, to, words, source_key):
        self.conn.execute(text(_WRITE), [{**self.ids, "g": r.guardian_id, "p": r.student_id, "k": kind, "t": words.title, "b": words.body, "key": source_key} for r in to])

    def send(self, kind, to, words, source_key):
        self._run(_WRITE, g=to.guardian_id, p=to.student_id, k=kind, t=words.title, b=words.body, key=source_key)

    def sent(self, sections):
        return [dict(r) for r in self._run("""SELECT n.source_key AS id,n.kind,CASE WHEN n.kind='FEES' THEN min(n.title) ELSE min(n.body) END AS body,min(n.title) AS title,min(n.created_at) AS sent_at,count(*) AS parents,count(n.read_at) AS read,
                   min(u.full_name) AS sender,array_agg(DISTINCT c.label) AS classes,(array_agg(DISTINCT concat_ws(' ',st.last_name,st.middle_name,st.first_name)))[1:3] AS pupils
            FROM parent_notices n JOIN students st ON st.id=n.student_id LEFT JOIN users u ON u.id=n.sender_id
            JOIN enrollments e ON e.student_id=st.id AND e.status='VALIDATED' JOIN academic_years y ON y.id=e.academic_year_id AND y.status='ACTIVE'
            JOIN school_classes c ON c.id=e.class_id JOIN school_sections sec ON sec.id=c.section_id
            WHERE n.school_id=:s AND (n.sender_id IS NOT NULL OR n.kind='FEES') AND (CAST(:sec AS text[]) IS NULL OR upper(sec.code)=ANY(CAST(:sec AS text[])))
            GROUP BY n.source_key,n.kind ORDER BY 4 DESC LIMIT 50""", sec=sections).mappings()]


class PostgresLetterBox:
    """The parent, inside one school: what a person of the school wrote to him."""
    def __init__(self, conn, school_id):
        self.conn, self.school_id = conn, str(school_id)

    def letters(self, guardian_id):
        return [dict(r) for r in self.conn.execute(text("""SELECT n.id::text AS id,n.kind,n.title,n.body,n.created_at AS sent_at,n.read_at IS NOT NULL AS read
            FROM parent_notices n WHERE n.school_id=:s AND n.guardian_id=:g AND n.created_at>now()-interval '120 days' AND (n.sender_id IS NOT NULL OR n.kind='FEES'
              -- a reminder is over as soon as the next one leaves, a payment arrives, or ten days pass
              AND n.created_at>now()-interval '10 days' AND NOT EXISTS(SELECT 1 FROM parent_notices m WHERE m.school_id=n.school_id AND m.guardian_id=n.guardian_id
                    AND m.student_id=n.student_id AND m.kind='FEES' AND m.created_at>n.created_at)
              AND NOT EXISTS(SELECT 1 FROM finance_payments p JOIN enrollments e ON e.id=p.enrollment_id WHERE p.school_id=n.school_id AND e.student_id=n.student_id AND p.created_at>n.created_at))
            ORDER BY n.created_at DESC LIMIT 40"""), {"s": self.school_id, "g": guardian_id}).mappings()]

    def mark_read(self, guardian_id, letter_id):
        return self.conn.execute(text("UPDATE parent_notices SET read_at=coalesce(read_at,now()) WHERE school_id=:s AND guardian_id=:g AND id=:i AND (sender_id IS NOT NULL OR kind='FEES')"),
                                 {"s": self.school_id, "g": guardian_id, "i": letter_id}).rowcount == 1
