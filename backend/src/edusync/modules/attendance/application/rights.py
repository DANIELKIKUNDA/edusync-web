"""The rights of the roll call and the classes they open."""
from __future__ import annotations

from dataclasses import dataclass

from edusync.modules.attendance.domain.roll import Access
from edusync.modules.attendance.ports.register import ClassRoom

TAKE, READ, CONFIGURE = "pedagogy.attendance.take", "pedagogy.attendance.read", "pedagogy.attendance.configure"
Scopes = tuple[tuple[str, str | None], ...]


@dataclass(frozen=True, slots=True)
class Member:
    permissions: frozenset[str]
    take_scopes: Scopes
    read_scopes: Scopes

    def access(self, room: ClassRoom) -> Access:
        """A teacher calls only the classes he is titular of; a director, the classes he follows."""
        takes = TAKE in self.permissions
        reads = READ in self.permissions and _covers(self.read_scopes, room.section_code)
        return Access(titular=takes and room.mine, directs=takes and reads and _covers(self.take_scopes, room.section_code), reads=reads)


def _covers(scopes: Scopes, section_code: str) -> bool:
    return any(t == "SCHOOL" or (t in ("SECTION", "CYCLE") and str(v or "").upper() == section_code.upper()) for t, v in scopes)
