"""Organisations, step 1 (owner, 2026-12-26): the rules, played with fakes in memory."""
from __future__ import annotations

from uuid import uuid4

import pytest

from edusync.modules.organisations.application.commands import (AttachmentHandler, Description, MemberHandler, OrganisationHandler, PolicyChoice, SchoolNews)
from edusync.modules.organisations.application.queries import AccessQueries, OwnOrganisationQueries, SpaceQueries
from edusync.modules.organisations.domain.members import OBSERVER, RESPONSIBLE, OrganisationActor
from edusync.modules.organisations.domain.organisation import COORDINATION, PRIVATE, PUBLIC, SUSPENDED, Contact
from edusync.modules.organisations.domain.policy import (ATTENDANCE, CLOSED, ENTER_SCHOOL, FAMILIES, FORBIDDEN, HEADCOUNTS, MONEY, MOVEMENTS, NO_MODULE, OPEN,
                                                         PUPIL_NAMES, RESULTS, SUBJECTS, Policy)
from edusync.modules.organisations.ports.registry import Person
from edusync.shared.application.context import ActorContext
from edusync.shared.application.errors import NotFound
from edusync.shared.domain.errors import RuleViolation

ALL_MODULES = {"FINANCE", "ACADEMIC"}


class World:
    """Every port at once, in memory."""
    def __init__(self):
        self.organisations, self.schools_known, self.links, self.members, self.people = {}, {}, {}, {}, {}
        self.told, self.trail, self.number, self.modules_of = [], [], 0, {}

    # registry
    def next_number(self): self.number += 1; return self.number
    def add(self, organisation, policy, by): self.organisations[organisation.id] = (organisation, policy)
    def load(self, organisation_id): return self.organisations.get(organisation_id)
    def save(self, organisation): self.organisations[organisation.id] = (organisation, self.organisations[organisation.id][1])
    def save_policy(self, organisation_id, policy, by): self.organisations[organisation_id] = (self.organisations[organisation_id][0], policy)
    # attachments
    def school(self, school_id): return self.schools_known.get(school_id)
    def organisation_of(self, school_id): return self.links.get(school_id)
    def schools_of(self, organisation_id): return [s for s, o in self.links.items() if o == organisation_id]
    def attach(self, organisation_id, school_id, by): self.links[school_id] = organisation_id
    def detach(self, organisation_id, school_id, by, reason): return self.links.get(school_id) == organisation_id and bool(self.links.pop(school_id))
    # direction, modules, audit
    def tell(self, school_id, roles, title, body): self.told.append((school_id, title, body)); return 1
    def active_codes(self, school_id): return self.modules_of.get(school_id, ALL_MODULES)
    def append(self, record): self.trail.append(record)

    def new_school(self, name="École", status="ACTIVE"):
        sid = uuid4(); self.schools_known[sid] = {"id": sid, "name": name, "status": status}; return sid


class Members:
    def __init__(self): self.roles, self.closed = {}, []
    def role_of(self, organisation_id, user_id): return self.roles.get((organisation_id, user_id))
    def add(self, organisation_id, user_id, role, by): self.roles[(organisation_id, user_id)] = role
    def change_role(self, organisation_id, user_id, role): self.roles[(organisation_id, user_id)] = role
    def withdraw(self, organisation_id, user_id, by): return self.roles.pop((organisation_id, user_id), None) is not None


class Accounts:
    def __init__(self, *people): self.people = {p.email: p for p in people}
    def find(self, email): return self.people.get(email)
    def open(self, email, full_name): return self.people.setdefault(email, Person(uuid4(), email, full_name, True, "AAAA-BBBB-CCCC"))


ACTOR = ActorContext(user_id=uuid4(), school_id=None, membership_id=None, permissions=frozenset())


@pytest.fixture
def world(): return World()


def handler(w): return OrganisationHandler(w, ACTOR, w, w, SchoolNews(w, w))
def attaching(w): return AttachmentHandler(w, ACTOR, w, w, SchoolNews(w, w))
def founded(w, kind=PRIVATE, name="Groupe Espoir"): return handler(w).create(Description(name, kind, Contact()))
def choice(*subjects, version=1, dropout=10, payment=60): return PolicyChoice(subjects, dropout, payment, version)


# ------------------------------------------------------------------------------------------------ what each kind may see
def test_a_private_promoter_follows_everything_from_the_start():
    assert Policy.model(PRIVATE).visible == frozenset(SUBJECTS)


@pytest.mark.parametrize("kind", [COORDINATION, PUBLIC])
def test_a_coordination_follows_the_schooling_only(kind):
    assert Policy.model(kind).visible == {HEADCOUNTS, MOVEMENTS}


@pytest.mark.parametrize("kind", [COORDINATION, PUBLIC])
def test_the_money_cannot_be_opened_to_a_coordination(kind):
    with pytest.raises(RuleViolation, match="argent"):
        Policy.model(kind).changed([MONEY], dropout_alert=10, payment_alert=60, version=1)


def test_money_written_in_the_database_by_mistake_still_shows_nothing():
    assert MONEY not in Policy(COORDINATION, frozenset(SUBJECTS)).visible


def test_the_headcounts_are_always_there():
    assert Policy.model(PRIVATE).changed([], dropout_alert=5, payment_alert=70, version=1).visible == {HEADCOUNTS}


@pytest.mark.parametrize("subject", [FAMILIES, ENTER_SCHOOL])
def test_what_shows_pupils_asks_for_their_names_first(subject):
    with pytest.raises(RuleViolation, match="Noms des élèves"):
        Policy.model(PRIVATE).changed([subject], dropout_alert=10, payment_alert=60, version=1)


@pytest.mark.parametrize("bad", [0, 101, True])
def test_an_alert_is_a_percentage(bad):
    with pytest.raises(RuleViolation):
        Policy.model(PRIVATE).changed([], dropout_alert=bad, payment_alert=60, version=1)


def test_an_unknown_subject_is_refused():
    with pytest.raises(RuleViolation, match="inconnu"):
        Policy.model(PRIVATE).changed(["SALARIES"], dropout_alert=10, payment_alert=60, version=1)


def test_a_school_without_a_module_shows_nothing_of_it():
    p = Policy.model(PRIVATE)
    assert MONEY not in p.visible_at({"ACADEMIC"}) and RESULTS in p.visible_at({"ACADEMIC"})
    assert p.visible_at({"FINANCE"}).isdisjoint({RESULTS, ATTENDANCE})


def test_the_school_reads_why_each_thing_is_open_or_not():
    state = {x["code"]: x["state"] for x in Policy.model(COORDINATION).explained(set())}
    assert (state[HEADCOUNTS], state[MONEY], state[RESULTS]) == (OPEN, FORBIDDEN, CLOSED)
    assert {x["code"]: x["state"] for x in Policy.model(PRIVATE).explained({"ACADEMIC"})}[MONEY] == NO_MODULE


# --------------------------------------------------------------------------------------------------- the two roles
def member(role, policy): return OrganisationActor(uuid4(), uuid4(), "ORG-000001", "Groupe", role, policy)


def test_the_observer_reads_figures_never_names_nor_a_school():
    o = member(OBSERVER, Policy.model(PRIVATE))
    assert o.sees == frozenset(SUBJECTS) - {PUPIL_NAMES, FAMILIES, ENTER_SCHOOL}
    with pytest.raises(RuleViolation) as refused:
        o.require(ENTER_SCHOOL)
    assert refused.value.status == 403


def test_the_responsible_is_held_by_the_policy_too():
    with pytest.raises(RuleViolation):
        member(RESPONSIBLE, Policy.model(PUBLIC)).require(MONEY)


# -------------------------------------------------------------------------------------------------- the organisation
def test_created_alone_with_a_generated_code_and_its_model(world):
    organisation, policy = world.load(founded(world, COORDINATION))
    assert organisation.code == "ORG-000001" and policy == Policy.model(COORDINATION) and world.links == {}
    assert world.trail[-1].action == "ORGANISATION_CREATED"


@pytest.mark.parametrize("name,kind", [("", PRIVATE), ("Groupe", "CHURCH")])
def test_a_name_and_a_known_kind_are_needed(world, name, kind):
    with pytest.raises(RuleViolation):
        founded(world, kind, name)


def test_becoming_a_coordination_closes_the_money_and_opens_nothing(world):
    oid, sid = founded(world), world.new_school(); attaching(world).attach(oid, sid); world.told.clear()
    handler(world).describe(oid, Description("Groupe", COORDINATION, Contact()), version=1)
    assert MONEY not in world.load(oid)[1].visible and [t[0] for t in world.told] == [sid]
    handler(world).describe(oid, Description("Groupe", PRIVATE, Contact()), version=2)
    assert MONEY not in world.load(oid)[1].visible


def test_two_people_changing_together_the_second_is_told(world):
    oid = founded(world)
    handler(world).set_policy(oid, choice(HEADCOUNTS))
    with pytest.raises(RuleViolation, match="rechargez"):
        handler(world).set_policy(oid, choice(MOVEMENTS))


def test_an_alert_level_alone_does_not_disturb_the_schools(world):
    oid, sid = founded(world), world.new_school(); attaching(world).attach(oid, sid); world.told.clear()
    handler(world).set_policy(oid, choice(*SUBJECTS, dropout=15))
    assert world.told == [] and world.load(oid)[1].dropout_alert == 15


def test_suspended_then_back_in_service(world):
    oid = founded(world)
    with pytest.raises(RuleViolation, match="motif"):
        handler(world).suspend(oid, " ")
    handler(world).suspend(oid, "Contrat terminé")
    assert world.load(oid)[0].status == SUSPENDED
    with pytest.raises(RuleViolation, match="suspendue"):
        attaching(world).attach(oid, world.new_school())
    handler(world).reopen(oid, "Contrat repris")
    assert world.load(oid)[0].open


# ------------------------------------------------------------------------------------------------- attach and detach
def test_the_direction_is_told_what_will_be_seen(world):
    oid, sid = founded(world, COORDINATION, "Coordination catholique"), world.new_school()
    attaching(world).attach(oid, sid)
    _, title, body = world.told[-1]
    assert "rattachée" in title and "Coordination catholique" in body and "effectifs" in body and "argent" not in body.lower()


def test_a_school_has_one_organisation_at_a_time(world):
    a, b, sid = founded(world), founded(world, name="Autre"), world.new_school()
    attaching(world).attach(a, sid)
    for other in (a, b):
        with pytest.raises(RuleViolation, match="déjà partie"):
            attaching(world).attach(other, sid)
    attaching(world).detach(a, sid, "Changement de promoteur")
    attaching(world).attach(b, sid)
    assert world.links == {sid: b}


def test_detaching_needs_a_reason_and_the_right_organisation(world):
    a, b, sid = founded(world), founded(world, name="Autre"), world.new_school(); attaching(world).attach(a, sid)
    with pytest.raises(RuleViolation):
        attaching(world).detach(a, sid, "")
    with pytest.raises(NotFound):
        attaching(world).detach(b, sid, "Changement de promoteur")
    assert world.links == {sid: a}


def test_unknown_or_closed_schools_are_not_attached(world):
    oid = founded(world)
    with pytest.raises(NotFound):
        attaching(world).attach(oid, uuid4())
    with pytest.raises(RuleViolation):
        attaching(world).attach(oid, world.new_school(status="DISABLED"))


# -------------------------------------------------------------------------------------------------------- the people
def test_the_promoter_of_a_school_keeps_his_account(world):
    known = Person(uuid4(), "promoteur@ecole.cd", "Le promoteur", True)
    people, oid = Members(), founded(world)
    person = MemberHandler(world, ACTOR, world, people, Accounts(known)).add(oid, email=" Promoteur@ecole.cd ", full_name="Autre nom", role=RESPONSIBLE)
    assert person is known and person.temporary_password is None and people.role_of(oid, known.id) == RESPONSIBLE


def test_a_new_person_gets_a_temporary_password_that_no_trace_keeps(world):
    h, oid = MemberHandler(world, ACTOR, world, Members(), Accounts()), founded(world)
    person = h.add(oid, email="nouveau@org.cd", full_name="Nouveau", role=OBSERVER)
    assert person.temporary_password and person.temporary_password not in repr(world.trail[-1])
    with pytest.raises(RuleViolation, match="déjà partie"):
        h.add(oid, email="nouveau@org.cd", full_name="Nouveau", role=OBSERVER)


def test_a_closed_account_or_an_unknown_role_is_refused(world):
    h, oid = MemberHandler(world, ACTOR, world, Members(), Accounts(Person(uuid4(), "a@b.cd", "A", False))), founded(world)
    for email, role in (("a@b.cd", OBSERVER), ("c@b.cd", "BOSS")):
        with pytest.raises(RuleViolation):
            h.add(oid, email=email, full_name="Quelqu’un", role=role)


def test_role_changed_then_withdrawn(world):
    people, oid = Members(), founded(world); h = MemberHandler(world, ACTOR, world, people, Accounts())
    uid = h.add(oid, email="x@y.cd", full_name="Xavier", role=OBSERVER).id
    h.change_role(oid, uid, RESPONSIBLE); assert people.role_of(oid, uid) == RESPONSIBLE
    h.withdraw(oid, uid, "Fin de mandat")
    for again in (lambda: h.withdraw(oid, uid, "Fin de mandat"), lambda: h.change_role(oid, uid, OBSERVER)):
        with pytest.raises(NotFound):
            again()


# ------------------------------------------------------------------------------------------------------ reading side
class Reading:
    def __init__(self, own=None): self.own, self.row = own, {"id": uuid4(), "code": "ORG-000007", "name": "Groupe", "role": OBSERVER}
    def of_person(self, user_id): return [self.row]
    def member(self, organisation_id, user_id): return self.row if organisation_id == self.row["id"] else None
    def policy(self, organisation_id): return Policy.model(PRIVATE)
    def of_school(self, school_id): return self.own
    def active_codes(self, school_id): return {"ACADEMIC"}
    def school(self, organisation_id, school_id): return None


def test_the_space_is_found_by_code_only_among_my_organisations():
    q, me = AccessQueries(Reading()), uuid4()
    assert q.by_code(me, " org-000007 ").organisation_name == "Groupe" and q.by_code(me, "ORG-000008") is None and q.actor(uuid4(), me) is None


def test_the_school_of_another_organisation_does_not_exist():
    with pytest.raises(NotFound):
        SpaceQueries(Reading(), member(RESPONSIBLE, Policy.model(PRIVATE))).school(uuid4())


def test_a_school_alone_is_told_so_and_an_attached_one_reads_the_list():
    assert OwnOrganisationQueries(Reading(), Reading()).view(uuid4()) == {"attached": False}
    own = ({"name": "Groupe", "kind": PRIVATE, "attached_at": None, "status": "ACTIVE"}, Policy.model(PRIVATE))
    seen = OwnOrganisationQueries(Reading(own), Reading()).view(uuid4())
    assert seen["attached"] and {x["code"]: x["state"] for x in seen["subjects"]}[MONEY] == NO_MODULE


def test_every_address_of_the_organisations_asks_who_is_calling():
    """Walks the real dependencies of each route: none is open, and each space only accepts its own kind of person."""
    from edusync.bootstrap.dependencies import require_platform_actor, require_school_actor
    from edusync.modules.organisations.api import platform_router, school_router, space_router
    from edusync.modules.organisations.api.session import require_organisation_actor

    def asked(dependant) -> set:
        return {dependant.call} | {x for d in dependant.dependencies for x in asked(d)}
    kinds = {require_platform_actor, require_school_actor, require_organisation_actor}
    for module, expected in ((platform_router, require_platform_actor), (space_router, require_organisation_actor), (school_router, require_school_actor)):
        assert module.router.routes
        for route in module.router.routes:
            assert asked(route.dependant) & kinds == {expected}, route.path
