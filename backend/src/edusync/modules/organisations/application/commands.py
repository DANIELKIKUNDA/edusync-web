"""What the platform does with an organisation. Each command loads, asks the domain, saves, tells and leaves a trace."""
from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from edusync.modules.audit.domain.audit import AuditRecord
from edusync.modules.audit.ports.repositories import AuditRepository
from edusync.modules.organisations.domain.attachment import DIRECTION_ROLES, attached_news, check_attach, detached_news, policy_news
from edusync.modules.organisations.domain.members import check_role
from edusync.modules.organisations.domain.organisation import Contact, Organisation, clean_reason
from edusync.modules.organisations.domain.policy import Policy
from edusync.modules.organisations.ports.registry import Accounts, Attachments, Members, OrganisationRegistry, Person, SchoolDirection, SchoolModules
from edusync.shared.application.context import ActorContext
from edusync.shared.application.errors import NotFound, Refused


@dataclass(frozen=True, slots=True)
class Description:
    name: str
    kind: str
    contact: Contact


@dataclass(frozen=True, slots=True)
class PolicyChoice:
    subjects: Collection[str]
    dropout_alert: int
    payment_alert: int
    version: int


@dataclass(slots=True)
class _Traced:
    audit: AuditRepository
    actor: ActorContext

    def trace(self, action: str, organisation_id: UUID, *, school_id: UUID | None = None, reason: str | None = None,
              before: dict[str, Any] | None = None, after: dict[str, Any] | None = None) -> None:
        a = self.actor
        self.audit.append(AuditRecord(action=action, entity_type="Organisation", entity_id=organisation_id, actor_user_id=a.user_id, school_id=school_id,
                                      source=a.source, reason=reason, old_data=before, new_data=after, correlation_id=a.correlation_id, idempotency_key=a.idempotency_key))


def _loaded(registry: OrganisationRegistry, organisation_id: UUID) -> tuple[Organisation, Policy]:
    found = registry.load(organisation_id)
    if found is None:
        raise NotFound("Organisation introuvable")
    return found


def _identity(o: Organisation) -> dict[str, Any]:
    return {"code": o.code, "name": o.name, "kind": o.kind, "status": o.status, "contact_name": o.contact.name, "contact_phone": o.contact.phone,
            "contact_email": o.contact.email}


def _choices(p: Policy) -> dict[str, Any]:
    return {"visible": sorted(p.visible), "dropout_alert": p.dropout_alert, "payment_alert": p.payment_alert}


@dataclass(slots=True)
class SchoolNews:
    """The direction of a school always learns what its organisation sees."""
    direction: SchoolDirection
    modules: SchoolModules

    def attached(self, organisation: Organisation, policy: Policy, school_id: UUID) -> None:
        self.direction.tell(school_id, DIRECTION_ROLES, *attached_news(organisation, policy, self.modules.active_codes(school_id)))

    def detached(self, organisation: Organisation, school_id: UUID) -> None:
        self.direction.tell(school_id, DIRECTION_ROLES, *detached_news(organisation))

    def policy_changed(self, organisation: Organisation, before: Policy, after: Policy, schools: Collection[UUID]) -> None:
        if before.visible == after.visible:
            return
        for school_id in schools:
            self.direction.tell(school_id, DIRECTION_ROLES, *policy_news(organisation, after, self.modules.active_codes(school_id)))


@dataclass(slots=True)
class OrganisationHandler(_Traced):
    registry: OrganisationRegistry
    attachments: Attachments
    news: SchoolNews

    def create(self, wanted: Description) -> UUID:
        organisation = Organisation.founded(number=self.registry.next_number(), name=wanted.name, kind=wanted.kind, contact=wanted.contact)
        policy = Policy.model(organisation.kind)
        self.registry.add(organisation, policy, self.actor.user_id)
        self.trace("ORGANISATION_CREATED", organisation.id, after={**_identity(organisation), **_choices(policy)})
        return organisation.id

    def describe(self, organisation_id: UUID, wanted: Description, *, version: int) -> None:
        before, policy = _loaded(self.registry, organisation_id)
        after = before.described(name=wanted.name, kind=wanted.kind, contact=wanted.contact, version=version)
        self.registry.save(after)
        self._keep_policy(after, policy, policy.for_kind(after.kind))
        self.trace("ORGANISATION_UPDATED", organisation_id, before=_identity(before), after=_identity(after))

    def suspend(self, organisation_id: UUID, reason: str) -> None:
        self._switch(organisation_id, "ORGANISATION_SUSPENDED", Organisation.suspended, reason)

    def reopen(self, organisation_id: UUID, reason: str) -> None:
        self._switch(organisation_id, "ORGANISATION_REOPENED", Organisation.reopened, reason)

    def set_policy(self, organisation_id: UUID, choice: PolicyChoice) -> None:
        organisation, before = _loaded(self.registry, organisation_id)
        after = before.changed(choice.subjects, dropout_alert=choice.dropout_alert, payment_alert=choice.payment_alert, version=choice.version)
        self._keep_policy(organisation, before, after)

    def _keep_policy(self, organisation: Organisation, before: Policy, after: Policy) -> None:
        if after == before:
            return
        self.registry.save_policy(organisation.id, after, self.actor.user_id)
        self.news.policy_changed(organisation, before, after, self.attachments.schools_of(organisation.id))
        self.trace("ORGANISATION_POLICY_CHANGED", organisation.id, before=_choices(before), after=_choices(after))

    def _switch(self, organisation_id: UUID, action: str, change, reason: str) -> None:
        reason = clean_reason(reason)
        before, _ = _loaded(self.registry, organisation_id)
        after = change(before)
        self.registry.save(after)
        self.trace(action, organisation_id, reason=reason, before={"status": before.status}, after={"status": after.status})


@dataclass(slots=True)
class AttachmentHandler(_Traced):
    registry: OrganisationRegistry
    attachments: Attachments
    news: SchoolNews

    def attach(self, organisation_id: UUID, school_id: UUID) -> None:
        organisation, policy = _loaded(self.registry, organisation_id)
        school = self.attachments.school(school_id)
        if school is None:
            raise NotFound("École introuvable")
        check_attach(organisation, school, self.attachments.organisation_of(school_id))
        self.attachments.attach(organisation_id, school_id, self.actor.user_id)
        self.news.attached(organisation, policy, school_id)
        self.trace("ORGANISATION_SCHOOL_ATTACHED", organisation_id, school_id=school_id, after={"organisation": organisation.name, "school": school["name"]})

    def detach(self, organisation_id: UUID, school_id: UUID, reason: str) -> None:
        reason = clean_reason(reason)
        organisation, _ = _loaded(self.registry, organisation_id)
        if not self.attachments.detach(organisation_id, school_id, self.actor.user_id, reason):
            raise NotFound("Cette école ne fait pas partie de cette organisation")
        self.news.detached(organisation, school_id)
        self.trace("ORGANISATION_SCHOOL_DETACHED", organisation_id, school_id=school_id, reason=reason, before={"organisation": organisation.name})


@dataclass(slots=True)
class MemberHandler(_Traced):
    registry: OrganisationRegistry
    members: Members
    accounts: Accounts

    def add(self, organisation_id: UUID, *, email: str, full_name: str, role: str) -> Person:
        """An account that already exists (the promoter of a school) keeps its password and gains a second space."""
        organisation, _ = _loaded(self.registry, organisation_id)
        role, email = check_role(role), email.strip().lower()
        person = self.accounts.find(email)
        if person is not None and not person.active:
            raise Refused("Ce compte est désactivé.")
        if person is not None and self.members.role_of(organisation_id, person.id):
            raise Refused("Cette personne fait déjà partie de l’organisation.")
        person = person or self.accounts.open(email, full_name.strip())
        self.members.add(organisation_id, person.id, role, self.actor.user_id)
        self.trace("ORGANISATION_MEMBER_ADDED", organisation_id, after={"organisation": organisation.name, "user_id": str(person.id), "role": role,
                                                                        "account": "CREATED" if person.temporary_password else "EXISTING"})
        return person

    def change_role(self, organisation_id: UUID, user_id: UUID, role: str) -> None:
        _loaded(self.registry, organisation_id)
        role, before = check_role(role), self.members.role_of(organisation_id, user_id)
        if before is None:
            raise NotFound("Cette personne ne fait pas partie de l’organisation")
        if before != role:
            self.members.change_role(organisation_id, user_id, role)
            self.trace("ORGANISATION_MEMBER_ROLE_CHANGED", organisation_id, before={"user_id": str(user_id), "role": before}, after={"user_id": str(user_id), "role": role})

    def withdraw(self, organisation_id: UUID, user_id: UUID, reason: str) -> None:
        reason = clean_reason(reason)
        _loaded(self.registry, organisation_id)
        if not self.members.withdraw(organisation_id, user_id, self.actor.user_id):
            raise NotFound("Cette personne ne fait pas partie de l’organisation")
        self.trace("ORGANISATION_MEMBER_WITHDRAWN", organisation_id, reason=reason, before={"user_id": str(user_id)})
