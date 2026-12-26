"""Enrolling one or several children of a family, in one step (rules: domain/enrollment_batch.py)."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from edusync.modules.schooling.domain import enrollment_batch as rules
from edusync.modules.schooling.domain.enrollment_batch import BenefitsAsked
from edusync.modules.schooling.domain.models import BenefitKind, Enrollment, Family, Guardian, GuardianRole, Student, StudentBenefit, generate_family_label
from edusync.modules.schooling.ports.repositories import SchoolingRepository

Row = dict[str, Any]


@dataclass(slots=True)
class SchoolingService:
    repo: SchoolingRepository
    school_id: UUID
    actor_user_id: UUID
    permitted_scopes: Sequence[tuple[str, str | None]] = (("SCHOOL", None),)

    def enroll_family_batch(self, *, children: list[Row], family_id: UUID | None = None, primary_guardian: Row | None = None,
                            additional_guardians: list[Row] | None = None, household_query: str | None = None, household_confidence: str = "NONE",
                            admission_notes: str | None = None) -> Row:
        if not children:
            raise ValueError("Au moins un enfant doit être inscrit")
        year = self.repo.active_year(self.school_id)
        if not year:
            raise ValueError("Aucune année scolaire ACTIVE. Activez l’année avant l’inscription.")
        year_id = UUID(str(year["id"]))
        policy = self.repo.enrollment_policy(self.school_id)
        rules.check_guardian(policy, primary_guardian, known_family=bool(family_id))

        asked = BenefitsAsked.of(children)
        large_policy = self.repo.benefit_policy(self.school_id, year_id, "LARGE_FAMILY")
        staff_policy = self.repo.benefit_policy(self.school_id, year_id, "STAFF_CHILD") if asked.by_staff else None
        asked.check_large_family(large_policy, self._large_beneficiaries(year_id, family_id) if asked.large_family and family_id else 0)
        asked.check_staff(staff_policy, {agent: self.repo.count_benefits(self.school_id, year_id, "STAFF_CHILD", staff_id=UUID(agent)) for agent in asked.by_staff})

        # The whole batch is checked before anything is written.
        required = rules.required_fields(policy)
        known = [self._checked(i, child, year_id, family_id, required) for i, child in enumerate(children, start=1)]
        if family_id:
            self._confirm_family(family_id, household_query, household_confidence)
        else:
            family_id = self._new_family(children[0], primary_guardian, additional_guardians or [], admission_notes, household_query, household_confidence)

        student_ids, enrollment_ids = [], []
        for child, existing in zip(children, known):
            student_id, kind = self._pupil(child, existing, family_id)
            enrollment = Enrollment(school_id=self.school_id, student_id=student_id, academic_year_id=year_id, class_id=UUID(str(child["class_id"])),
                                    enrollment_kind=kind, origin_school=child.get("origin_school"), notes=child.get("enrollment_notes"))
            self.repo.create_enrollment(enrollment)
            student_ids.append(student_id)
            enrollment_ids.append(enrollment.id)
            if agent := child.get("staff_member_id"):
                self.repo.link_staff_child(self.school_id, staff_id=UUID(str(agent)), student_id=student_id)
                if child.get("staff_beneficiary"):
                    self._grant(BenefitKind.STAFF_CHILD, student_id, year_id, str(agent), staff_policy)

        eligible = False
        if large_policy is not None:      # the size of the family is known now that everyone is enrolled
            enrolled = self.repo.count_family_enrolled_children(self.school_id, family_id, year_id)
            eligible = asked.check_family_size(large_policy, enrolled, self._large_beneficiaries(year_id, family_id) if asked.large_family else 0)
        for child, student_id in zip(children, student_ids):
            if child.get("large_family_beneficiary"):
                self._grant(BenefitKind.LARGE_FAMILY, student_id, year_id, str(family_id), large_policy)
        return {"family_id": str(family_id), "student_ids": [str(x) for x in student_ids], "enrollment_ids": [str(x) for x in enrollment_ids],
                "count": len(student_ids), "large_family_eligible": eligible}

    def _large_beneficiaries(self, year_id: UUID, family_id: UUID) -> int:
        return self.repo.count_benefits(self.school_id, year_id, "LARGE_FAMILY", family_id=family_id)

    def _checked(self, position: int, child: Row, year_id: UUID, family_id: UUID | None, required: Sequence[str]) -> Row | None:
        """The pupil already known to the school, or None for a new one whose identity is complete."""
        if not child.get("class_id"):
            raise ValueError(f"Enfant {position}: la classe est obligatoire")
        rules.check_class(position, self.repo.class_info(self.school_id, UUID(str(child["class_id"]))), year_id, self.permitted_scopes)
        if not child.get("student_id"):
            rules.check_identity(position, child, required)
            return None
        current = self.repo.get_student_unscoped(self.school_id, UUID(str(child["student_id"])))
        if not current:
            raise ValueError(f"Enfant {position}: élève existant introuvable")
        rules.check_same_family(current, family_id, "Un élève existant ne peut pas être rattaché silencieusement à un autre foyer")
        return current

    # ------------------------------------------------------------------------------------------------ the family
    def _confirm_family(self, family_id: UUID, query: str | None, confidence: str) -> None:
        if not self.repo.get_family(self.school_id, family_id, scopes=self.permitted_scopes):
            raise ValueError("Foyer sélectionné introuvable ou hors de votre périmètre")
        if not query or not query.strip():
            return
        candidates = self.repo.resolve_households(self.school_id, query, scopes=self.permitted_scopes)
        chosen = next((c for c in candidates if UUID(str(c["id"])) == family_id), None)
        if not chosen:
            raise ValueError("Le foyer choisi ne correspond pas aux candidats de résolution visibles")
        self._remember(query, family_id, str(chosen.get("confidence") or confidence or "POSSIBLE"), len(candidates), "CONFIRMED_EXISTING")

    def _remember(self, query, family_id, confidence, candidates, resolution) -> None:
        self.repo.record_household_resolution(self.school_id, query_text=query, selected_family_id=family_id, confidence=confidence, candidate_count=candidates,
                                              resolution=resolution, actor_user_id=self.actor_user_id)

    def _new_family(self, first: Row, primary: Row | None, others: list[Row], notes: str | None, query: str | None, confidence: str) -> UUID:
        contact = primary or {}
        label, origin = generate_family_label(guardian_name=contact.get("full_name"),
                                              student_name=" ".join(str(first.get(k) or "").strip() for k in ("last_name", "middle_name", "first_name")).strip())
        family = Family(school_id=self.school_id, code=self.repo.next_code(self.school_id, "FAMILY", "FAM"), display_name=label, display_name_origin=origin,
                        phone=contact.get("phone"), email=contact.get("email"), address=contact.get("address"), contact_status=rules.contact_status(primary), notes=notes)
        self.repo.create_family(family)
        for position, person in enumerate(x for x in ([primary] if primary else []) + others if x):
            if not str(person.get("full_name") or "").strip():
                continue
            guardian = Guardian(school_id=self.school_id, full_name=str(person["full_name"]).strip(),
                                **{k: person.get(k) for k in ("phone", "email", "address", "occupation", "notes")})
            self.repo.create_guardian(guardian)
            self.repo.link_guardian(self.school_id, family_id=family.id, guardian_id=guardian.id, role=str(person.get("role") or GuardianRole.TUTEUR.value),
                                    is_primary=bool(person.get("is_primary", position == 0)))
        self._remember(query, family.id, confidence if confidence in {"CERTAIN", "POSSIBLE", "NONE"} else "NONE", 0, "CREATED_NEW")
        return family.id

    # ------------------------------------------------------------------------------------------------ the child
    def _pupil(self, child: Row, existing: Row | None, family_id: UUID) -> tuple[UUID, str]:
        if existing:
            rules.check_same_family(existing, family_id, "Réinscription interdite hors du foyer permanent de l’élève")
            return UUID(str(existing["id"])), "REENROLLMENT"
        student = Student(school_id=self.school_id, family_id=family_id, matricule=self.repo.next_code(self.school_id, "STUDENT", "ELV"),
                          **{k: str(child[k]) for k in ("last_name", "middle_name", "first_name")},
                          **{k: child.get(k) for k in ("gender", "birth_date", "birth_place", "nationality", "address", "previous_school", "notes")})
        self.repo.create_student(student)
        return student.id, "TRANSFER_IN" if child.get("origin") == "TRANSFER_IN" else "NEW"

    def _grant(self, kind: BenefitKind, student_id: UUID, year_id: UUID, reference: str, policy: Row | None) -> None:
        self.repo.add_benefit(StudentBenefit(school_id=self.school_id, student_id=student_id, academic_year_id=year_id, kind=kind, source_reference=reference,
                                             selected_explicitly=True, **rules.benefit_terms(policy)))
