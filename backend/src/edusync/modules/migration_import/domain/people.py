"""What one checked line of a file becomes: a pupil with a family, or a member of the staff."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID, uuid4

from edusync.modules.personnel.domain.models import StaffCategory, StaffMember, StaffStatus
from edusync.modules.schooling.domain.models import ContactStatus, Enrollment, Family, Guardian, Student, generate_family_label

Line = Mapping[str, Any]


def _day(value: Any) -> date | None:
    return date.fromisoformat(value) if value else None


@dataclass(frozen=True, slots=True)
class ImportedPupil:
    """Each line makes its own household: brothers and sisters are brought together later, by a person."""
    family: Family
    guardian: Guardian | None
    student: Student
    enrollment: Enrollment


def pupil_of(school_id: UUID, year_id: UUID, n: Line, today: date) -> ImportedPupil:
    label, origin = generate_family_label(guardian_name=n.get("guardian_name"), student_name=" ".join(filter(None, [n.get("last_name"), n.get("middle_name"), n.get("first_name")])))
    contact = {"phone": n.get("guardian_phone"), "email": n.get("guardian_email")}
    family = Family(school_id=school_id, code=f"IMP-{uuid4().hex[:10].upper()}", display_name=label, display_name_origin=origin, **contact, address=n.get("address"),
                    contact_status=ContactStatus.COMPLETE if n.get("guardian_phone") else ContactStatus.TO_COMPLETE, notes="Créé par import EduSync")
    student = Student(school_id=school_id, family_id=family.id, matricule=f"IMP-{today.year}-{uuid4().hex[:8].upper()}", last_name=n["last_name"], middle_name=n["middle_name"],
                      first_name=n["first_name"], gender=n["gender"], birth_date=_day(n.get("birth_date")), birth_place=n.get("birth_place"),
                      nationality=n.get("nationality"), address=n.get("address"), previous_school=n.get("previous_school"), notes=n.get("notes"))
    kind = n.get("enrollment_kind") or ("TRANSFER_IN" if n.get("previous_school") else "NEW")
    enrolled = {"enrolled_on": _day(n["enrolled_on"])} if n.get("enrolled_on") else {}
    enrollment = Enrollment(school_id=school_id, student_id=student.id, academic_year_id=year_id, class_id=UUID(n["class_id"]), enrollment_kind=kind,
                            origin_school=None if kind == "REENROLLMENT" else n.get("previous_school"), notes="Import EduSync", **enrolled)
    return ImportedPupil(family, Guardian(school_id=school_id, full_name=n["guardian_name"], **contact) if n.get("guardian_name") else None, student, enrollment)


def staff_of(school_id: UUID, n: Line) -> StaffMember:
    return StaffMember(school_id=school_id, employee_no=n["employee_no"], last_name=n["last_name"], category=StaffCategory(n["category"]), status=StaffStatus(n["status"]),
                       birth_date=_day(n.get("birth_date")), hire_date=_day(n.get("hire_date")),
                       **{k: n.get(k) for k in ("first_name", "middle_name", "gender", "phone", "email", "address", "qualification", "specialty", "notes")})
