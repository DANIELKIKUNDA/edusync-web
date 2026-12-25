"""Portail parents, étape 1: the rules of the entry, without database."""
from datetime import datetime, timedelta, timezone

import pytest

from edusync.modules.parents.application.entry import Activate, EntryHandler, SignIn
from edusync.modules.parents.domain.access import AccountExists, CODE_FAILURES, CodeRefused, WaitingCode, check_password, phone_of
from edusync.modules.parents.domain.opening import FREE, PAID_MONTHS, Opening, check_rule
from edusync.modules.parents.ports.gate import Account
from edusync.modules.school_modules.domain.catalog import FINANCE_BUNDLE, PARENTS, PEDAGOGY, ModuleRuleError, V1_MODULES, check_withdrawal

NOW = datetime(2026, 12, 25, tzinfo=timezone.utc)
PHONE = "+243812345678"


class Secrets:
    def fingerprint(self, phone, code): return f"{phone}/{code}"
    def hash(self, password): return "h:" + password
    def matches(self, password, encoded): return encoded == "h:" + password


class Gate:
    def __init__(self, code="12345678", account=None, **k):
        self.codes = [WaitingCode("c1", "school-a", "guardian", "Mère", f"{PHONE}/{code}", k.get("failures", 0), k.get("until", NOW + timedelta(days=1)))]
        self.saved, self.linked, self.withdrawn = account, [], []

    def waiting_codes(self, phone): return self.codes if phone == PHONE else []
    def use_code(self, code_id): self.codes = []; return True
    def account(self, phone): return self.saved if phone == PHONE else None
    def create_account(self, phone, name, h): self.saved = Account("a", phone, name, h, 1); return self.saved
    def change_password(self, i, h): self.saved = Account(i, PHONE, "Mère", h, self.saved.version + 1); return self.saved
    def link(self, *a): self.linked.append(a)
    def withdraw_links(self, a, reason): self.withdrawn.append(a)


def enter(gate, **k):
    return EntryHandler(gate, Secrets(), NOW).activate(Activate(**{"phone": "0812345678", "code": "1234 5678", "password": "mangue2026", **k}))


@pytest.mark.parametrize("typed", ["0812345678", "081 234 56 78", "812345678", "243812345678", "+243 81 234 5678", "00243812345678", "+2430812345678"])
def test_one_number_however_it_is_typed(typed):
    assert phone_of(typed) == PHONE


@pytest.mark.parametrize("typed", ["", None, "12", "08123", "+24381234"])
def test_not_a_phone(typed):
    assert phone_of(typed) is None


def test_first_entry_creates_the_account_and_spends_the_code():
    gate = Gate()
    assert enter(gate).full_name == "Mère" and gate.linked == [("a", "school-a", "guardian")]
    with pytest.raises(CodeRefused):
        enter(gate)


@pytest.mark.parametrize("gate,typed", [(Gate(), {"code": "00000000"}), (Gate(), {"phone": "0999999999"}), (Gate(until=NOW), {}), (Gate(failures=CODE_FAILURES), {})])
def test_wrong_late_or_worn_out_code_gives_the_same_answer(gate, typed):
    with pytest.raises(CodeRefused):
        enter(gate, **typed)
    assert gate.linked == []


def test_a_weak_password_does_not_spend_the_code():
    gate = Gate()
    with pytest.raises(ValueError):
        enter(gate, password="12345678")
    assert gate.codes and enter(gate)


def test_a_code_never_opens_the_account_of_someone_else():
    gate = Gate(account=Account("a", PHONE, "Mère", "h:ancien2026", 1))
    with pytest.raises(AccountExists):
        enter(gate)
    assert gate.codes and not gate.linked                       # nothing spent, nothing opened
    assert enter(gate, password="ancien2026").version == 1 and not gate.withdrawn


def test_a_forgotten_password_closes_the_other_schools():
    gate = Gate(account=Account("a", PHONE, "Mère", "h:ancien2026", 1))
    assert enter(gate, forget_old=True).version == 2 and gate.withdrawn == ["a"] and len(gate.linked) == 1


def test_sign_in():
    h = EntryHandler(Gate(account=Account("a", PHONE, "Mère", "h:ancien2026", 1)), Secrets(), NOW)
    assert h.sign_in(SignIn("812345678", "ancien2026")) and not h.sign_in(SignIn("812345678", "x")) and not h.sign_in(SignIn("0999999999", "ancien2026"))


@pytest.mark.parametrize("password", ["court1", "aaaaaaaaaa", "12345678", "0812345678", "98765432"])
def test_passwords_easy_to_guess(password):
    with pytest.raises(ValueError):
        check_password(password, PHONE)


def test_a_part_the_school_did_not_take_is_closed_and_blocks_nothing():
    o = Opening(bulletin_rule=PAID_MONTHS)
    assert o.with_modules(finance=False, pedagogy=True) == Opening(payments=False)
    assert o.with_modules(finance=True, pedagogy=False) == Opening(True, False, False, False, PAID_MONTHS)
    assert check_rule(FREE) and pytest.raises(ValueError, check_rule, "AUTRE")


def test_the_portal_never_keeps_a_school_alive_alone():
    known = set(V1_MODULES) | {PEDAGOGY, PARENTS}
    check_withdrawal(PARENTS, known=known, active=known, dependents={})
    with pytest.raises(ModuleRuleError, match="seul module"):
        check_withdrawal(PEDAGOGY, known=known, active=known - set(FINANCE_BUNDLE), dependents={})
