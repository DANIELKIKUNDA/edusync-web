"""The training of the question engine on PostgreSQL. The names are read with the role of the school; the notebook belongs to the platform."""
from __future__ import annotations

from sqlalchemy import text

from edusync.modules.questions.domain.phrasing import Saying
from edusync.modules.questions.domain.words import tokens


class PostgresSchoolNames:
    def __init__(self, connection, school_id):
        self.connection, self.school_id = connection, school_id

    def of_the_school(self):
        rows = self.connection.execute(text("""SELECT concat_ws(' ',last_name,middle_name,first_name) FROM students WHERE school_id=:s
            UNION SELECT full_name FROM guardians WHERE school_id=:s
            UNION SELECT concat_ws(' ',last_name,first_name) FROM staff_members WHERE school_id=:s
            UNION SELECT u.full_name FROM school_memberships m JOIN users u ON u.id=m.user_id WHERE m.school_id=:s"""), {"s": self.school_id}).scalars()
        return {w for name in rows for w in tokens(name) if len(w) > 1}


def _saying(row):
    return Saying(tuple(row["said"].split()), tuple(row["means"].split()), row["whole"])


class PostgresNotebookReads:
    def __init__(self, connection):
        self.connection = connection

    def _rows(self, sql):
        return self.connection.execute(text(sql)).mappings().all()

    def waiting(self):
        return [{**r, "id": str(r["id"]), "last_on": r["last_on"].isoformat(), "unknown": list(r["unknown"])} for r in self._rows(
            "SELECT id,kind,words,unknown,times,last_on FROM question_heard WHERE state='WAITING' ORDER BY (kind='WRONG') DESC, times DESC, last_on DESC, words LIMIT 200")]

    def taught(self):
        return [{**r, "id": str(r["id"]), "taught_at": r["taught_at"].isoformat()} for r in self._rows("""SELECT s.id,s.said,s.means,s.whole,s.taught_at,u.full_name AS taught_by
            FROM question_sayings s LEFT JOIN users u ON u.id=s.taught_by WHERE s.withdrawn_at IS NULL ORDER BY s.taught_at DESC LIMIT 500""")]

    def sayings(self):
        """The longest first: « petit frère » before « petit »."""
        return tuple(_saying(r) for r in self._rows("SELECT said,means,whole FROM question_sayings WHERE withdrawn_at IS NULL ORDER BY whole DESC, length(said) DESC, said"))


class PostgresNotebook:
    def __init__(self, connection):
        self.connection = connection

    def _run(self, sql, **params):
        return self.connection.execute(text(sql), params)

    def note(self, heard, kept_days):
        """What the team set aside stays so. A question taught that comes back is still not understood (the lesson was taken back, or was not enough): it waits again."""
        self._run("DELETE FROM question_heard WHERE last_on < CURRENT_DATE - CAST(:d AS integer)", d=kept_days)
        self._run("""INSERT INTO question_heard(kind,words,unknown) VALUES(:k,:w,:u)
            ON CONFLICT (kind,words) DO UPDATE SET times=question_heard.times+1, last_on=CURRENT_DATE,
                state=CASE WHEN question_heard.state='TAUGHT' THEN 'WAITING' ELSE question_heard.state END""", k=heard.kind, w=heard.words, u=list(heard.unknown))

    def teach(self, saying, by):
        return self._run("""INSERT INTO question_sayings(said,means,whole,taught_by) VALUES(:s,:m,:w,:by)
            ON CONFLICT (said) WHERE withdrawn_at IS NULL DO NOTHING RETURNING id""", s=" ".join(saying.said), m=" ".join(saying.means), w=saying.whole, by=by).scalar()

    def withdraw(self, saying_id, by):
        row = self._run("UPDATE question_sayings SET withdrawn_at=now(),withdrawn_by=:by WHERE id=:i AND withdrawn_at IS NULL RETURNING said,means,whole", i=saying_id, by=by).mappings().first()
        return _saying(row) if row else None

    def settle(self, heard_id, state):
        return self._run("UPDATE question_heard SET state=:st WHERE id=:i AND state='WAITING' RETURNING words", i=heard_id, st=state).scalar()
