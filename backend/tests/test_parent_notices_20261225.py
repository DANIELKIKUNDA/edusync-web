"""Portail parents: what is told, how, and only once — without database."""
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

import pytest

from edusync.modules.parents.application.mail import Announce, MailHandler, MailQueries, Write
from edusync.modules.parents.application.notices import collect, deliver_one
from edusync.modules.parents.domain.alert import alert
from edusync.modules.parents.domain.delivery import MOST_ATTEMPTS, OVERLAP, verdict
from edusync.modules.parents.domain import notices as say
from edusync.modules.parents.domain.letters import Audience, Letter, Reader
from edusync.modules.parents.domain.reach import Reach
from edusync.modules.parents.ports.notices import Fact, Push

NOW = datetime(2026, 12, 25, 10, tzinfo=timezone.utc)
TODAY = NOW.date()


def test_the_words_are_simple_and_the_lock_screen_says_nothing_private():
    assert say.payment("Moïse KALENGA", Decimal("45000.00"), "CDF", "R-12").body == "L’école a reçu 45 000 FC pour Moïse KALENGA. Reçu R-12."
    assert say.money(Decimal("12.50"), "USD") == "12,50 USD"
    assert "ce vendredi 1er janvier" in say.absence("Moïse", date(2027, 1, 1)).body
    assert set(say.ON_LOCK_SCREEN) == {say.PAYMENT, say.CANCELLED, say.ABSENCE, say.RESULTS, say.MESSAGE, say.SUMMONS, say.LATE, say.FEES}


def test_an_invitation_is_polite_complete_and_in_the_future():
    body = say.summons("Moïse", date(2026, 12, 28), time(9, 5), " retards  répétés. ", TODAY).body
    assert body == "Nous vous prions de passer à l’école le lundi 28 décembre à 9 h 05, au sujet de Moïse. Motif : retards répétés. Merci de votre présence."
    for day, about in ((date(2026, 12, 24), "retards"), (date(2026, 12, 28), "  ")):
        with pytest.raises(ValueError):
            say.summons("Moïse", day, time(9), about, TODAY)
    with pytest.raises(ValueError):
        say.message("a" * 601)


class Source:
    def __init__(self, seen): self.seen, self.asked, self.written = seen, {}, []
    def now(self): return NOW
    def seen_until(self, source): return self.seen
    def remember(self, source, until): self.asked.setdefault(source, []).append(until)
    def fresh(self, source, since, until):
        self.asked[source] = [since, until]
        return [Fact(say.RESULTS, Reader("s", "g", "p", "Moïse"), "k", {"period": "P1"})] if source == "RESULTS" else []
    def write(self, fact, words): self.written.append(words.body)


def test_the_first_time_only_the_future_is_told():
    first = Source(None)
    assert collect(first) == 0 and first.written == [] and len(first.asked) == 4


def test_a_mistake_can_be_corrected_before_the_parent_is_told():
    s = Source(NOW - timedelta(minutes=1))
    assert collect(s) == 1 and "1re période" in s.written[0]
    assert s.asked["PAYMENTS"][1] == NOW and s.asked["ABSENCES"][1] == NOW - timedelta(minutes=10)
    assert s.asked["PAYMENTS"][0] == NOW - timedelta(minutes=1) - OVERLAP


class Queue:
    def __init__(self, devices, attempts=0): self.push, self.settled, self.gone = Push("n", alert(say.PAYMENT, "Paiement reçu", "EP Robot", "p1", "pay1"), attempts, devices), [], []
    def take(self): p, self.push = self.push, None; return p
    def settle(self, notice_id, state, retry_in=None): self.settled.append((state, retry_in))
    def device_used(self, device_id): pass
    def forget_device(self, device_id, reason): self.gone.append(device_id)


@pytest.mark.parametrize("devices,answers,attempts,state,gone", [
    ([], {}, 0, ("NO_DEVICE", None), []),
    ([("a", "x"), ("b", "y")], {"a": "INVALID_TOKEN", "b": "SENT"}, 0, ("SENT", None), ["a"]),
    ([("a", "x")], {"a": "RETRYABLE"}, 1, ("WAITING", 240), []),
    ([("a", "x")], {"a": "RETRYABLE"}, MOST_ATTEMPTS - 1, ("FAILED", None), []),
    ([("a", "x")], {"a": "PERMANENT"}, 0, ("FAILED", None), []),
])
def test_ringing_the_phones(devices, answers, attempts, state, gone):
    q = Queue(devices, attempts)
    assert deliver_one(q, lambda device, sealed, notice, title: answers[device]) and q.settled == [state] and q.gone == gone
    assert deliver_one(q, None) is False


def test_one_touch_opens_the_right_page_and_the_phone_shows_nothing_private():
    told = alert(say.PAYMENT, "Paiement reçu", "EP Robot", "p1", "pay1")
    assert (told.title, told.text, told.link) == ("Paiement reçu par l’école — EP Robot", "Touchez pour voir le reçu.", "/parents?enfant=p1&voir=payments&recu=pay1")
    assert alert(say.CANCELLED, "", "E", "p1", "pay1").link == "/parents?enfant=p1&voir=payments"          # a cancelled receipt no longer opens
    assert alert(say.LATE, "", "E", "p1", "k").link.endswith("voir=presence") and alert(say.RESULTS, "", "E", "p1", "k").link.endswith("voir=results")
    assert alert(say.MESSAGE, say.announcement("Pas de cours").title, "E", "p1", "k").title == "Communiqué de l’école — E"
    assert alert(say.MESSAGE, "Message de l’école", "E", "p1", "k").link == "/parents"
    seen = []
    deliver_one(Queue([("a", "x")]), lambda device, sealed, notice, what: seen.append(what.link) or "SENT")
    assert seen == [told.link]


class School:
    def section_of(self, class_id): return "SECONDAIRE" if class_id == "c" else None


class Mail:
    def __init__(self, readers): self.found, self.out = readers, []
    def readers(self, class_id, student_ids): return self.found
    def send(self, kind, to, words, key): self.out.append((kind, to.guardian_id, to.student_id))
    def sent(self, sections): return [{"sections": sections}]


class Trail:
    def record(self, *a): self.last = a


TWO = [Reader("s", "mum", "p1", "Moïse"), Reader("s", "mum", "p2", "Naomi")]


def handler(readers=TWO, scopes=(("SCHOOL", None),)):
    mail = Mail(readers)
    return MailHandler(School(), mail, scopes, Trail(), TODAY), mail


def test_the_same_message_once_per_parent_but_one_invitation_per_child():
    h, mail = handler()
    assert h.write(Write("c", ("p1", "p2", "p3"), "Réunion samedi", "k")) == {"sent": 1, "not_reached": ["p3"]} and len(mail.out) == 1
    h, mail = handler()
    h.write(Write("c", ("p1", "p2"), "retards", "k", date(2026, 12, 28), time(9)))
    assert [o[2] for o in mail.out] == ["p1", "p2"]


def test_who_may_write_and_to_whom():
    h, mail = handler(scopes=(("SECTION", "PRIMAIRE"),))
    with pytest.raises(PermissionError):
        h.write(Write("c", ("p1",), "Réunion", "k"))
    assert MailQueries(School(), mail, (("SECTION", "PRIMAIRE"),)).sent() == [{"sections": ["PRIMAIRE"]}]
    with pytest.raises(ValueError, match="portail"):
        handler([])[0].write(Write("c", ("p1",), "Réunion", "k"))
    with pytest.raises(ValueError, match="heure"):
        handler()[0].write(Write("c", ("p1",), "Réunion", "k", date(2026, 12, 28)))


class Houses(Mail):
    def households(self, class_ids): self.asked = class_ids; return self.found, 4
    def send_all(self, kind, to, words, key): self.out += [(kind, r.guardian_id, words.title, key) for r in to]


class TwoSections:
    def classes(self): return [{"id": "p", "section_code": "PRIMAIRE"}, {"id": "s", "section_code": "SECONDAIRE"}]


def test_a_communique_is_counted_first_then_sent_once_to_each_parent():
    everywhere, primary = (("SCHOOL", None),), (("SECTION", "PRIMAIRE"),)
    mail = Houses([Reader("s", "dad", "p1", "X"), Reader("s", "mum", "p2", "Y")])
    read = lambda scopes=everywhere: MailQueries(TwoSections(), mail, scopes)          # noqa: E731
    write = lambda scopes=everywhere, m=mail: MailHandler(TwoSections(), m, scopes, Trail(), TODAY)          # noqa: E731
    assert read().audience(("p", "s", "p")) == {"parents": 2, "pupils_without": 4} and mail.out == [] and mail.asked == ["p", "s"]
    assert write().announce(Announce(("p", "s"), "Pas de cours lundi.", "k"))["parents"] == 2
    assert mail.out == [(say.MESSAGE, "dad", "Communiqué de l’école", "k"), (say.MESSAGE, "mum", "Communiqué de l’école", "k")]
    assert read(primary).audience(("p",))["parents"] == 2
    for refused in (lambda: read(primary).audience(("p", "s")), lambda: write(primary).announce(Announce(("p", "s"), "Réunion", "k3"))):
        with pytest.raises(PermissionError):
            refused()
    for wrong in (lambda: read().audience(()), lambda: write().announce(Announce(("p",), " ", "k4")), lambda: write(m=Houses([])).announce(Announce(("p",), "Réunion", "k5"))):
        with pytest.raises(ValueError):
            wrong()
    assert len(mail.out) == 2


def test_the_rules_of_a_letter_live_in_the_domain():
    dad, dad_again, mum = Reader("s", "dad", "p1", "X"), Reader("s", "dad", "p2", "Y"), Reader("s", "mum", "p3", "Z")
    assert Audience.of([dad, dad_again, mum], 4).summary() == {"parents": 2, "pupils_without": 4}
    assert [r.guardian_id for r, _ in Letter("Réunion").addressed([dad, dad_again, mum], TODAY)] == ["dad", "mum"]
    assert len(Letter("Conduite", TODAY, time(8)).addressed([dad, dad_again], TODAY)) == 2          # one invitation per child
    with pytest.raises(ValueError):
        Letter("Conduite", TODAY)
    section = Reach((("SECTION", "PRIMAIRE"),))
    assert section.choose(("b", "a", "a"), {"a": "PRIMAIRE", "b": "primaire"}) == ["a", "b"] and section.sections() == ["PRIMAIRE"]
    with pytest.raises(PermissionError):
        section.choose(("unknown",), {"a": "PRIMAIRE"})
    assert verdict([], 0) == ("NO_DEVICE", None) and verdict(["RETRYABLE", "SENT"], 0) == ("SENT", None)
    assert verdict(["RETRYABLE"], 1) == ("WAITING", 240) and verdict(["RETRYABLE"], MOST_ATTEMPTS - 1) == ("FAILED", None)
