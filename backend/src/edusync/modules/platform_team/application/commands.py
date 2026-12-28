"""Use cases that change the platform team. Every one is audited and replays its first answer for the same key."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from edusync.modules.platform_team.domain import team as rules
from edusync.modules.platform_team.domain.team import MANAGER_ROLE, Governor, TeamRole
from edusync.modules.platform_team.ports.team import Invitations, Journal, MemberBook, PasswordLinks, Passwords, RoleBook, SecondFactor, SignInLock
from edusync.shared.application.context import ActorContext
from edusync.shared.application.errors import NotFound, Refused

Result = dict[str, Any]


def _governor(actor: ActorContext) -> Governor:
    return Governor(actor.user_id, actor.permissions)


def expire_grants(members: MemberBook, journal: Journal) -> None:
    """An individual right stops counting by itself at its date; this only writes its end in the journal, once."""
    for g in members.expire_grants():
        journal.record_expiry(g["user_id"], {"capability_code": g["capability_code"], "valid_until": g["valid_until"].isoformat()})


@dataclass(slots=True)
class RoleCommands:
    roles: RoleBook
    members: MemberBook
    journal: Journal

    def create(self, actor: ActorContext, *, code: str, label: str, description: str, capabilities: Iterable[str], key: str) -> Result:
        code = rules.role_code(code)
        if first := self.journal.first_result(actor, key, "PLATFORM_ROLE_CREATED"):
            return first
        caps = _governor(actor).check_delegation(self.roles.catalog(), capabilities)
        if self.roles.role_named(code):
            raise Refused(rules.CODE_TAKEN)
        role_id = self.roles.add_role(code, label.strip(), description.strip(), caps, by=actor.user_id)
        result = {"id": str(role_id), "code": code, "status": "DRAFT", "capabilities": caps, "version": 1}
        self.journal.record(actor, "PLATFORM_ROLE_CREATED", "PlatformRole", role_id, new=result, key=key)
        return result

    def _locked(self, role_id: UUID) -> TeamRole:
        role = self.roles.role(role_id, lock=True)
        if role is None:
            raise NotFound("Rôle introuvable")
        return role

    def update(self, actor: ActorContext, role_id: UUID, *, label: str, description: str, capabilities: Iterable[str], version: int, reason: str | None,
               key: str) -> Result:
        role = self._locked(role_id)
        role.check_change(version, reason)
        caps = _governor(actor).check_delegation(self.roles.catalog(), capabilities)
        members = len(self.roles.holders(role_id))
        self.roles.change_role(role_id, label.strip(), description.strip(), caps)
        added, removed = role.differences(caps)
        new = {"label": label.strip(), "description": description.strip(), "capabilities": caps, "version": role.version + 1, "added": added, "removed": removed,
               "members_affected": members}
        self.journal.record(actor, "PLATFORM_ROLE_UPDATED", "PlatformRole", role_id, reason=(reason or "").strip() or None, key=key, new=new,
                            old={"label": role.label, "description": role.description, "capabilities": list(role.capabilities), "version": role.version})
        return {"id": str(role_id), **new}

    def activate(self, actor: ActorContext, role_id: UUID, *, reason: str, key: str) -> Result:
        role = self._locked(role_id)
        role.check_status_change()
        if role.status == "ACTIVE":
            return {"id": str(role_id), "status": "ACTIVE", "unchanged": True}
        role.check_activation()
        _governor(actor).check_delegation(self.roles.catalog(), role.capabilities)
        return self._status_changed(actor, role_id, role, "ACTIVE", "PLATFORM_ROLE_ACTIVATED", 0, reason, key)

    def archive(self, actor: ActorContext, role_id: UUID, *, reason: str, key: str) -> Result:
        role = self._locked(role_id)
        role.check_status_change()
        if role.status == "ARCHIVED":
            return {"id": str(role_id), "status": "ARCHIVED", "unchanged": True}
        holders = self.roles.holders(role_id)
        result = self._status_changed(actor, role_id, role, "ARCHIVED", "PLATFORM_ROLE_ARCHIVED", len(holders), reason, key)
        for user_id in holders:       # individual rights never survive the last role
            if not self.members.active_role_codes(user_id):
                self.members.end_grants(user_id, by=actor.user_id, reason=reason)
        return result

    def _status_changed(self, actor, role_id, role, status, action, affected, reason, key) -> Result:
        self.roles.set_role_status(role_id, status)
        self.journal.record(actor, action, "PlatformRole", role_id, reason=reason, old={"status": role.status}, new={"status": status, "users_losing_role": affected}, key=key)
        return {"id": str(role_id), "status": status, "users_losing_role": affected}

    def clone(self, actor: ActorContext, role_id: UUID, *, code: str, label: str, key: str) -> Result:
        code = rules.role_code(code, "Code de rôle invalide.")
        if first := self.journal.first_result(actor, key, "PLATFORM_ROLE_CLONED"):
            return first
        source = self.roles.role(role_id)
        if source is None:
            raise NotFound("Rôle introuvable")
        catalog = self.roles.catalog()       # a standard role may be a starting point, but its reserved rights never travel
        caps = _governor(actor).check_delegation(catalog, [x for x in source.capabilities if not catalog.get(x, {}).get("reserved")])
        new_id = self.roles.add_role(code, label.strip(), source.description, caps, by=actor.user_id, cloned_from=role_id)
        result = {"id": str(new_id), "code": code, "status": "DRAFT", "capabilities": caps, "cloned_from": source.code, "version": 1}
        self.journal.record(actor, "PLATFORM_ROLE_CLONED", "PlatformRole", new_id, new=result, key=key)
        return result


@dataclass(slots=True)
class MemberCommands:
    roles: RoleBook
    members: MemberBook
    journal: Journal
    passwords: Passwords
    invitations: Invitations
    clock: Callable[[], datetime] = field(default=lambda: datetime.now(timezone.utc))

    # ------------------------------------------------------------------------------------------------ entering and leaving
    def _guard(self, actor: ActorContext, user_id: UUID) -> None:
        _governor(actor).check_target(user_id, self.members.permissions_of(user_id))

    def _assignable(self, actor: ActorContext, codes: Iterable[str]) -> list[TeamRole]:
        roles = []
        for code in sorted({x.strip().upper() for x in codes}):
            role = self.roles.role_named(code)
            if role is None or role.status != "ACTIVE":
                raise Refused(f"Rôle plateforme actif introuvable : {code}", 422)
            if not _governor(actor).holds_all(role.capabilities):
                raise Refused(f"Vous ne pouvez pas attribuer le rôle {role.label} : il contient des capacités que vous n’avez pas.", 403)
            roles.append(role)
        return roles

    def _enter(self, actor: ActorContext, user_id: UUID, roles: list[TeamRole], reason: str) -> None:
        for role in roles:
            self.members.give_role(user_id, role.id, by=actor.user_id, reason=reason)
        self.members.set_platform_account(user_id, True)
        self.members.set_status(user_id, "ACTIVE", reason=reason, by=actor.user_id)

    def create(self, actor: ActorContext, *, email: str, full_name: str, role_codes: Iterable[str], reason: str, delivery: str, key: str) -> Result:
        """« Nouvelle identité ». The temporary password is returned once: never in the journal, never on a replay."""
        if delivery == "INVITATION" and not self.invitations.available:
            raise Refused("L’envoi d’e-mails n’est pas configuré : choisissez le mot de passe provisoire.", 422)
        if first := self.journal.first_result(actor, key, "PLATFORM_USER_CREATED"):
            return first
        roles = self._assignable(actor, role_codes)
        email, name, invite = email.strip().lower(), full_name.strip(), delivery == "INVITATION"
        if self.members.email_known(email):
            raise Refused(rules.EMAIL_TAKEN)
        password = self.passwords.unusable() if invite else self.passwords.temporary()
        user_id = self.members.create_account(email, name, self.passwords.hash(password), must_change_password=not invite)
        self._enter(actor, user_id, roles, reason)
        if invite:
            self.invitations.send(user_id=user_id, email=email, full_name=name, created_by=actor.user_id)
        result = {"id": str(user_id), "email": email, "full_name": name, "roles": [r.code for r in roles], "delivery": delivery, "origin": "NEW_IDENTITY"}
        self.journal.record(actor, "PLATFORM_USER_CREATED", "User", user_id, reason=reason, new=result, key=key)
        return {**result, "temporary_password": None if invite else password}

    def add_existing(self, actor: ActorContext, user_id: UUID, *, role_codes: Iterable[str], reason: str, key: str) -> Result:
        """« Utilisateur existant »: the same identity; its schools and local roles are untouched."""
        if first := self.journal.first_result(actor, key, "PLATFORM_MEMBER_ADDED"):
            return first
        user = self.members.account(user_id, lock=True)
        if user is None:
            raise NotFound("Compte introuvable")
        rules.check_new_member(_governor(actor), user_id, active=user["active"], member=self.members.is_member(user_id))
        roles = self._assignable(actor, role_codes)
        self._enter(actor, user_id, roles, reason)
        result = {"id": str(user_id), "email": user["email"], "full_name": user["full_name"], "roles": [r.code for r in roles], "origin": "EXISTING_ACCOUNT",
                  "school_memberships_kept": self.members.school_memberships(user_id)}
        self.journal.record(actor, "PLATFORM_MEMBER_ADDED", "User", user_id, reason=reason, new=result, key=key)
        return result

    def remove_access(self, actor: ActorContext, user_id: UUID, *, reason: str, key: str) -> Result:
        if first := self.journal.first_result(actor, key, "PLATFORM_ACCESS_REVOKED"):
            return first
        self.members.lock_managers()
        self.members.lock_account(user_id)
        self._guard(actor, user_id)
        if not self.members.is_member(user_id):
            raise NotFound("Ce compte n’a pas d’accès plateforme.")
        if MANAGER_ROLE in self.members.active_role_codes(user_id):
            rules.check_a_manager_remains(self.members.active_managers(exclude=user_id))
        roles = sorted(self.members.end_all_roles(user_id, reason))
        rights = sorted(self.members.end_grants(user_id, by=actor.user_id, reason=reason))
        self.members.set_platform_account(user_id, False)
        result = {"user_id": str(user_id), "roles_ended": roles, "capabilities_ended": rights, "sessions_revoked": self.members.end_sessions(user_id, "PLATFORM_ACCESS_REVOKED"),
                  "invitations_revoked": self.members.end_invitations(user_id), "school_memberships_kept": self.members.school_memberships(user_id)}
        self.journal.record(actor, "PLATFORM_ACCESS_REVOKED", "User", user_id, reason=reason, old={"roles": roles, "capabilities": rights}, new=result, key=key)
        return result

    def resend_invitation(self, actor: ActorContext, user_id: UUID, *, reason: str, key: str) -> Result:
        if not self.invitations.available:
            raise Refused("L’envoi d’e-mails n’est pas configuré.", 422)
        if first := self.journal.first_result(actor, key, "PLATFORM_INVITATION_RESENT"):
            return first
        user = self.members.account(user_id, lock=True)
        if user is None or not self.members.is_member(user_id):
            raise NotFound(rules.NOT_A_MEMBER)
        self._guard(actor, user_id)
        state = self.members.invitation_state(user_id)
        rules.check_invitation_can_be_resent(state, user["active"])
        self.invitations.send(user_id=user_id, email=user["email"], full_name=user["full_name"], created_by=actor.user_id)
        result = {"user_id": str(user_id), "previous_state": state, "resent": True}
        self.journal.record(actor, "PLATFORM_INVITATION_RESENT", "User", user_id, reason=reason, new=result, key=key)
        return result

    # ------------------------------------------------------------------------------------------------ rights
    def grant(self, actor: ActorContext, user_id: UUID, *, capability: str, until: datetime | None, reason: str, key: str) -> Result:
        """One more right for this person; the role is never modified."""
        capability, until = capability.strip(), rules.end_of_grant(until, self.clock())
        if first := self.journal.first_result(actor, key, "PLATFORM_CAPABILITY_GRANTED"):
            return first
        expire_grants(self.members, self.journal)
        self.members.lock_account(user_id)
        self._guard(actor, user_id)
        rules.check_can_complete(has_role=bool(self.members.active_role_codes(user_id)), usable=self.members.usable(user_id))
        _governor(actor).check_delegation(self.roles.catalog(), [capability])
        before = self.members.permissions_of(user_id)
        if capability in before:
            raise Refused("Ce compte détient déjà cette capacité (par un rôle ou une attribution individuelle).")
        self.members.grant(user_id, capability, until, by=actor.user_id, reason=reason.strip())
        after = self.members.permissions_of(user_id)
        result = {"user_id": str(user_id), "capability_code": capability, "valid_until": until.isoformat() if until else None,
                  "effective_before": len(before), "effective_after": len(after), "added": sorted(after - before)}
        self.journal.record(actor, "PLATFORM_CAPABILITY_GRANTED", "User", user_id, reason=reason, new=result, key=key)
        return result

    def end_grant(self, actor: ActorContext, user_id: UUID, *, capability: str, reason: str, key: str) -> Result:
        if first := self.journal.first_result(actor, key, "PLATFORM_CAPABILITY_REVOKED"):
            return first
        self.members.lock_account(user_id)
        self._guard(actor, user_id)
        before = self.members.permissions_of(user_id)
        if not self.members.end_grant(user_id, capability, by=actor.user_id, reason=reason.strip()):
            raise NotFound("Aucune capacité supplémentaire active de ce type pour ce compte.")
        after = self.members.permissions_of(user_id)
        result = {"user_id": str(user_id), "capability_code": capability, "effective_before": len(before), "effective_after": len(after), "removed": sorted(before - after)}
        self.journal.record(actor, "PLATFORM_CAPABILITY_REVOKED", "User", user_id, reason=reason, new=result, key=key)
        return result

    def assign_role(self, actor: ActorContext, user_id: UUID, *, code: str, reason: str, key: str) -> Result:
        if first := self.journal.first_result(actor, key, "PLATFORM_ROLE_ASSIGNED"):
            return first
        self.members.lock_account(user_id)
        self._guard(actor, user_id)
        role = self.roles.role_named(code.strip().upper())
        if role is None or role.status != "ACTIVE":
            raise NotFound("Rôle plateforme actif introuvable")
        if not _governor(actor).holds_all(role.capabilities):
            raise Refused("Vous ne pouvez pas attribuer un rôle contenant des capacités que vous n’avez pas.", 403)
        user = self.members.account(user_id)
        if user is None or not user["active"]:
            raise NotFound("Compte actif introuvable")
        before = self.members.permissions_of(user_id)
        if not self.members.give_role(user_id, role.id, by=actor.user_id, reason=reason):
            return {"user_id": str(user_id), "role_code": role.code, "status": "already_assigned"}
        self.members.set_platform_account(user_id, True)
        after = self.members.permissions_of(user_id)
        result = {"user_id": str(user_id), "role_code": role.code, "status": "assigned", "effective_before": len(before), "effective_after": len(after),
                  "added": sorted(after - before)}
        self.journal.record(actor, "PLATFORM_ROLE_ASSIGNED", "User", user_id, reason=reason, new=result, key=key)
        return result

    def end_role(self, actor: ActorContext, user_id: UUID, *, code: str, reason: str, key: str) -> Result:
        code = code.strip().upper()
        if first := self.journal.first_result(actor, key, "PLATFORM_ROLE_REVOKED"):
            return first
        if code == MANAGER_ROLE:
            self.members.lock_managers()
        self.members.lock_account(user_id)
        self._guard(actor, user_id)
        if code == MANAGER_ROLE:
            rules.check_a_manager_remains(self.members.active_managers(exclude=user_id))
        if not self.members.end_role(user_id, code, reason):
            raise NotFound("Attribution active introuvable")
        ended = [] if self.members.active_role_codes(user_id) else self.members.end_grants(user_id, by=actor.user_id, reason=reason)
        remaining, sessions = self.members.permissions_of(user_id), 0
        if not remaining:
            self.members.set_platform_account(user_id, False)
            sessions = self.members.end_sessions(user_id, "PLATFORM_ROLE_REVOKED")
        result = {"user_id": str(user_id), "role_code": code, "status": "revoked", "sessions_revoked": sessions, "remaining_capabilities": len(remaining),
                  "capabilities_ended": ended}
        self.journal.record(actor, "PLATFORM_ROLE_REVOKED", "User", user_id, reason=reason, old={"role_code": code}, new=result, key=key)
        return result

    # ------------------------------------------------------------------------------------------------ state and sessions
    def suspend(self, actor: ActorContext, user_id: UUID, *, reason: str, key: str) -> Result:
        """Temporary: roles and rights are kept."""
        self.members.lock_managers()
        return self._set_status(actor, user_id, "SUSPENDED", "PLATFORM_USER_SUSPENDED", reason, key)

    def reactivate(self, actor: ActorContext, user_id: UUID, *, reason: str, key: str) -> Result:
        return self._set_status(actor, user_id, "ACTIVE", "PLATFORM_USER_REACTIVATED", reason, key)

    def _set_status(self, actor, user_id, status, action, reason, key) -> Result:
        self.members.lock_account(user_id)
        self._guard(actor, user_id)
        if not self.members.ever_member(user_id):
            raise NotFound(rules.NOT_A_MEMBER)
        current, suspended = self.members.status(user_id), status == "SUSPENDED"
        if current == status:
            return {"user_id": str(user_id), "platform_status": status, "unchanged": True}
        if suspended and self.members.holds_role(user_id, MANAGER_ROLE):
            rules.check_a_manager_remains(self.members.active_managers(exclude=user_id))
        self.members.set_status(user_id, status, reason=reason, by=actor.user_id)
        ended = self.members.end_sessions(user_id, "PLATFORM_ACCOUNT_SUSPENDED") if suspended else 0
        self.journal.record(actor, action, "User", user_id, reason=reason, old={"platform_status": current}, new={"platform_status": status, "sessions_revoked": ended}, key=key)
        return {"user_id": str(user_id), "platform_status": status, "sessions_revoked": ended}

    def end_session(self, actor: ActorContext, user_id: UUID, session_id: UUID, *, reason: str, key: str) -> Result:
        self._guard(actor, user_id)
        if not self.members.end_session(user_id, session_id):
            raise NotFound("Session active introuvable pour ce compte")
        self.journal.record(actor, "PLATFORM_USER_SESSION_REVOKED", "User", user_id, reason=reason, new={"session_id": str(session_id)}, key=key)
        return {"user_id": str(user_id), "session_id": str(session_id), "revoked": True}

    def end_sessions(self, actor: ActorContext, user_id: UUID, *, reason: str, key: str) -> Result:
        self._guard(actor, user_id)
        ended = self.members.end_sessions(user_id, "PLATFORM_ADMIN_REVOKED")
        self.journal.record(actor, "PLATFORM_USER_SESSIONS_REVOKED", "User", user_id, reason=reason, new={"sessions_revoked": ended}, key=key)
        return {"user_id": str(user_id), "sessions_revoked": ended}


@dataclass(slots=True)
class RescueCommands:
    """A lost password or a lost phone: another Manager helps, with a reason. Never on one's own account."""
    members: MemberBook
    journal: Journal
    passwords: Passwords
    second_factor: SecondFactor
    name_of: Callable[[UUID], str]
    links: PasswordLinks
    lock: SignInLock

    def _reached(self, actor: ActorContext, user_id: UUID) -> None:
        self.members.lock_account(user_id)
        _governor(actor).check_target(user_id, self.members.permissions_of(user_id))
        if not self.members.ever_member(user_id):
            raise NotFound(rules.NOT_A_MEMBER)

    def _replace_password(self, user_id: UUID, password: str) -> int:
        """The account moves on, so every session of every space ends."""
        self.members.set_password(user_id, self.passwords.hash(password))
        if user := self.members.account(user_id):
            self.lock.lift(user["email"])
        return self.members.end_sessions(user_id, "PASSWORD_RESET", every_space=True)

    def reset_password(self, actor: ActorContext, user_id: UUID, *, new_password: str | None, reason: str, key: str) -> Result:
        if first := self.journal.first_result(actor, key, "PLATFORM_USER_PASSWORD_RESET"):
            return first
        self._reached(actor, user_id)
        password = new_password or self.passwords.temporary()
        ended = self._replace_password(user_id, password)
        self.journal.record(actor, "PLATFORM_USER_PASSWORD_RESET", "User", user_id, reason=reason, new={"sessions_revoked": ended}, key=key)
        return {"user_id": str(user_id), "sessions_revoked": ended, "temporary_password": None if new_password else password}

    def send_password_link(self, actor: ActorContext, user_id: UUID, *, reason: str, key: str) -> Result:
        """The person chooses alone: nobody reads a password, and the second factor stays. Nothing changes until the link is used."""
        if not self.links.available:
            raise Refused("L’envoi d’e-mails n’est pas configuré : réinitialisez le mot de passe.", 422)
        if first := self.journal.first_result(actor, key, "PLATFORM_PASSWORD_LINK_SENT"):
            return first
        self._reached(actor, user_id)
        user = self.members.account(user_id)
        if user is None:
            raise NotFound(rules.NOT_A_MEMBER)
        rules.check_password_link(self.members.invitation_state(user_id), active=user["active"], suspended=self.members.status(user_id) == "SUSPENDED")
        self.links.send(user_id=user_id, email=user["email"], full_name=user["full_name"], created_by=actor.user_id)
        result = {"user_id": str(user_id), "sent": True}
        self.journal.record(actor, "PLATFORM_PASSWORD_LINK_SENT", "User", user_id, reason=reason, new=result, key=key)
        return result

    def reset_second_factor(self, actor: ActorContext, user_id: UUID, *, new_password: str | None, reset_password: bool, reason: str, key: str) -> Result:
        """There is no master code and no reset by e-mail: the Manager checks the identity, then this is audited."""
        if first := self.journal.first_result(actor, key, "PLATFORM_USER_MFA_RESET"):
            return first
        self._reached(actor, user_id)
        removed = self.second_factor.reset(user_id=user_id, reason="RESET_BY_MANAGER")
        sessions = self.members.end_sessions(user_id, "MFA_RESET")
        issued = self.passwords.temporary() if reset_password and not new_password else None
        password = new_password or issued
        if password:
            sessions += self._replace_password(user_id, password)
        self.second_factor.notify_security(user_id=user_id, title=rules.SECOND_FACTOR_RESET,
                                           body=rules.second_factor_reset_letter(self.name_of(actor.user_id), password_reset=bool(password), reason=reason))
        result = {"user_id": str(user_id), "mfa_reset": True, "password_reset": bool(password), "sessions_revoked": sessions, **removed}
        self.journal.record(actor, "PLATFORM_USER_MFA_RESET", "User", user_id, reason=reason, new=result, key=key)
        return {**result, "temporary_password": issued}      # returned once; never in the journal, never on a replay
