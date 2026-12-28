"""« EduSync doit toujours s'ouvrir » (owner, 2026-12-28): every refused renewal says why, and only a confirmed withdrawal
sends somebody back to the sign-in. Real behaviour with the sessions kept in memory."""
from datetime import datetime, timezone

import pytest

from edusync.adapters.session_refusals import RedisRefusalJournal
from edusync.modules.iam.application.session_renewal import SessionRenewal
from edusync.modules.iam.domain.session_refusal import Refusal, RefusalCode, SessionFacts, account_refusal, ended, missing_cookie
from edusync.modules.platform_health.domain.reconnections import CAUSES, reconnections

GOOD = dict(account_active=True, account_unchanged=True, access_open=True, school_open=True, second_factor_passed=True)


class Shelf:
    def __init__(self, session=None, *, replayed=False, ended=(False, None), **facts):
        self.session, self._replayed, self._ended, self._facts = session, replayed, ended, SessionFacts(**{**GOOD, **facts})
        self.touched = []

    def open_session(self, digest):
        return self.session

    def replayed(self, digest):
        return self._replayed

    def ended_reason(self, digest):
        return self._ended

    def facts(self, session):
        return self._facts


def code(shelf):
    r = SessionRenewal(shelf).examine("d").refusal
    return r.code.value if r else None


def test_a_good_session_is_renewed():
    session = {"id": "s1"}
    r = SessionRenewal(Shelf(session)).examine("d")
    assert r.session is session and r.refusal is None and not r.replayed


@pytest.mark.parametrize("facts,expected", [
    ({"account_active": False}, "ACCOUNT_DISABLED"), ({"account_unchanged": False}, "ACCESS_CHANGED"), ({"access_open": False}, "ACCESS_CHANGED"),
    ({"school_open": False}, "SCHOOL_SUSPENDED"), ({"second_factor_passed": False}, "MFA_REQUIRED"),
    ({"account_active": False, "school_open": False}, "ACCOUNT_DISABLED"),
])
def test_an_open_session_is_refused_with_its_cause(facts, expected):
    assert code(Shelf({"id": "s1"}, **facts)) == expected


@pytest.mark.parametrize("reason,expected", [
    ("PASSWORD_CHANGED", "PASSWORD_CHANGED"), ("PASSWORD_RESET", "PASSWORD_CHANGED"), ("ACCESS_RESET", "PASSWORD_CHANGED"),
    ("PLATFORM_ACCOUNT_SUSPENDED", "ACCOUNT_DISABLED"), ("MEMBER_DEACTIVATED", "ACCESS_CHANGED"), ("SCHOOL_SUSPENDED", "SCHOOL_SUSPENDED"),
    ("MFA_RESET", "MFA_REQUIRED"), ("USER_LOGOUT", "SESSION_REVOKED"), ("USER_REVOKED", "SESSION_REVOKED"), ("motif futur", "SESSION_REVOKED"), (None, "SESSION_REVOKED"),
    # nobody withdrew anything: too old, or replaced by the same person in the same browser
    ("IDLE_TIMEOUT", "SESSION_NOT_FOUND"), ("ABSOLUTE_EXPIRY", "SESSION_NOT_FOUND"), ("REPLACED_IN_BROWSER", "SESSION_NOT_FOUND"), ("CONTEXT_SWITCH", "SESSION_NOT_FOUND"),
])
def test_a_closed_session_answers_with_the_recorded_reason(reason, expected):
    assert code(Shelf(ended=(True, reason))) == expected
    assert ended(reason, known=True).recorded_reason == reason


def test_unknown_and_missing_prove_nothing_the_others_do():
    assert code(Shelf()) == "SESSION_NOT_FOUND"
    assert not missing_cookie().confirmed and not ended(None, known=False).confirmed
    assert all(Refusal(c).confirmed for c in RefusalCode if c.value not in ("COOKIE_MISSING", "SESSION_NOT_FOUND"))
    assert account_refusal(active=True, unchanged=True) is None


def test_a_secret_replaced_meanwhile_is_asked_again_never_refused():
    r = SessionRenewal(Shelf(replayed=True)).examine("d")
    assert r.replayed and r.refusal is None


class FakeRedis:
    def __init__(self):
        self.rows, self.todo = {}, []

    def pipeline(self, transaction=False):
        return self

    def hincrby(self, key, field, n):
        self.rows.setdefault(key, {})[field] = self.rows.get(key, {}).get(field, 0) + n

    def expire(self, key, ttl):
        assert ttl == 8 * 24 * 3600

    def hgetall(self, key):
        self.todo.append(self.rows.get(key, {}))

    def execute(self):
        out, self.todo = self.todo, []
        return out


def test_refusals_are_counted_by_cause_and_say_nothing_of_the_person(caplog):
    r = FakeRedis(); journal = RedisRefusalJournal("redis://unused", client=r); now = datetime(2026, 12, 28, 10, tzinfo=timezone.utc)
    with caplog.at_level("INFO", logger="edusync.iam"):
        journal.note(ended("PASSWORD_RESET", known=True), now); journal.note(missing_cookie(), now); journal.note(missing_cookie(), now.replace(day=25))
    assert journal.counts(24, now) == {"PASSWORD_CHANGED": 1, "COOKIE_MISSING": 1} and journal.counts(7 * 24, now)["COOKIE_MISSING"] == 2
    assert caplog.messages[0] == "session.refused code=PASSWORD_CHANGED reason=PASSWORD_RESET"


def test_a_silent_counter_never_breaks_the_answer():
    class Down:
        def pipeline(self, transaction=False):
            raise ConnectionError
    journal = RedisRefusalJournal("redis://unused", client=Down())
    journal.note(missing_cookie())
    assert journal.counts(24) is None and reconnections(None, None)["state"] == "NOT_CONFIGURED"


def test_the_health_screen_explains_without_alarming():
    c = reconnections({"PASSWORD_CHANGED": 2, "COOKIE_MISSING": 5}, {"PASSWORD_CHANGED": 3, "COOKIE_MISSING": 9, "SCHOOL_SUSPENDED": 1})
    assert c["state"] == "OK" and c["value"] == 7 and c["detail"] == "7 sur 24 h"
    assert [x["code"] for x in c["causes"]] == ["COOKIE_MISSING", "PASSWORD_CHANGED", "SCHOOL_SUSPENDED"]
    assert set(CAUSES) == {x.value for x in RefusalCode} and reconnections({}, {})["detail"] == "Aucune sur 24 h"
