"""Cash sessions: rules, commands and queries without a database. Fictitious data only."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D
from uuid import uuid4

import pytest

from edusync.modules.finance_cash.application.session_commands import CloseSession, CloseSessionHandler, OpenSession, OpenSessionHandler
from edusync.modules.finance_cash.application.session_queries import CashSessions
from edusync.modules.finance_cash.domain.session import Closing, Movements, NotYourSession, SecondSessionToday, SessionNotFound, statement

TODAY, NOON = date(2026, 12, 20), datetime(2026, 12, 20, 12, tzinfo=timezone.utc)
ZERO = {"CDF": D(0), "USD": D(0)}


class Ledger:
    def __init__(self, already=None, closing=None, race=False): self.already, self.closing, self.race, self.opened = already, closing, race, 0
    def today(self): return TODAY
    def open_for_update(self): return self.already
    def last_closing_today(self): return self.closing
    def require_school_day_open(self, day): ...

    def open(self, opening):
        if self.race:
            return None
        self.opened += 1
        return {"id": uuid4(), "opening_cdf": opening["CDF"], "opening_usd": opening["USD"]}

    def close(self, session_id, counted, note): return {**self.already, "counted_cdf": counted["CDF"], "counted_usd": counted["USD"]}


@pytest.mark.parametrize("ledger,message", [(Ledger({"business_date": TODAY}), "déjà ouverte$"), (Ledger({"business_date": TODAY - timedelta(1)}), "celle du 19/12/2026"),
                                            (Ledger(race=True), "déjà ouverte$")])
def test_a_cashier_has_one_open_session(ledger, message):
    with pytest.raises(ValueError, match=message):
        OpenSessionHandler(ledger)(OpenSession(ZERO))
    assert not ledger.opened


def test_a_second_session_the_same_day_needs_a_confirmation():
    ledger = Ledger(closing=Closing(NOON, "14 h 00"))
    with pytest.raises(SecondSessionToday, match="14 h 00"):
        OpenSessionHandler(ledger)(OpenSession(ZERO))
    with pytest.raises(ValueError, match="hors connexion ignorée"):
        OpenSessionHandler(ledger)(OpenSession(ZERO, offline=True, made_at=NOON - timedelta(hours=1)))
    OpenSessionHandler(ledger)(OpenSession(ZERO, confirmed_second=True))
    OpenSessionHandler(ledger)(OpenSession(ZERO, offline=True, made_at=NOON + timedelta(hours=1)))
    assert ledger.opened == 2


def test_the_expected_cash_and_the_gap_keep_currencies_apart():
    moved = Movements({"CDF": D(5000)}, {"CDF": D(1000), "USD": D(20)}, {"CDF": D(700)}, {"CDF": D(300)})
    shown = statement({"opening_cdf": D(100), "opening_usd": None, "counted_cdf": D(5000), "counted_usd": None}, moved)
    assert (shown["cdf"]["receipts"], shown["cdf"]["expected_cash"], shown["cdf"]["variance"]) == ("6000", "5100", "-100")
    assert (shown["usd"]["expected_cash"], shown["usd"]["counted"], shown["usd"]["variance"]) == ("20", None, None)


class Reader:
    def __init__(self, *sessions): self.sessions, self.reads = sessions, 0
    def find(self, session_id): return next((s for s in self.sessions if s["id"] == session_id), None)
    def by_fee(self, session_id): return []

    def page(self, wanted, limit, offset):
        self.wanted = wanted
        return len(self.sessions), list(self.sessions)

    def movements(self, ids):
        self.reads += 1
        return {}

    def openers(self, ids):
        self.reads += 1
        return {self.sessions[0]["id"]: "u"}


class Names:
    def find(self, ids): return {"u": "Mme Essai"}


def test_closing_tells_the_supervision_and_needs_an_open_session():
    told = []
    notice = type("Notice", (), {"send": lambda self, s: told.append(s)})()
    with pytest.raises(ValueError, match="Aucune caisse ouverte"):
        CloseSessionHandler(Ledger(), Reader(), notice)(CloseSession(ZERO))
    out = CloseSessionHandler(Ledger({"id": uuid4(), "opening_cdf": D(50)}), Reader(), notice)(CloseSession(ZERO))
    assert told == [out] and out["cdf"]["variance"] == "-50"


def test_a_cashier_sees_only_his_sessions_and_a_page_costs_the_same_reads():
    mine, other = uuid4(), uuid4()
    reader = Reader(*({"id": uuid4(), "membership_id": other} for _ in range(30)))
    cashier, leader = (CashSessions(reader, Names(), mine, sees) for sees in (False, True))
    with pytest.raises(NotYourSession):
        cashier.by_fee(reader.sessions[0]["id"])
    with pytest.raises(SessionNotFound):
        leader.by_fee(uuid4())
    assert leader.by_fee(reader.sessions[0]["id"]) == []
    _, items = leader.page(TODAY, TODAY, status=None, membership_id=other, limit=31, offset=0)
    assert reader.reads == 2 and reader.wanted.membership_id == other and [i["cashier_name"] for i in items[:2]] == ["Mme Essai", "—"]
    cashier.page(TODAY, TODAY, status=None, membership_id=other, limit=31, offset=0)
    assert reader.wanted.membership_id == mine
