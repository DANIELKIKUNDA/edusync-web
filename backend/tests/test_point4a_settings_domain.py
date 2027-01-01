from datetime import date
from uuid import uuid4

import pytest

from edusync.modules.settings.domain.models import AcademicYear, AcademicYearStatus, compute_readiness


def year(status=AcademicYearStatus.PREPARED):
    return AcademicYear(
        school_id=uuid4(), code="2026-2027", label="2026-2027",
        start_date=date(2026, 9, 1), end_date=date(2027, 7, 31), status=status,
    )


def test_academic_year_lifecycle_is_explicit_and_no_closed_direct_activation():
    y=year(); y.activate(); assert y.status == AcademicYearStatus.ACTIVE
    y.close(); assert y.status == AcademicYearStatus.CLOSED
    with pytest.raises(ValueError): y.activate()
    y.reopen(); assert y.status == AcademicYearStatus.PREPARED
    y.activate(); y.close(); y.archive(); assert y.status == AcademicYearStatus.ARCHIVED
    y.reopen(); assert y.status == AcademicYearStatus.PREPARED


def test_readiness_is_progressive_not_global_lock():
    sid=uuid4()
    snap=compute_readiness(
        school_id=sid,has_identity=True,active_years=0,enabled_sections=0,enabled_classes=0,
        active_fee_types=0,active_tariffs=0,internal_notifications_enabled=True,external_sms_enabled=False,
    )
    assert snap.percent < 100
    by_code={x.code:x for x in snap.items}
    assert by_code['ACADEMIC_YEAR'].blocking_only_for == ('ENROLL_STUDENT','GENERATE_FEES')
    assert by_code['EXTERNAL_SMS'].state == 'NOT_APPLICABLE'
    assert by_code['IDENTITY'].state == 'READY'


def test_a_hundred_per_cent_means_that_the_first_pupil_is_billed_right():
    """Owner's document, 31/12/2026: what only the school can decide counts, as « À vérifier », and blocks nothing."""
    ready = dict(school_id=uuid4(), has_identity=True, active_years=1, enabled_sections=1, enabled_classes=1, active_fee_types=1, active_tariffs=3,
                 internal_notifications_enabled=True, external_sms_enabled=False)
    said = dict(monthly_tariffs=2, admission_reviewed=True, payment_rules_set=True, cashiers=1)
    state = lambda **k: {i.code: i.state for i in compute_readiness(**{**ready, **k}).items}  # noqa: E731
    assert compute_readiness(**ready, **said).percent == 100
    for missing, code in (({"arrivals_missing": True}, "LATE_ARRIVALS"), ({"admission_reviewed": False}, "ENROLLMENT_POLICY"), ({"payment_rules_set": False}, "PAYMENT_POLICY"), ({"cashiers": 0}, "CASHIER")):
        snap = compute_readiness(**{**ready, **said, **missing})
        assert snap.percent < 100 and [(i.code, i.state, i.blocking_only_for) for i in snap.items if i.state == "TO_CONFIRM"] == [(code, "TO_CONFIRM", ())]
    assert state(**{**said, "monthly_tariffs": 0})["LATE_ARRIVALS"] == "NOT_APPLICABLE"            # no monthly fee: nothing to decide
    assert state(**{**said, "monthly_tariffs": 0, "active_tariffs": 0})["LATE_ARRIVALS"] == "TO_CONFIRM"
