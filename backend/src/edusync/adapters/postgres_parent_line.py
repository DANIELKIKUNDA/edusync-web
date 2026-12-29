"""A message of the « Communication » screen, brought to the parents who use EduSync Parents."""
from __future__ import annotations

from edusync.adapters.postgres_parent_notices import _READERS, _WHO, PostgresSchoolMail
from edusync.modules.parents.domain.letters import Reader, once_each
from edusync.modules.parents.domain.notices import MESSAGE, announcement


class PostgresParentLine:
    """`opened`: the school has the module. The role of a school cannot read its own contract, so it is told here."""
    def __init__(self, conn, school_id, user_id, opened: bool):
        self.opened = opened
        self.mail = PostgresSchoolMail(conn, school_id, user_id)

    def _readers(self, guardians) -> list[Reader]:
        if not self.opened:
            return []
        return once_each([Reader(**r) for r in self.mail._run(f"""SELECT {_WHO} FROM students st {_READERS}
            WHERE st.school_id=:s AND st.status='ACTIVE' AND l.guardian_id=ANY(CAST(:g AS uuid[])) ORDER BY l.guardian_id,st.id""", g=[str(g) for g in guardians]).mappings()])

    def reached(self, guardians):
        return len(self._readers(guardians))

    def write(self, guardians, body, message_id):
        words, readers = announcement(body), self._readers(guardians)
        if readers:
            self.mail.send_all(MESSAGE, readers, words, f"message:{message_id}")
        return len(readers)
