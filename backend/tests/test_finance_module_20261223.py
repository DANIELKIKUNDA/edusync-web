"""Modules à la carte (owner, 2026-12-23): Finance is a switch per school, like the Pédagogie."""
import json
from pathlib import Path

import pytest

from edusync.modules.school_modules.domain.catalog import (
    FINANCE, FINANCE_BUNDLE, ModuleRuleError, PEDAGOGY, V1_MODULES, bundle, check_activation, check_withdrawal, is_finance_right,
    ENROLLER_RIGHTS, modules_at_creation, with_enroller, without_finance,
)
from edusync.modules.settings.domain.models import compute_readiness

ROOT = Path(__file__).resolve().parents[2]
CAPS = {c["code"] for c in json.loads((ROOT / "contracts/CAPABILITY_REGISTRY.json").read_text(encoding="utf-8"))["capabilities"]}
DEPENDENTS = {"RECOVERY": ["FINANCE"], "REPORTS": ["FINANCE"], PEDAGOGY: ["CORE_SCHOOL"]}


def test_no_money_right_is_left_and_no_other_right_is_lost():
    kept = {c for c in CAPS if not is_finance_right(c)}
    money = ("finance", "payment", "payroll", "tariff", "receipt", "fee_type", "contribution", "account", "arrear", "collect", "cash")
    exceptions = {c for c in kept if any(w in c for w in money)}
    assert not {c for c in exceptions if not c.startswith(("access.", "platform.", "users.", "headcounts.", "subscription."))}, sorted(exceptions)
    for family in ("students.", "families.", "pedagogy.", "documents.templates", "headcounts.", "settings.structure.", "settings.academic_year.",
                   "communications.", "personnel.assignments", "stewardship."):
        for c in (c for c in CAPS if c.startswith(family) and not c.startswith("students.account.")):
            assert not is_finance_right(c), c
    assert not is_finance_right("enrollments.create") and not is_finance_right("personnel.staff_children.read")


def test_scopes_follow_the_rights():
    rights, scopes = without_finance(frozenset({"finance.checkout.collect", "students.read"}),
                                     (("finance.checkout.collect", "SCHOOL", "x"), ("students.read", "SCHOOL", "x")))
    assert rights == {"students.read"} and scopes == (("students.read", "SCHOOL", "x"),)


def test_the_secretariat_enrolls_without_finance_and_gets_no_money_right():
    assert set(ENROLLER_RIGHTS) == {"enrollments.create", "enrollments.reenroll", "families.resolve"} <= CAPS
    assert not any(is_finance_right(c) for c in ENROLLER_RIGHTS)
    g = [("enrollments.create", "SCHOOL", None)]
    assert with_enroller(frozenset({"students.read"}), None, g) == {"students.read", "enrollments.create"}
    assert with_enroller(frozenset(), (("enrollments.create", "SCHOOL", None),), g)[1] == (("enrollments.create", "SCHOOL", None),)


def test_one_switch_moves_the_whole_finance_and_needs_another_module():
    both = set(V1_MODULES) | {PEDAGOGY}
    assert bundle(FINANCE) == FINANCE_BUNDLE == ("FINANCE", "RECOVERY", "REPORTS") and bundle(PEDAGOGY) == (PEDAGOGY,)
    check_withdrawal(FINANCE, known=both, active=both, dependents=DEPENDENTS)
    with pytest.raises(ModuleRuleError, match="seul module"):
        check_withdrawal(FINANCE, known=both, active=set(V1_MODULES), dependents=DEPENDENTS)
    with pytest.raises(ModuleRuleError, match="seul module"):
        check_withdrawal(PEDAGOGY, known=both, active=both - set(FINANCE_BUNDLE), dependents=DEPENDENTS)
    check_activation(FINANCE, known=both, active=both - set(FINANCE_BUNDLE), dependencies=["CORE_SCHOOL"], school_status="ACTIVE")


def test_choice_at_the_creation_of_a_school():
    assert modules_at_creation(finance=True, pedagogy=False) == (V1_MODULES, ())
    given, not_taken = modules_at_creation(finance=False, pedagogy=True)
    assert PEDAGOGY in given and not set(given) & set(FINANCE_BUNDLE) and not_taken == FINANCE_BUNDLE
    assert set(modules_at_creation(finance=True, pedagogy=True)[0]) == set(V1_MODULES) | {PEDAGOGY}
    with pytest.raises(ModuleRuleError, match="au moins un module"):
        modules_at_creation(finance=False, pedagogy=False)


def test_the_finance_is_closed_only_by_an_explicit_withdrawal():
    sql = (ROOT / "backend/migrations/0148_finance_module_switch.sql").read_text(encoding="utf-8")
    assert "status = 'REVOKED' AND subscription_id IS NULL" in sql and "OR NOT EXISTS" in sql
    assert "REVOKE ALL ON FUNCTION school_finance_active(uuid) FROM PUBLIC" in sql
    assert not any(w in sql.upper() for w in ("DELETE FROM", "UPDATE ", "INSERT INTO", "DROP ", "TRUNCATE"))


def test_a_school_without_finance_has_no_fee_to_configure():
    args = dict(school_id="s", has_identity=True, active_years=1, enabled_sections=1, enabled_classes=1, active_fee_types=0, active_tariffs=0,
                internal_notifications_enabled=True, external_sms_enabled=False)
    codes = lambda **k: {i.code for i in compute_readiness(**args, **k).items}  # noqa: E731
    assert codes() - codes(finance=False) == {"FEE_TYPES", "TARIFFS", "LATE_ARRIVALS", "ENROLLMENT_POLICY", "PAYMENT_POLICY", "CASHIER"}
