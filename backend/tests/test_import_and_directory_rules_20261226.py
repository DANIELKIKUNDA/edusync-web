"""Data taken over from files, enrolment of a family, and the screens of the platform, on in-memory ports."""
from datetime import date, datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

from edusync.modules.migration_import.application.commands import CancelImportHandler, ImportPastPaymentsHandler, ImportPeopleHandler
from edusync.modules.migration_import.domain.batches import STALE_ANALYSIS, ImportBatch, ImportRow
from edusync.modules.platform.application.queries import AccountQueries, DashboardQuery, SchoolQueries, next_school_code
from edusync.modules.platform.domain.school_identity import check_can_be_edited, cities, clean_identity
from edusync.modules.platform.domain.searches import AccountSearch, SchoolSearch, scope_of
from edusync.modules.schooling.domain.enrollment_batch import BenefitsAsked, benefit_terms, reaches, required_fields
from edusync.shared.application.context import ActorContext
from edusync.shared.application.errors import NotFound
from edusync.shared.domain.errors import RuleViolation

ME = ActorContext(user_id=uuid4(), school_id=uuid4(), membership_id=None, permissions=frozenset())


def refused(status, call, words=""):
    with pytest.raises(RuleViolation) as e:
        call()
    assert e.value.status == status and words in str(e.value)


# ------------------------------------------------------------------------------------------------ imports
class Store:
    """Batches, people, past payments and journal."""
    def __init__(self, rows=(), status="ANALYZED", errors=0, warnings=0):
        self.batch = ImportBatch(uuid4(), status, len(rows) - warnings, warnings, errors, uuid4()); self.lines = list(rows)
        self.closed, self.cancelled_, self.added, self.settled, self.noted, self.log, self.known, self.owed = [], [], [], [], [], [], False, {}
    def locked(self, kind, school_id, batch_id): return self.batch if batch_id == self.batch.id else None
    def rows(self, kind, school_id, batch_id): return self.lines
    def close(self, kind, batch_id): self.closed.append(kind)
    def cancel(self, kind, school_id, batch_id): self.cancelled_.append(kind)
    def pupil_exists(self, *a): return self.known
    def add_pupil(self, row_id, pupil): self.added.append(pupil)
    def employee_exists(self, *a): return self.known
    def add_staff(self, row_id, member): self.added.append(member)
    def charge(self, school_id, charge_id): return self.owed.get(charge_id)
    def reference_known(self, *a): return self.known
    def settle(self, school_id, row, part, *, reason, by): self.settled.append((part.charge_id, part.amount, reason)); return uuid4()
    def note(self, school_id, batch_id, row, charge_id, settlement_id): self.noted.append(charge_id)
    def executed(self, actor, kind, batch_id, *, audit, event, key=None): self.log.append((kind, audit))
    def cancelled(self, actor, kind, batch_id, reason): self.log.append(("CANCELLED", reason))


def pupil(status="VALID", **k):
    return ImportRow(uuid4(), status, {"last_name": "KABEYA", "middle_name": "MUKENDI", "first_name": "Grace", "gender": "F", "class_id": str(uuid4()), "guardian_name": "Papa", "guardian_phone": "+243810000001"} | k)


def payment(status="VALID", **k):
    return ImportRow(uuid4(), status, {"charge_id": "c1", "amount": "30", "currency": "USD", "paid_on": "2026-10-01", "reference": "R1"} | k)


def owed(net, paid="0"): return {"net_amount": net, "decisions": "0", "paid_amount": paid, "outside_cash": "0"}


def test_a_batch_is_carried_out_once_and_never_with_errors_or_unread_warnings():
    run = lambda s, ok=False: ImportPeopleHandler(s, s, s, today=lambda: date(2026, 12, 26)).pupils(ME, s.batch.id, accept_warnings=ok, key="k")  # noqa: E731
    s = Store([pupil()]); out = run(s)
    assert out["imported"] == 1 and s.closed == ["students"] and s.log[0][1]["separate_households_confirmed"]
    done = Store([pupil()], status="EXECUTED"); assert run(done)["replayed"] and done.added == []
    refused(409, lambda: run(Store([pupil()], errors=1)), "erreur")
    doubt = Store([pupil("WARNING")], warnings=1); refused(409, lambda: run(doubt), "avertissements")
    doubt.known = True; assert run(doubt, True)["imported"] == 1                        # accepted knowingly
    with pytest.raises(NotFound): ImportPeopleHandler(s, s, s).pupils(ME, uuid4(), accept_warnings=False)


def test_a_pupil_imported_since_the_analysis_stops_the_whole_batch():
    s = Store([pupil()]); s.known = True
    refused(409, lambda: ImportPeopleHandler(s, s, s).pupils(ME, s.batch.id, accept_warnings=False), STALE_ANALYSIS)
    assert s.closed == [] and s.log == []


def test_each_imported_pupil_has_their_own_family_and_keeps_the_real_date():
    s = Store([pupil(enrolled_on="2026-09-07", previous_school="EP 1"), pupil(guardian_name=None, guardian_phone=None, enrollment_kind="REENROLLMENT", previous_school="EP 1")])
    ImportPeopleHandler(s, s, s).pupils(ME, s.batch.id, accept_warnings=False)
    a, b = s.added
    assert a.family.id != b.family.id and a.student.family_id == a.family.id and a.enrollment.enrolled_on == date(2026, 9, 7)
    assert (a.enrollment.enrollment_kind, a.enrollment.origin_school, b.enrollment.enrollment_kind, b.enrollment.origin_school) == ("TRANSFER_IN", "EP 1", "REENROLLMENT", None)
    assert a.guardian.full_name == "Papa" and b.guardian is None and b.family.contact_status == "TO_COMPLETE"


def test_past_payments_lower_what_is_owed_and_never_touch_the_cash_desk():
    s = Store([payment(allocations=[{"charge_id": "c1", "amount": "30"}, {"charge_id": "c2", "amount": "10"}], amount="40", notes="cahier")]); s.owed = {"c1": owed("30"), "c2": owed("30")}
    out = ImportPastPaymentsHandler(s, s, s).execute(ME, s.batch.id, accept_warnings=False)
    assert out["cash_created"] is False and out["receipt_created"] is False and [x[:2] for x in s.settled] == [("c1", "30"), ("c2", "10")] and s.noted == ["c1"]
    assert s.settled[0][2] == "Reprise historique importée — hors caisse · cahier"


@pytest.mark.parametrize("charge,known,words", [(owed("30", paid="5"), False, "supérieur au reste"), (None, False, STALE_ANALYSIS), (owed("30"), True, "déjà reprise")])
def test_past_payments_are_checked_again_at_the_last_moment(charge, known, words):
    s = Store([payment()]); s.owed, s.known = {"c1": charge}, known
    refused(409, lambda: ImportPastPaymentsHandler(s, s, s).execute(ME, s.batch.id, accept_warnings=False), words)
    assert s.settled == [] and s.closed == []


def test_a_batch_already_carried_out_is_never_cancelled():
    done, fresh = Store(status="EXECUTED"), Store()
    refused(409, lambda: CancelImportHandler(done, done).execute(ME, "staff", done.batch.id, "Erreur"), "Un lot exécuté ne peut pas être annulé")
    CancelImportHandler(fresh, fresh).execute(ME, "staff", fresh.batch.id, "Erreur de fichier")
    assert fresh.cancelled_ == ["staff"] and fresh.log == [("CANCELLED", "Erreur de fichier")]
    with pytest.raises(NotFound): CancelImportHandler(fresh, fresh).execute(ME, "autre", fresh.batch.id, "x")


# ------------------------------------------------------------------------------------------------ enrolment of a family
def test_reductions_are_never_added_up_and_stay_within_the_policy():
    with pytest.raises(ValueError, match="cumuler"): BenefitsAsked.of([{"large_family_beneficiary": True, "staff_beneficiary": True, "staff_member_id": "a"}])
    with pytest.raises(ValueError, match="agent"): BenefitsAsked.of([{"staff_beneficiary": True}])
    two = BenefitsAsked.of([{"staff_beneficiary": True, "staff_member_id": "a"}] * 2)
    two.check_staff({"max_beneficiaries": 2}, {"a": 0})
    with pytest.raises(ValueError, match="2 enfant"): two.check_staff({"max_beneficiaries": 2}, {"a": 1})
    with pytest.raises(ValueError, match="pas activée"): two.check_staff(None, {})
    one = BenefitsAsked(large_family=1)
    with pytest.raises(ValueError, match="1 bénéficiaire"): one.check_large_family({"free_beneficiaries": 1}, 1)
    with pytest.raises(ValueError, match="seuil de 3"): one.check_family_size({"min_children": 3}, 2, 0)
    groups = {"min_children": 3, "per_group": True, "free_beneficiaries": 1}
    assert one.check_family_size(groups, 6, 1) is True
    with pytest.raises(ValueError, match="2 déjà"): one.check_family_size(groups, 6, 2)
    assert benefit_terms({"discount_percent": 25, "applies_to_fee_codes": ["A", ""], "applies_to_fee_code": "A"}) == {"configured_percent": 25, "applies_to_fee_code": "A", "applies_to_fee_codes": ("A",)}


def test_a_school_may_ask_more_information_never_less_and_a_person_enrols_in_their_classes():
    assert required_fields({"required_student_fields": ["birth_date", "inconnu"]}) == ("last_name", "middle_name", "first_name", "gender", "class_id", "birth_date")
    cls = {"section_code": "Primaire", "code": "3A"}
    assert reaches([("SCHOOL", None)], cls) and reaches([("SECTION", "PRIMAIRE")], cls) and reaches([("CLASS", "3a")], cls) and not reaches([("SECTION", "SECONDAIRE")], cls) and not reaches([], cls)


# ------------------------------------------------------------------------------------------------ screens of the platform
def test_the_identity_of_a_school_is_cleaned_and_refused_in_plain_words():
    out = clean_identity({"name": " École A ", "province": "kinshasa", "phone": "0812345678", "city": " "})
    assert (out["name"], out["province"], out["phone"], out["city"]) == ("École A", "Kinshasa", "+243812345678", None)
    for typed, words in (({"name": "A", "province": "Kinshasa"}, "nom"), ({"name": "École"}, "province est"), ({"name": "École", "province": "Katanga"}, "26 provinces"),
                         ({"name": "École", "province": "Kinshasa", "phone": "12"}, "Numéro")):
        refused(422, lambda: clean_identity(typed), words)
    refused(409, lambda: check_can_be_edited("DISABLED", 1, 1), "désactivée"); refused(409, lambda: check_can_be_edited("ACTIVE", 2, 1), "entre-temps")
    assert cities("Kinshasa", ["KINSHASA", "Maluku"]) == ["Kinshasa", "Maluku"]
    taken = {"EDS-000001"}; numbers = iter([1, 2]); assert next_school_code(SimpleNamespace(next_number=lambda: next(numbers), taken=taken.__contains__)) == "EDS-000002"


def test_the_searches_refuse_what_does_not_exist():
    for bad in ({"status": "X"}, {"config": "X"}, {"sort": "X"}, {"sort": ""}): refused(422, lambda: SchoolSearch(**bad))
    for bad in ({"scope": "X"}, {"status": "X"}, {"role": "a'b"}, {"q": "x" * 81}): refused(422, lambda: AccountSearch(**bad))
    assert SchoolSearch(q="sainte-thérèse 2a").words == ("sainte", "thérèse", "2a")
    assert [scope_of(*x) for x in ((1, 1), (1, 0), (0, 1), (0, 0))] == ["BOTH", "PLATFORM", "SCHOOL", "NONE"]


def _sheet(admins=(), year=True, history=None):
    d = SimpleNamespace(school=lambda i: {"status": "ACTIVE", "phone": None, "contact_phone": "+243812345678"}, administrators=lambda i, r: list(admins), history=lambda i: history,
                        setup=lambda i: {"has_year": year, "has_classes": True, "has_fees": True},
                        counts=lambda i: {"users_active": 1, "users_disabled": 0, "invitations_pending": 0, "last_activity_at": None, "open_conflicts": 0})
    return SchoolQueries(d)


def test_the_readiness_of_a_school_never_locks_it():
    admin = {"user_active": True, "membership_active": True, "must_change_password": False, "invitation_pending": False}
    state = lambda *a, **k: _sheet(*a, **k).sheet(uuid4(), can_audit=False)  # noqa: E731
    assert [state()["config_state"], state([{**admin, "invitation_pending": True}])["config_state"], state([admin], year=False)["config_state"], state([admin])["config_state"]] \
        == ["ADMIN_MISSING", "ADMIN_PENDING", "INCOMPLETE", "COMPLETE"]
    ready = state([admin]); assert ready["global_lock"] is False and ready["ready_count"] == ready["total_gates"] == 5 and ready["history"] is None
    assert ready["school"]["contact_phone_display"] == "+243 81 234 5678"
    empty = SimpleNamespace(school=lambda i: None, account=lambda i: None)
    with pytest.raises(NotFound): SchoolQueries(empty).sheet(uuid4(), can_audit=True)
    with pytest.raises(NotFound): AccountQueries(empty).one(uuid4(), can_security=True)


def test_the_security_of_an_account_is_only_read_for_whoever_may_see_it():
    d = SimpleNamespace(account=lambda i: {"id": i}, platform_roles=lambda i: [], memberships=lambda i: [{"active": True, "roles": None}], security=lambda i: {"mfa_enrolled": True})
    assert AccountQueries(d).one(uuid4(), can_security=False)["security"] is None and AccountQueries(d).one(uuid4(), can_security=True)["security"]["mfa_enrolled"]


def test_the_first_screen_shows_nothing_beyond_the_rights_and_counts_only_what_can_be_done():
    read = []
    f = SimpleNamespace(schools=lambda: {"total": 5, "active": 4, "suspended": 1}, active_accesses=lambda: 9, schools_without=lambda r: 2, pending_invitations=lambda: 3,
                        blocked_events=lambda s: read.append("events") or 1, school_states=lambda: [], status_changes=lambda: [], recent_activity=lambda: read.append("audit") or [])
    now = datetime(2026, 12, 26, tzinfo=timezone.utc); show = lambda rights, **k: DashboardQuery(f).screen(rights, **({"backup": None, "managers": None} | k), now=now)  # noqa: E731
    seen = show({"platform.schools.read"})
    assert read == [] and seen["recent_activity"] is None and seen["kpis"]["actions_required"] == 0
    assert [(w["key"], w["tone"]) for w in seen["watchlist"]] == [("schools_without_admin", "info"), ("schools_suspended", "info"), ("pending_invitations", "info")]
    full = show({"platform.school_admin.bootstrap", "platform.audit.read", "platform.health.read"}, managers=1, backup={"state": "DOWN", "detail": "x"})
    assert full["kpis"]["actions_required"] == 2 + 1 + 1 + 1 and read == ["events", "audit"] and full["recent_activity"] == []
