"""The rights of the roll call and the classes they open."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from edusync.modules.attendance.domain.classroom import ClassRoom
from edusync.modules.attendance.domain.roll import Access

TAKE, READ, CONFIGURE = "pedagogy.attendance.take", "pedagogy.attendance.read", "pedagogy.attendance.configure"
WRITE = "parents.message.send"          # « Écrire aux parents et les convoquer »: the same people, with or without the parents' application
Scopes = tuple[tuple[str, str | None], ...]


@dataclass(frozen=True, slots=True)
class Member:
    permissions: frozenset[str]
    take_scopes: Scopes
    read_scopes: Scopes
    write_scopes: Scopes = ()

    def access(self, room: ClassRoom) -> Access:
        """A teacher calls only the classes he is titular of or replaces the titular in; a director, the classes he follows."""
        takes = TAKE in self.permissions
        reads = READ in self.permissions and _covers(self.read_scopes, room.section_code)
        mine = room.mine or (room.cover is not None and room.cover.mine)
        return Access(titular=takes and mine, directs=takes and reads and _covers(self.take_scopes, room.section_code), reads=reads)

    def may_entrust(self, room: ClassRoom) -> bool:
        """The direction names who replaces the titular; a teacher does not."""
        a = self.access(room)
        return a.directs or (a.reads and CONFIGURE in self.permissions)

    def may_write(self, room: ClassRoom) -> bool:
        """Contact the family and see its phone number."""
        return WRITE in self.permissions and _covers(self.write_scopes, room.section_code)

    def visible(self, rooms: Iterable[ClassRoom]) -> list[ClassRoom]:
        """His own classes first."""
        return sorted((r for r in rooms if self.access(r).may_see), key=lambda r: not r.mine)

    def room(self, rooms: Iterable[ClassRoom], class_id: str) -> ClassRoom:
        room = next((r for r in rooms if r.id == class_id and self.access(r).may_see), None)
        if room is None:
            raise LookupError("Classe introuvable dans votre périmètre")
        return room

    def check_justify(self, room: ClassRoom) -> None:
        if not self.access(room).may_call:
            raise PermissionError("L’absence est justifiée par le titulaire de la classe, son remplaçant ou la direction.")

    def check_entrust(self, rooms: Iterable[ClassRoom]) -> None:
        if not any(self.may_entrust(r) for r in rooms):
            raise PermissionError("La direction choisit qui remplace le titulaire.")

    def check_write(self, room: ClassRoom) -> None:
        if not self.may_write(room):
            raise PermissionError("La direction contacte les familles.")


def _covers(scopes: Scopes, section_code: str) -> bool:
    return any(t == "SCHOOL" or (t in ("SECTION", "CYCLE") and str(v or "").upper() == section_code.upper()) for t, v in scopes)
