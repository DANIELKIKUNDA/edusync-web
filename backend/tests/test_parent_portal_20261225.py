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
    assert o.with_modules(finance=True, pedagogy=False) == Opening(True, False, False, False, False, PAID_MONTHS)
    assert check_rule(FREE) and pytest.raises(ValueError, check_rule, "AUTRE")


def test_the_portal_never_keeps_a_school_alive_alone():
    known = set(V1_MODULES) | {PEDAGOGY, PARENTS}
    check_withdrawal(PARENTS, known=known, active=known, dependents={})
    with pytest.raises(ModuleRuleError, match="seul module"):
        check_withdrawal(PEDAGOGY, known=known, active=known - set(FINANCE_BUNDLE), dependents={})


# --- what the parent reads --------------------------------------------------------------------------------------------
from datetime import date  # noqa: E402
from decimal import Decimal  # noqa: E402

from edusync.modules.parents.application.child import ChildQueries  # noqa: E402
from edusync.modules.parents.domain.opening import Closed  # noqa: E402
from edusync.modules.parents.domain.money import Charge, late_labels, situation  # noqa: E402
from edusync.modules.parents.domain.school_results import Course, advice, failures  # noqa: E402
from edusync.modules.parents.domain.presence import Missed  # noqa: E402
from edusync.modules.parents.ports.child_file import Proclaimed  # noqa: E402


def month(label, due, paid=0, currency="USD"):
    return Charge(label, currency, Decimal(50), Decimal(paid), due)


YEAR = [month("Octobre", date(2026, 10, 31)), month("Novembre", date(2026, 11, 5), 20), month("Décembre", date(2026, 12, 31))]


def test_a_month_is_late_once_it_is_over():
    """The owner's example: proclamation on 10 November → October must be paid, not November."""
    assert late_labels(YEAR, date(2026, 11, 10)) == ["Octobre"]
    assert late_labels(YEAR, date(2026, 12, 1)) == ["Octobre", "Novembre"]
    assert late_labels([month("Octobre", date(2026, 10, 31), 50)], date(2026, 11, 10)) == []


def test_two_currencies_are_never_added():
    s = situation([*YEAR, month("Frais de l’État", date(2026, 9, 30), currency="CDF")], date(2026, 11, 10))
    assert s["late"] == [{"currency": "CDF", "amount": "50"}, {"currency": "USD", "amount": "50"}] and s["now"] == [{"currency": "USD", "amount": "30"}]
    assert [f["state"] for f in s["fees"]] == ["LATE", "NOW", "LATER", "LATE"] and s["fees"][1]["partial"]


COURSES = [Course("Mathématiques", 8, 20), Course("Français", 2, 10), Course("Religion", 10, 20), Course("Anglais", 9, 20), Course("Atelier", 1, 10, counts=False)]


def test_failures_the_weakest_first_and_half_is_a_pass():
    assert [c.label for c in failures(COURSES)] == ["Français", "Mathématiques", "Anglais"]
    assert "Français et Mathématiques" in advice(COURSES)[0] and "3 échecs" in advice(COURSES)[-1]


def test_advice_without_failure_or_with_a_missing_mark():
    assert advice([Course("Religion", 10, 20)]) == ["Aucun échec. Félicitez votre enfant : un encouragement aide à continuer."]
    told = advice([Course("Religion", 10, 20), Course("Dessin", None, 10)])
    assert len(told) == 1 and "Dessin" in told[0]


class File:
    def __init__(self, charges=YEAR): self._c = charges
    def charges(self): return self._c
    def payments(self): return [{"id": "b", "receipt": "R2", "cancelled": True}, {"id": "a", "receipt": "R1", "cancelled": False}]
    def receipt(self, payment_id): return f"PDF {payment_id}".encode()
    def proclaimed(self): return [Proclaimed("P1", "1re période", date(2026, 11, 10), "CLASSE", 4, 30, 30, 80, "37,5", COURSES)]
    def days_called(self): return 40
    def has_bulletin(self): return True
    def bulletin(self, proclaimed): return f"PDF {[c.code for c in proclaimed]}".encode()
    def missed(self): return [Missed(date(2026, 11, 9), "ABSENT", None), Missed(date(2026, 11, 3), "LATE", None), Missed(date(2026, 10, 3), "ABSENT", "Maladie")]
    def conduct(self): return []


def reads(opening, charges=YEAR):
    return ChildQueries(File(charges), opening, date(2026, 11, 10))


def test_the_bulletin_follows_the_choice_of_the_school():
    assert reads(Opening()).results()["columns"][0]["failures"] == ["Français", "Mathématiques", "Anglais"]
    kept = reads(Opening(bulletin_rule=PAID_MONTHS)).results()
    assert kept["columns"] == [] and kept["kept_back"] == {"labels": ["Octobre"], "periods": ["1re période"]}
    paid = [month("Octobre", date(2026, 10, 31), 50), *YEAR[1:]]
    assert reads(Opening(bulletin_rule=PAID_MONTHS), paid).results()["columns"]


def test_a_receipt_opens_for_a_payment_of_this_child_only():
    assert reads(Opening()).receipt("a") == b"PDF a"
    for wrong, why in (("b", "annulé"), ("of-another-child", "introuvable")):
        with pytest.raises(LookupError, match=why):
            reads(Opening()).receipt(wrong)
    with pytest.raises(Closed):
        reads(Opening(payments=False)).receipt("a")


def test_the_bulletin_opens_with_the_results_and_never_before():
    paid = [month("Octobre", date(2026, 10, 31), 50), *YEAR[1:]]
    assert reads(Opening()).results()["bulletin"] and reads(Opening()).bulletin() == b"PDF ['P1']"
    late = reads(Opening(bulletin_rule=PAID_MONTHS))
    assert late.results()["bulletin"] is False
    with pytest.raises(PermissionError, match="Octobre"):
        late.bulletin()
    assert reads(Opening(bulletin_rule=PAID_MONTHS), paid).bulletin()
    with pytest.raises(Closed):
        reads(Opening(bulletins=False)).bulletin()
    nothing = reads(Opening())
    nothing.file.proclaimed = lambda: []
    assert nothing.results()["bulletin"] is False
    with pytest.raises(LookupError):
        nothing.bulletin()


def test_a_family_reads_only_what_was_proclaimed():
    from edusync.modules.pedagogy.domain.bulletin import SEMESTER_COLUMNS, only_sources, told
    assert told("SEMESTRIEL", SEMESTER_COLUMNS, ["P1"]) == ("P1",)
    assert told("SEMESTRIEL", SEMESTER_COLUMNS, ["P1", "P2"]) == ("P1", "P2")                # the semester itself is not told yet
    assert told("SEMESTRIEL", SEMESTER_COLUMNS, ["TOT_S1"]) == ("P1", "P2", "EX1", "TOT_S1")
    assert told("SEMESTRIEL", SEMESTER_COLUMNS, ["TG"]) == SEMESTER_COLUMNS and told("SEMESTRIEL", SEMESTER_COLUMNS, []) == ()
    assert told("SEMESTRIEL", ("P1",), ["TOT_S1"]) == ("P1",)                                  # nothing more than the school can print
    assert only_sources("SEMESTRIEL", ("P1",), {"MATHS": {"P1": 6, "P2": 9}, "DROIT": {"P2": 3}}) == {"MATHS": {"P1": 6}, "DROIT": {}}


def test_a_closed_door_is_closed_on_the_home_page_too():
    closed = reads(Opening(False, False, False, False))
    for door in (closed.payments, closed.results, closed.presence, closed.conduct):
        with pytest.raises(Closed):
            door()
    assert closed.news() == []


def test_home_says_what_is_late_and_the_last_valid_receipt():
    news = reads(Opening()).news()
    assert [n["kind"] for n in news] == ["LATE", "PAID", "ABSENT", "RESULTS"] and news[1]["payment"]["receipt"] == "R1"
    assert reads(Opening()).presence()["unjustified"] == 1


def test_the_doors_the_news_and_the_entry_are_rules_of_the_domain():
    from edusync.modules.parents.domain.access import AccountExists, check_entry
    from edusync.modules.parents.domain.news import news
    from edusync.modules.parents.domain.opening import FREE, PAID_MONTHS, Opening
    from edusync.modules.parents.domain.presence import presence
    assert Opening(bulletin_rule=PAID_MONTHS).results_kept_for(lambda: ["Octobre"]) == ["Octobre"] and Opening(bulletin_rule=FREE).results_kept_for(lambda: ["Octobre"]) == []
    days = [Missed(date(2026, 11, 3), "LATE", None), Missed(date(2026, 11, 2), "ABSENT", None), Missed(date(2026, 10, 2), "ABSENT", "Maladie")]
    assert {k: v for k, v in presence(days, 40).items() if k != "days"} == {"days_called": 40, "absent": 2, "unjustified": 1, "late": 1}
    told = news(money={"late": [1], "late_labels": ["Octobre"]}, payments=[{"cancelled": True}, {"cancelled": False}], missed=days, results="P1")
    assert [n["kind"] for n in told] == ["LATE", "PAID", "LATE_DAY", "RESULTS"] and news() == []
    never = lambda: pytest.fail("the old password is not asked")          # noqa: E731
    check_entry("Papillon 24", "+243812345678", has_account=False, forgot=False, matches=never)
    check_entry("Papillon 24", "+243812345678", has_account=True, forgot=True, matches=never)
    with pytest.raises(AccountExists):
        check_entry("autre", "+243812345678", has_account=True, forgot=False, matches=lambda: False)
