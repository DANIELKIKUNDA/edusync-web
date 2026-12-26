"""Messages to families, announcements of the platform and outage alerts, on in-memory ports."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

from edusync.modules.communications.application.messaging import AudienceQueries, RequestMessageHandler
from edusync.modules.communications.domain.outbound import Message, Recipient, SenderReach
from edusync.modules.notifications_center.application.commands import AudienceResolver, DeviceHandler, SendCampaignHandler
from edusync.modules.notifications_center.domain.campaigns import AudienceChanged, Campaign, HistoryFilters, Reader, Target
from edusync.modules.notifications_center.domain.inbox import After, Device, InboxFilters, PushChannel
from edusync.modules.platform_health.application.alerts import AlertMail, EvaluateAlertsHandler
from edusync.modules.platform_health.domain.incidents import Incident, OnCall
from edusync.shared.application.context import ActorContext
from edusync.shared.domain.errors import RuleViolation

NOW = datetime(2026, 12, 26, 8, tzinfo=timezone.utc)


def refused(status, call, words=""):
    with pytest.raises(RuleViolation) as e:
        call()
    assert e.value.status == status and words in str(e.value)


# ------------------------------------------------------------------------------------------------ messages of a school
class Post:
    def __init__(self, first=None): self.first, self.log, self.asked = first, [], []
    def already_asked(self, school_id, key): return self.first
    def record(self, school_id, message, units): self.log.append(("record", units)); return uuid4()
    def attach(self, *a): self.log.append("attach")
    def address_to(self, school_id, message_id, recipient, secret): self.log.append(("to", recipient.display_name))
    def announce(self, school_id, message_id, channels): self.log.append(("announce", list(channels)))
    def apply(self, **k): self.log.append((k["movement"], k["quantity"])); return {}
    def request(self, school_id, message): self.asked.append((school_id, message)); return {"id": "m"}


def test_a_message_books_its_sms_once_before_it_is_announced():
    p = Post(); people = [Recipient("GUARDIAN", uuid4(), "A", "+243810000001"), Recipient("GUARDIAN", uuid4(), "B", "+243810000002"), Recipient("GUARDIAN", uuid4(), "C", "081")]
    out = RequestMessageHandler(p, p).request(uuid4(), Message("COMMUNIQUE", ["sms", "SMS"], "Réunion samedi", people, "k"))
    assert out["sms_units_reserved"] == 2 and not out["replayed"]
    assert p.log == [("record", 2), ("to", "A"), ("to", "B"), ("to", "C"), ("RESERVATION", 2), ("announce", ["SMS"])]
    again = Post({"id": "x", "sms_segments_reserved": 2, "recipient_count": 3})
    assert RequestMessageHandler(again, again).request(uuid4(), Message("COMMUNIQUE", ["SMS"], "Réunion samedi", people, "k"))["replayed"] and again.log == []


@pytest.mark.parametrize("school,channels,body", [(None, ["SMS"], "x"), (uuid4(), ["IN_APP"], "x"), (uuid4(), ["SMS"], "x" * 401)])
def test_a_message_that_cannot_leave_writes_nothing(school, channels, body):
    p = Post()
    with pytest.raises(ValueError): RequestMessageHandler(p, p).request(school, Message("COMMUNIQUE", channels, body, [], "k"))
    assert p.log == []


def test_a_section_leader_only_reaches_their_section_and_nothing_is_read_outside_it():
    read = []
    reader = SimpleNamespace(sections_of=lambda s, k, r: ["PRIMAIRE"], guardians=lambda *a: read.append(a) or [])
    leader = SenderReach.of([("SECTION", "secondaire")])
    with pytest.raises(PermissionError): AudienceQueries(reader).resolve(uuid4(), "SECTION", uuid4(), leader)
    assert read == [] and SenderReach.of(()).covers("PRIMAIRE") and SenderReach.of([("SCHOOL", None)]).covers("PRIMAIRE")


# ------------------------------------------------------------------------------------------------ announcements of the platform
class Directory:
    def __init__(self, n=2, active=1): self.n, self.active = n, active
    def role_exists(self, level, code): return code == "CAISSIER"
    def active_schools(self, ids): return list(ids)[:self.active]
    def readers(self, target): u, s = uuid4(), uuid4(); return [Reader(u, s), Reader(u, uuid4()), Reader(uuid4(), s), Reader(uuid4(), None)][:self.n]


class Book:
    def __init__(self, phones=()): self.kept, self.phones = [], list(phones)
    def record(self, campaign, audience, by): self.kept.append(audience)
    def with_devices(self, campaign_id): return self.phones


class Once:
    def __init__(self, replayed=False): self.replayed = replayed
    def execute(self, *, action, **k):
        code, body = (200, {"id": "first"}) if self.replayed else action()
        return SimpleNamespace(status_code=code, body=body, replayed=self.replayed)


def sender(directory, book, post, replayed=False):
    lines = []
    h = SendCampaignHandler(AudienceResolver(directory), book, post, SimpleNamespace(append=lines.append), Once(replayed),
                            ActorContext(user_id=uuid4(), school_id=None, membership_id=None, permissions=frozenset()))
    return h, lines


def announce(**k): return Campaign(**({"title": "Titre", "body": "Texte", "severity": "INFO", "target": Target("ALL_ACTIVE_SCHOOLS"), "confirmed_recipients": 4} | k))


def test_an_announcement_never_reaches_more_people_than_confirmed():
    book, post = Book(), Post(); h, lines = sender(Directory(4), book, post)
    with pytest.raises(AudienceChanged) as e: h.send(announce(confirmed_recipients=3), key="k", payload={}, now=NOW)
    assert e.value.audience == {"deliveries": 4, "people": 3, "schools": 2} and book.kept == [] and lines == []
    sent = h.send(announce(), key="k", payload={}, now=NOW)
    assert sent.body["recipient_count"] == 4 and sent.body["people_count"] == 3 and len(sent.readers) == 4
    assert lines[0].action == "PLATFORM_NOTIFICATION_CAMPAIGN_SENT" and post.asked == []


def test_a_double_click_sends_and_rings_nothing_more():
    book = Book([Reader(uuid4(), None)]); post = Post(); h, _ = sender(Directory(4), book, post, replayed=True)
    out = h.send(announce(), key="k", payload={}, now=NOW)
    assert out.replayed and out.readers == [] and book.kept == [] and post.asked == [] and "push" not in out.body


def test_what_an_announcement_must_respect():
    h, _ = sender(Directory(4), Book(), Post()); send = lambda **k: lambda: h.send(announce(**k), key="k", payload={}, now=NOW)  # noqa: E731
    refused(422, send(confirmed_recipients=None), "Aperçu obligatoire")
    refused(422, send(expires_at=NOW), "futur")
    for link in ("//evil.cd", "https://evil.cd", "/a b"): refused(422, send(link_path=link), "Lien interne")
    refused(422, send(target=Target("SCHOOL_ROLE", role_code="INCONNU")), "introuvable")
    refused(422, send(target=Target("SCHOOLS", (uuid4(), uuid4()))), "actives")
    refused(422, lambda: sender(Directory(0), Book(), Post())[0].send(announce(), key="k", payload={}, now=NOW), "Aucun destinataire")
    assert AudienceResolver(Directory(0)).preview(Target("PLATFORM_ALL"))["deliveries"] == 0


def test_the_phones_ring_through_the_message_queue_one_per_school():
    u, a, b = uuid4(), uuid4(), uuid4(); post = Post(); h, _ = sender(Directory(4), Book([Reader(u, a), Reader(u, b)]), post)
    assert h.send(announce(), key="k", payload={}, now=NOW).body["push"]["recipients_with_devices"] == 2
    (school, message), = post.asked
    assert school is None and [r.target_school_id for r in message.recipients] == [a, b] and len({r.ref for r in message.recipients}) == 2


def test_filters_cursors_and_push_providers_are_checked():
    refused(422, lambda: InboxFilters.of("lu", None)); refused(422, lambda: InboxFilters.of(None, "URGENT")); refused(422, lambda: HistoryFilters(severity="URGENT"))
    refused(422, lambda: After.of("2026-12-26", None)); refused(422, lambda: After.of("hier", uuid4())); assert After.of(None, None) is None
    PushChannel("fcm", True).check("FCM"); PushChannel("fake", False).check("FCM")
    for channel, provider in ((PushChannel("disabled", False), "FCM"), (PushChannel("fake", True), "FCM"), (PushChannel("fcm", True), "MOCK")): refused(409, lambda: channel.check(provider))


def test_the_same_device_is_registered_once():
    added = []
    book = SimpleNamespace(seen_again=lambda r, t: "known" if added else None, add=lambda *a: added.append(a) or "new")
    me, phone = Reader(uuid4(), None), Device("FCM", "t")
    assert [DeviceHandler(book).subscribe(me, None, phone, PushChannel("fcm", True))["status"] for _ in range(2)] == ["subscribed", "already_subscribed"] and len(added) == 1


# ------------------------------------------------------------------------------------------------ outages
class Incidents:
    def __init__(self, free=True): self.free, self.live = free, {}
    def reserve(self): return self.free
    def open_ones(self): return dict(self.live)
    def open(self, key, label, reason, now): self.live[key] = Incident(uuid4(), key, label, reason, now); return self.live[key]
    def still_down(self, incident, now): pass
    def notified(self, i, now): self.live[i.component_key] = Incident(i.id, i.component_key, i.component_label, i.explain, i.opened_at, now)
    def resolved(self, i, now): del self.live[i.component_key]
    def resolution_notified(self, i, now): pass


def test_one_letter_after_the_delay_one_when_it_is_over_none_for_a_short_cut():
    book, post = Incidents(), Post(); boss = OnCall("chef@x.cd", "Chef", uuid4())
    mail = AlertMail(SimpleNamespace(managers=lambda: [boss], extra=lambda: [OnCall("chef@x.cd", "Doublon"), OnCall("autre@x.cd", None)]), post)
    h = EvaluateAlertsHandler(book, mail, timedelta(minutes=5)); at = lambda m, state: h.evaluate([{"key": "db", "label": "Base", "state": state, "detail": "délai"}], NOW + timedelta(minutes=m))  # noqa: E731
    assert at(0, "DOWN")["opened"] == ["db"] and at(2, "OK")["resolved"] == ["db"] and post.asked == []         # 2 minutes: nobody is disturbed
    at(10, "DOWN"); assert at(15, "DOWN")["notified"] == ["db"] and at(20, "DOWN")["notified"] == []            # told once
    at(25, "OK")
    assert [m.subject for _, m in post.asked] == ["[EduSync] Incident : Base hors service", "[EduSync] Résolu : Base"]
    assert [r.email for r in post.asked[0][1].recipients] == ["chef@x.cd", "autre@x.cd"]
    book.free = False; assert at(30, "DOWN")["skipped"] and book.live == {}                                     # another server is already looking
