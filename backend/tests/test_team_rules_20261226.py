"""The platform team, its second factor and the first installation, on in-memory ports: what is refused, in which order, and
what is written. (The same behaviour over HTTP, with real concurrency: tools/local/team_probe.py.)"""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from edusync.modules.iam.application.platform_mfa import SecondFactor
from edusync.modules.iam.domain.second_factor import Challenge, FactorRules, MfaSecretUnreadable
from edusync.modules.platform_team.application.commands import MemberCommands, RescueCommands, RoleCommands
from edusync.modules.platform_team.domain.team import MANAGER_ROLE, TEAM_CAP, TeamRole
from edusync.modules.setup.domain.installation import SetupGate
from edusync.shared.application.context import ActorContext
from edusync.shared.application.errors import NotFound
from edusync.shared.domain.errors import RuleViolation

RIGHTS = {TEAM_CAP: False, "platform.audit.read": False, "platform.schools.read": False, "platform.root": True}
NOW = datetime(2026, 12, 26, tzinfo=timezone.utc)


class Team:
    """Roles, members and journal in memory. `calls` keeps the order of the locks."""
    def __init__(self):
        self.calls, self.accounts, self.held, self.grants, self.sessions, self.lines = [], {}, {}, {}, {}, []
        self.passwords, self.statuses, self.told, self.sent, self.ended_grants = {}, {}, [], [], []
        self.roles = {c: TeamRole(uuid4(), c, c.title(), "", k, "ACTIVE", 1, caps) for c, k, caps in (
            (MANAGER_ROLE, "PLATFORM_STANDARD", (TEAM_CAP, "platform.audit.read", "platform.schools.read")), ("SUPPORT", "PLATFORM_CUSTOM", ("platform.schools.read",)))}

    # --- roles
    def catalog(self): return {c: {"label": c, "group_name": "G", "risk": None, "reserved": r, "reserved_reason": None} for c, r in RIGHTS.items()}
    def role(self, role_id, lock=False): return next((r for r in self.roles.values() if r.id == role_id), None)
    def role_named(self, code): return self.roles.get(code)
    def holders(self, role_id): return [u for u, codes in self.held.items() if self.role(role_id).code in codes]
    def add_role(self, code, label, description, capabilities, *, by, cloned_from=None):
        self.roles[code] = TeamRole(uuid4(), code, label, description, "PLATFORM_CUSTOM", "DRAFT", 1, tuple(capabilities)); return self.roles[code].id
    def change_role(self, role_id, label, description, capabilities): self.changed = tuple(capabilities)
    def set_role_status(self, role_id, status):
        r = self.role(role_id); self.roles[r.code] = TeamRole(r.id, r.code, r.label, r.description, r.kind, status, r.version + 1, r.capabilities)

    # --- members
    def person(self, *codes, active=True):
        u = uuid4(); self.accounts[u] = {"id": u, "email": f"{u}@x.cd", "full_name": "Personne", "active": active}; self.held[u] = set(codes); self.grants[u] = set(); return u
    def lock_managers(self): self.calls.append("managers")
    def lock_account(self, user_id): self.calls.append("account")
    def account(self, user_id, lock=False): return self.accounts.get(user_id)
    def email_known(self, email): return any(a["email"] == email for a in self.accounts.values())
    def usable(self, user_id): return self.accounts[user_id]["active"] and self.status(user_id) == "ACTIVE"
    def create_account(self, email, full_name, password_hash, *, must_change_password):
        u = self.person(); self.accounts[u] |= {"email": email, "must_change": must_change_password}; self.passwords[u] = password_hash; return u
    def set_password(self, user_id, password_hash): self.passwords[user_id] = password_hash
    def set_platform_account(self, user_id, on): self.accounts[user_id]["platform"] = on
    def status(self, user_id): return self.statuses.get(user_id, "ACTIVE")
    def set_status(self, user_id, status, *, reason, by): self.statuses[user_id] = status
    def school_memberships(self, user_id): return 2
    def invitation_state(self, user_id): return "PENDING"
    def end_invitations(self, user_id): return 0
    def active_role_codes(self, user_id): return [c for c in self.held.get(user_id, ()) if self.roles[c].status == "ACTIVE"]
    def permissions_of(self, user_id):
        codes = self.active_role_codes(user_id)
        return frozenset({x for c in codes for x in self.roles[c].capabilities} | self.grants[user_id]) if codes else frozenset()
    def is_member(self, user_id): return bool(self.held.get(user_id))
    def ever_member(self, user_id): return user_id in self.held
    def holds_role(self, user_id, code): return code in self.held[user_id]
    def active_managers(self, exclude=None): return sum(MANAGER_ROLE in c and u != exclude and self.usable(u) for u, c in self.held.items())
    def give_role(self, user_id, role_id, *, by, reason):
        code = self.role(role_id).code; new = code not in self.held[user_id]; self.held[user_id].add(code); return new
    def end_role(self, user_id, code, reason):
        had = code in self.held[user_id]; self.held[user_id].discard(code); return had
    def end_all_roles(self, user_id, reason): codes = list(self.held[user_id]); self.held[user_id] = set(); return codes
    def grant(self, user_id, capability, until, *, by, reason): self.grants[user_id].add(capability)
    def end_grant(self, user_id, capability, *, by, reason): had = capability in self.grants[user_id]; self.grants[user_id].discard(capability); return int(had)
    def end_grants(self, user_id, *, by, reason): out = list(self.grants[user_id]); self.grants[user_id] = set(); return out
    def expire_grants(self): out, self.ended_grants = self.ended_grants, []; return out
    def end_session(self, user_id, session_id): return False
    def end_sessions(self, user_id, reason, *, every_space=False): self.calls.append(("sessions", every_space)); return 1

    # --- journal
    def first_result(self, actor, key, action): return next((l["new"] for l in self.lines if l["key"] == key and l["action"] == action), None)
    def record(self, actor, action, entity_type, entity_id, *, reason=None, old=None, new=None, key=None):
        self.lines.append({"action": action, "reason": reason, "old": old, "new": new, "key": key})
    def record_expiry(self, user_id, old): self.lines.append({"action": "EXPIRED", "old": old, "key": None})
    def actions(self): return [l["action"] for l in self.lines]


class Outside:
    """Passwords, e-mails and second factor."""
    available = True
    def __init__(self, team): self.team = team
    def temporary(self): return "Provisoire-1"
    def unusable(self): return "Personne-ne-sait"
    def hash(self, password): return "h:" + password
    def send(self, **k): self.team.sent.append(k)
    def lift(self, email): self.team.lifted = email
    def reset(self, *, user_id, reason): return {"factors_revoked": 1}
    def notify_security(self, **k): self.team.told.append(k)


def world():
    t = Team(); chief = t.person(MANAGER_ROLE); out = Outside(t)
    actor = ActorContext(user_id=chief, school_id=None, membership_id=None, permissions=t.permissions_of(chief))
    return t, actor, MemberCommands(t, t, t, out, out, clock=lambda: NOW), RoleCommands(t, t, t), RescueCommands(t, t, out, out, lambda u: "Chef", out, out)


R = {"reason": "Motif valable", "key": "k1"}


def refused(status, call, words=""):
    with pytest.raises(RuleViolation) as e:
        call()
    assert e.value.status == status and words in str(e.value)


# ------------------------------------------------------------------------------------------------ the last Manager
@pytest.mark.parametrize("act", ["suspend", "remove_access", "end_role"])
def test_the_last_manager_can_never_leave_and_the_manager_lock_comes_first(act):
    t, actor, members, *_ = world()
    # someone who may govern without being a Manager: the only case where the target can be the last one
    governor = ActorContext(user_id=t.person("SUPPORT"), school_id=None, membership_id=None, permissions=actor.permissions)
    more = {"code": MANAGER_ROLE} if act == "end_role" else {}
    refused(409, lambda: getattr(members, act)(governor, actor.user_id, **more, **R), "dernier Manager")
    assert t.calls[:2] == ["managers", "account"] and t.lines == [] and MANAGER_ROLE in t.held[actor.user_id]
    t.person(MANAGER_ROLE)                                     # with a second one, it is possible
    getattr(members, act)(governor, actor.user_id, **more, **R)
    assert t.active_managers() == 1


def test_a_suspended_manager_does_not_count():
    t, actor, members, *_ = world()
    second = t.person(MANAGER_ROLE); members.suspend(actor, second, **R)
    governor = ActorContext(user_id=t.person("SUPPORT"), school_id=None, membership_id=None, permissions=actor.permissions)
    refused(409, lambda: members.suspend(governor, actor.user_id, reason="Motif valable", key="k2"))


# ------------------------------------------------------------------------------------------------ who may act on whom
def test_nobody_acts_on_themselves_nor_above_their_rights():
    t, actor, members, _, rescue = world()
    refused(403, lambda: members.grant(actor, actor.user_id, capability="platform.audit.read", until=None, **R), "propre compte")
    refused(403, lambda: rescue.reset_second_factor(actor, actor.user_id, new_password=None, reset_password=False, **R), "propre compte")
    small = ActorContext(user_id=t.person("SUPPORT"), school_id=None, membership_id=None, permissions=frozenset({TEAM_CAP}))
    refused(403, lambda: members.suspend(small, t.person(MANAGER_ROLE), **R), "que vous n’avez pas")


def test_a_right_is_delegated_only_by_who_holds_it_never_reserved_never_without_a_role():
    t, actor, members, *_ = world()
    helper = t.person("SUPPORT")
    refused(403, lambda: members.grant(actor, helper, capability="platform.root", until=None, **R), "réservées")
    refused(422, lambda: members.grant(actor, helper, capability="platform.nothing", until=None, **R), "inconnues")
    refused(409, lambda: members.grant(actor, t.person(), capability="platform.audit.read", until=None, **R), "complète un rôle")
    refused(422, lambda: members.grant(actor, helper, capability="platform.audit.read", until=NOW - timedelta(days=1), **R), "futur")
    out = members.grant(actor, helper, capability="platform.audit.read", until=NOW + timedelta(days=1), **R)
    assert (out["effective_before"], out["effective_after"], out["added"]) == (1, 2, ["platform.audit.read"])
    refused(409, lambda: members.grant(actor, helper, capability="platform.audit.read", until=None, reason="x", key="k2"), "déjà")


def test_individual_rights_end_with_the_last_role_and_expiry_is_written_once():
    t, actor, members, roles, _ = world()
    helper = t.person("SUPPORT"); t.grants[helper].add("platform.audit.read")
    assert members.end_role(actor, helper, code="SUPPORT", **R)["capabilities_ended"] == ["platform.audit.read"]
    assert t.accounts[helper]["platform"] is False and t.permissions_of(helper) == frozenset()
    other = t.person("SUPPORT"); t.grants[other].add("platform.audit.read")
    roles.archive(actor, t.roles["SUPPORT"].id, reason="Plus utile", key="k9")
    assert t.grants[other] == set()
    t.ended_grants = [{"user_id": other, "capability_code": "x", "valid_until": NOW}]
    for _ in range(2):
        with pytest.raises(RuleViolation): members.grant(actor, t.person(), capability="platform.audit.read", until=None, reason="x", key="z")
    assert t.actions().count("EXPIRED") == 1


# ------------------------------------------------------------------------------------------------ entering
def test_a_new_person_gets_a_link_or_a_password_shown_once_never_written():
    t, actor, members, *_ = world()
    new = dict(email=" Neuf@X.cd ", full_name="Neuf", role_codes=["SUPPORT"], reason="Motif valable")
    out = members.create(actor, **new, delivery="TEMPORARY", key="a")
    assert out["temporary_password"] == "Provisoire-1" and "temporary_password" not in t.lines[-1]["new"] and "Provisoire" not in str(t.lines)
    assert "temporary_password" not in members.create(actor, **new, delivery="TEMPORARY", key="a") and len(t.lines) == 1     # replay: the first answer
    refused(409, lambda: members.create(actor, **new, delivery="TEMPORARY", key="b"), "Utilisateur existant")
    linked = members.create(actor, **{**new, "email": "b@x.cd"}, delivery="INVITATION", key="c")
    assert linked["temporary_password"] is None and t.sent[-1]["email"] == "b@x.cd"
    members.invitations.available = False
    refused(422, lambda: members.create(actor, **{**new, "email": "c@x.cd"}, delivery="INVITATION", key="d"))


def test_an_existing_account_keeps_its_identity_and_its_schools():
    t, actor, members, *_ = world()
    teacher = t.person()
    out = members.add_existing(actor, teacher, role_codes=["SUPPORT"], **R)
    assert out["id"] == str(teacher) and out["school_memberships_kept"] == 2
    refused(409, lambda: members.add_existing(actor, teacher, role_codes=["SUPPORT"], reason="x", key="k2"), "déjà membre")
    refused(409, lambda: members.add_existing(actor, t.person(active=False), role_codes=["SUPPORT"], reason="x", key="k3"), "désactivé")
    with pytest.raises(NotFound): members.add_existing(actor, uuid4(), role_codes=["SUPPORT"], reason="x", key="k4")
    gone = members.remove_access(actor, teacher, reason="Motif valable", key="k5")
    assert gone["roles_ended"] == ["SUPPORT"] and gone["school_memberships_kept"] == 2


@pytest.mark.parametrize("act,more", [("suspend", {}), ("remove_access", {}), ("end_role", {"code": "SUPPORT"}), ("end_grant", {"capability": "platform.audit.read"}), ("resend_invitation", {})])
def test_every_change_is_written_with_its_reason(act, more):
    t, actor, members, *_ = world(); who = t.person("SUPPORT"); t.grants[who].add("platform.audit.read")
    getattr(members, act)(actor, who, **more, **R)
    assert len(t.lines) == 1 and t.lines[0]["reason"] == "Motif valable" and t.lines[0]["key"] == "k1"


# ------------------------------------------------------------------------------------------------ roles
def test_standard_roles_are_never_edited_and_an_active_one_asks_a_reason():
    t, actor, _, roles, _ = world()
    change = dict(label="Aide", description="", capabilities=["platform.schools.read", "platform.audit.read"], version=1, key="k")
    refused(403, lambda: roles.update(actor, t.roles[MANAGER_ROLE].id, reason="Motif valable", **change), "standard")
    refused(422, lambda: roles.update(actor, t.roles["SUPPORT"].id, reason=" ", **change), "Motif obligatoire")
    refused(409, lambda: roles.update(actor, t.roles["SUPPORT"].id, reason="Motif valable", **{**change, "version": 7}), "entre-temps")
    t.person("SUPPORT")
    out = roles.update(actor, t.roles["SUPPORT"].id, reason="Motif valable", **change)
    assert (out["added"], out["removed"], out["members_affected"]) == (["platform.audit.read"], [], 1)


def test_a_role_starts_as_a_draft_and_a_clone_never_carries_a_reserved_right():
    t, actor, _, roles, _ = world()
    t.roles["ROOT"] = TeamRole(uuid4(), "ROOT", "Root", "", "PLATFORM_STANDARD", "ACTIVE", 1, ("platform.root", "platform.audit.read"))
    out = roles.clone(actor, t.roles["ROOT"].id, code="copie_1", label="Copie", key="k")
    assert out["status"] == "DRAFT" and out["capabilities"] == ["platform.audit.read"]
    refused(409, lambda: roles.activate(actor, t.roles["SUPPORT"].id, reason="x", key="k") if t.set_role_status(t.roles["SUPPORT"].id, "ARCHIVED") is None else None, "brouillon")


# ------------------------------------------------------------------------------------------------ lost password, lost phone
def test_a_reset_second_factor_warns_the_account_and_a_new_password_ends_every_session():
    t, actor, _, _, rescue = world(); who = t.person("SUPPORT")
    out = rescue.reset_second_factor(actor, who, new_password=None, reset_password=True, **R)
    assert out["mfa_reset"] and out["password_reset"] and out["temporary_password"] == "Provisoire-1" and t.passwords[who] == "h:Provisoire-1"
    assert ("sessions", True) in t.calls and "Chef a réinitialisé votre validation en deux étapes et votre mot de passe" in t.told[0]["body"] and "Motif valable" in t.told[0]["body"]
    assert "Provisoire" not in str(t.lines)
    assert "temporary_password" not in rescue.reset_second_factor(actor, who, new_password=None, reset_password=True, **R)


def test_a_member_who_lost_his_password_receives_a_link_and_nothing_changes_before_he_uses_it():
    t, actor, _, _, rescue = world(); who = t.person("SUPPORT"); t.invitation_state = lambda u: "ACCEPTED"
    assert rescue.send_password_link(actor, who, **R) == {"user_id": str(who), "sent": True} and t.sent[0]["user_id"] == who
    assert who not in t.passwords and ("sessions", True) not in t.calls and t.actions() == ["PLATFORM_PASSWORD_LINK_SENT"]
    rescue.send_password_link(actor, who, **R); assert len(t.sent) == 1                       # a second tap sends nothing more
    refused(403, lambda: rescue.send_password_link(actor, actor.user_id, reason="Motif valable", key="k2"))
    t.statuses[who] = "SUSPENDED"; refused(409, lambda: rescue.send_password_link(actor, who, reason="Motif valable", key="k3"), "réactivez")


def test_who_never_entered_needs_the_invitation_and_a_new_password_lifts_the_lock():
    t, actor, _, _, rescue = world(); who = t.person("SUPPORT")
    refused(409, lambda: rescue.send_password_link(actor, who, **R), "invitation")
    rescue.reset_password(actor, who, new_password=None, **R); assert t.lifted == t.accounts[who]["email"]


# ------------------------------------------------------------------------------------------------ the second factor
class Factors:
    def __init__(self, factor=None, member=True): self.factor, self.member, self.codes, self.log = factor, member, [], []
    def active(self, user_id, lock=False): return self.factor
    def platform_member(self, user_id): return self.member
    def pending(self, user_id): return {"id": "p", "secret_ciphertext": "s"}
    def activate(self, factor_id, step): self.factor = {"id": factor_id, "secret_ciphertext": "s", "last_used_step": step, "confirmed_at": NOW}
    def advance(self, factor_id, step): ok = step > self.factor["last_used_step"]; self.factor["last_used_step"] = max(step, self.factor["last_used_step"]); return ok
    def replace_recovery_codes(self, user_id, factor_id, digests): self.codes = [{"id": d, "code_hash": d} for d in digests]
    def unused_recovery_codes(self, user_id): return list(self.codes)
    def use_recovery_code(self, code_id): self.codes = [c for c in self.codes if c["id"] != code_id]; return True
    def end_challenges(self, user_id): self.log.append("end")
    def open_challenge(self, **k): self.log.append(k)
    def restart_enrollment(self, user_id, sealed): self.log.append("restart")


class Phone:
    def match(self, user_id, secret, code, last): return int(code) if code.isdigit() and int(code) > last else None
    def diagnose(self, user_id, secret, code, last): return ("replay", 0) if code.isdigit() else ("format", None)
    def new_recovery_codes(self): return {"AAAA": "d1", "BBBB": "d2"}
    def recovery_matches(self, code, digest): return {"AAAA": "d1", "BBBB": "d2"}.get(code) == digest
    def new_challenge(self): return "token", "digest"
    def new_secret(self, user_id, account): return "s", {"secret": "x"}


def factor(book, required=True): return SecondFactor(book, Phone(), FactorRules(required, 300, 5, 300))


def test_the_code_is_asked_by_policy_or_by_an_equipped_account():
    u, equipped = uuid4(), {"id": "f", "secret_ciphertext": "s", "last_used_step": 1, "confirmed_at": NOW}
    assert factor(Factors()).mfa_needed(u) and not factor(Factors(), False).mfa_needed(u) and factor(Factors(equipped), False).mfa_needed(u)
    assert factor(Factors(member=False)).mfa_required_everywhere(u) is False            # an ordinary school account is not concerned
    assert factor(Factors()).mfa_required_everywhere(u) and factor(Factors(equipped, member=False), False).mfa_required_everywhere(u)


def test_a_code_works_once_and_a_refusal_says_why_for_the_log_only():
    book, u = Factors(), uuid4(); f = factor(book)
    assert f.confirm_enrollment(user_id=u, code="10") == ["AAAA", "BBBB"]
    assert f.verify_totp(user_id=u, code="11") and not f.verify_totp(user_id=u, code="11")
    why = {}; assert f.verify_totp(user_id=u, code="abc", diag=why) is False and why["reason"] == "format"
    assert f.use_recovery_code(user_id=u, code="AAAA") == 1 and f.use_recovery_code(user_id=u, code="AAAA") is None
    with pytest.raises(ValueError): f.start_enrollment(user_id=u, account="a")


def test_one_live_challenge_per_account_and_why_a_token_is_refused():
    book = Factors(); factor(book).create_challenge(user_id=uuid4(), user_version=1, purpose="VERIFY")
    assert book.log[0] == "end" and book.log[1]["seconds"] == 300
    rules = FactorRules(True, 300, 5, 300); ok = {"purpose": "VERIFY", "consumed": False, "expired": False, "attempts": 0, "account_ok": True}
    assert [rules.refusal(c, "VERIFY") for c in (None, ok, {**ok, "consumed": True}, {**ok, "expired": True}, {**ok, "attempts": 5}, {**ok, "account_ok": False}, {**ok, "purpose": "ENROLL"})] \
        == ["unknown", "ok", "consumed", "expired", "attempts_exhausted", "account_changed", "wrong_purpose"]
    assert Challenge("i", uuid4(), "VERIFY", 0).scope == "PLATFORM" and issubclass(MfaSecretUnreadable, Exception)


# ------------------------------------------------------------------------------------------------ first installation
def test_the_first_installation_asks_the_operator_code_except_on_ones_own_machine():
    mine = SetupGate(protected=False, local=True); assert not mine.code_required and mine.available(False) and not mine.available(True); mine.check(None)
    for gate in (SetupGate(True, True, "t"), SetupGate(False, False, "t")):
        gate.check("t"); refused(403, lambda: gate.check("x")); refused(403, lambda: gate.check(None))
    closed = SetupGate(True, False); assert not closed.available(False); refused(403, lambda: closed.check("t"))
