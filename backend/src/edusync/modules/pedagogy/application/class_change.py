"""The marks follow the pupil to his new class, in the same transaction as the change of class (schooling)."""
from __future__ import annotations

from uuid import UUID

from edusync.modules.pedagogy.domain.class_change import marks_that_follow
from edusync.modules.pedagogy.ports.class_change import PupilMarks


def follow(marks: PupilMarks, old_class_id: UUID, new_class_id: UUID) -> int:
    """Returns how many marks moved."""
    maxima = marks.maxima(new_class_id)
    if not maxima:
        return 0
    moved = marks_that_follow(marks.in_class(old_class_id), maxima, marks.taken(new_class_id))
    for m in moved:
        marks.move(m, new_class_id)
    return len(moved)
