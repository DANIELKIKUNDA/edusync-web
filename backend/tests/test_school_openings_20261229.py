"""« Créer mon école » (owner, 2026-12-28): the rules, played with fakes in memory."""
from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

import pytest

from edusync.modules.communications.domain.email_templates import render
from edusync.modules.school_openings.application.commands import AskHandler, DecisionHandler
from edusync.modules.school_openings.application.queries import OpeningQueries
from edusync.modules.school_openings.domain.opening import ACCEPTED, MAX_WAITING, REFUSED, WAITING, Wish
from edusync.modules.school_openings.ports.openings import Founded
from edusync.shared.application.context import ActorContext
from edusync.shared.application.errors import NotFound
from edusync.shared.domain.errors import RuleViolation

TYPED = {"school_name": "  Complexe   Scolaire Espoir ", "province": "haut-katanga", "city": "Lubumbashi", "person_name": "Aline Mbuyi", "person_function": "Préfet",
         "phone": "081 234 56 78", "email": " Aline@Exemple.CD ", "finance": True, "pedagogy": False, "parents": False}
MODULES = "platform.school_modules.manage"


class World:
    """Every port at once, in memory."""
    def __init__(self, crowd=0): self.openings, self.told, self.founded, self.trail, self.number, self.crowd, self.answers = {}, [], [], [], 0, crowd, []
    def next_number(self): self.number += 1; return self.number
    def waiting_count(self): return self.crowd + sum(o.status == WAITING for o in self.openings.values())
    def same_waiting(self, w): return next((o for o in self.openings.values() if o.status == WAITING and (o.wish.email, o.wish.school_name.lower()) == (w.email, w.school_name.lower())), None)
    def add(self, o): self.openings[o.id] = o
    def load(self, i): return self.openings.get(i)
    def decide(self, o, by): self.by = by
    def tell(self, title, body, key): self.told.append((title, body, key))
    account, mailbox = "CREATED", True
    def answer(self, opening, title, body): self.answers.append((opening.wish.email, title, body)); return self.mailbox
    def found(self, wish): self.founded.append(wish); return Founded(uuid4(), "ES-1", wish.school_name, self.account, True)
    def append(self, record): self.trail.append(record)

    def ask(self, **other): return AskHandler(self, self).ask({**TYPED, **other})
    def decision(self, *caps): return DecisionHandler(self, self, SimpleNamespace(tell=self.answer), self, ActorContext(user_id=uuid4(), school_id=None, membership_id=None, permissions=frozenset(caps)))
    @property
    def only(self): return next(iter(self.openings.values()))


def test_a_request_is_cleaned_kept_and_told():
    world = World()
    assert world.ask() == "DEM-000001"
    w = world.only.wish
    assert (w.school_name, w.province, w.phone, w.email) == ("Complexe Scolaire Espoir", "Haut-Katanga", "+243812345678", "aline@exemple.cd")
    title, body, _ = world.told[0]
    assert "Complexe Scolaire Espoir" in title and "Aline Mbuyi" in body and "DEM-000001" in body
    assert not world.founded                       # nothing is created before the platform accepts


def test_asking_twice_is_one_request_and_disturbs_once():
    world = World()
    assert world.ask() == world.ask(school_name="complexe scolaire espoir") == "DEM-000001"
    assert len(world.told) == 1
    assert world.ask(school_name="Une autre école") == "DEM-000002"


@pytest.mark.parametrize("wrong", [{"school_name": " "}, {"province": ""}, {"province": "Katanga du Sud"}, {"city": None}, {"person_name": "A"}, {"phone": ""}, {"phone": "123"},
                                   {"email": "aline"}, {"email": ""}, {"finance": False}, {"finance": False, "parents": True}])
def test_an_incomplete_request_is_refused(wrong):
    world = World()
    with pytest.raises(RuleViolation) as refused:
        world.ask(**wrong)
    assert refused.value.status == 422 and not world.openings and not world.told


def test_a_flood_closes_the_door_but_a_known_request_still_answers():
    world = World()
    world.ask()
    world.crowd = MAX_WAITING
    assert world.ask() == "DEM-000001"
    with pytest.raises(RuleViolation) as refused:
        world.ask(email="autre@exemple.cd")
    assert refused.value.status == 429


def test_accepting_opens_the_school_once():
    world = World(); world.ask()
    opening = world.only
    founded = world.decision().accept(opening.id)
    assert (opening.status, opening.school_id) == (ACCEPTED, founded.school_id)
    assert world.trail[0].action == "SCHOOL_OPENING_ACCEPTED" and world.trail[0].school_id == founded.school_id
    for again in (lambda: world.decision().accept(opening.id), lambda: world.decision().refuse(opening.id, "Trop tard")):
        with pytest.raises(RuleViolation):
            again()
    assert len(world.founded) == 1


def test_another_formula_needs_the_right_over_the_modules():
    world = World(); world.ask(pedagogy=True)
    with pytest.raises(PermissionError):
        world.decision().accept(world.only.id)
    assert not world.founded and world.only.status == WAITING
    world.decision(MODULES).accept(world.only.id)
    assert world.founded[0].pedagogy


def test_refusing_needs_a_reason_and_creates_nothing():
    world = World(); world.ask()
    with pytest.raises(RuleViolation):
        world.decision().refuse(world.only.id, " non ")
    assert world.only.status == WAITING
    assert not world.answers
    assert world.decision().refuse(world.only.id, "Ce n’est pas une école") is True
    [(email, title, body)] = world.answers         # the person is told, politely and with the reason
    assert email == "aline@exemple.cd" and "refus" not in title.lower() and "Motif : Ce n’est pas une école" in body and "DEM-000001" in body
    assert (world.only.status, world.trail[0].reason, world.founded) == (REFUSED, "Ce n’est pas une école", [])
    assert world.ask() == "DEM-000002"             # a refused school may ask again
    with pytest.raises(NotFound):
        world.decision().accept(uuid4())


def test_without_e_mail_the_manager_knows_that_nobody_was_told():
    world = World(); world.ask(); world.mailbox = False
    assert world.decision().refuse(world.only.id, "Numéro injoignable") is False


def test_a_known_account_is_told_that_its_new_school_is_open():
    world = World(); world.ask(); world.decision().accept(world.only.id)
    assert not world.answers                       # a new account receives its invitation, not two e-mails
    world = World(); world.ask(); world.account = "EXISTING"; world.decision().accept(world.only.id)
    assert "mot de passe habituel" in world.answers[0][2]


def test_edusync_signs_its_own_e_mails():
    mail = render("SCHOOL_OPENING_ANSWER", recipient_name="Aline", school_name=None, subject="Votre demande sur EduSync", body="Motif : <b>\nMerci.", link=None)
    assert "L’équipe EduSync" in mail.text and "Votre école (via" not in mail.text and "&lt;b&gt;" in mail.html


def test_the_list_knows_only_three_filters():
    class Directory:
        def page(self, status, limit): return [{"status": status}]
        def waiting(self): return 4
        def told(self, person): return person == manager
    manager = uuid4()
    assert OpeningQueries(Directory()).list(manager) == {"items": [{"status": WAITING}], "waiting": 4, "told": True}
    assert not OpeningQueries(Directory()).list(uuid4())["told"]
    with pytest.raises(RuleViolation):
        OpeningQueries(Directory()).list(manager, "TOUT")


def test_the_usual_formula_is_finance_alone():
    assert Wish.typed(TYPED).usual and not Wish.typed({**TYPED, "parents": True}).usual
