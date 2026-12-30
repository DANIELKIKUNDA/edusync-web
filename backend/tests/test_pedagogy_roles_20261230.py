"""Owner, 2026-12-30: a school that buys the pedagogy opens it, by default, to the pedagogic roles only."""
import json
from pathlib import Path

from edusync.modules.access.application.projection import navigation
from edusync.modules.pedagogy.domain.calendar import may_manage
from edusync.modules.settings.domain.models import compute_readiness

ROOT = Path(__file__).resolve().parents[2]
ROLES = json.loads((ROOT / "contracts/CAPABILITY_REGISTRY.json").read_text(encoding="utf-8"))["standard_roles"]
PEDAGOGIC = {"PREFET_ETUDES", "DIRECTEUR_ETUDES", "DIRECTEUR_DISCIPLINE", "DIRECTION_SECTION", "ENSEIGNANT"}


def test_only_the_pedagogic_roles_hold_the_pedagogy_by_default():
    assert {code for code, r in ROLES.items() if any(c.startswith("pedagogy.") for c in r["capabilities"])} == PEDAGOGIC
    shown = {code for code, r in ROLES.items() if any(n["key"] == "pedagogy" for n in navigation(set(r["capabilities"])))}
    assert shown == PEDAGOGIC


def test_a_school_may_still_open_it_to_somebody_else():
    catalogue = {c["code"]: c for c in json.loads((ROOT / "contracts/CAPABILITY_REGISTRY.json").read_text(encoding="utf-8"))["capabilities"]}
    assert all(c["school_adjustable"] for code, c in catalogue.items() if code.startswith("pedagogy."))


def test_a_section_director_prepares_his_own_section():
    assert {"pedagogy.class_links.manage", "pedagogy.calendar.manage", "pedagogy.attendance.configure"} <= set(ROLES["DIRECTION_SECTION"]["capabilities"])
    assert may_manage("TRIMESTRIEL", {"PRIMAIRE"}) and may_manage("TRIMESTRIEL", {"MATERNELLE"}) and may_manage("SEMESTRIEL", {"SECONDAIRE"})
    assert not may_manage("SEMESTRIEL", {"PRIMAIRE"}) and not may_manage("TRIMESTRIEL", {"SECONDAIRE"})
    assert may_manage("SEMESTRIEL", None) and not may_manage("SEMESTRIEL", set())


def test_the_home_page_asks_for_accounts_only_when_the_pedagogy_is_bought():
    args = dict(school_id="s", has_identity=True, active_years=1, enabled_sections=1, enabled_classes=1, active_fee_types=1, active_tariffs=1,
                internal_notifications_enabled=True, external_sms_enabled=False)
    state = lambda **k: {i.code: i.state for i in compute_readiness(**args, **k).items}.get("PEDAGOGY_LEADER")  # noqa: E731
    assert (state(), state(pedagogy=True), state(pedagogy=True, pedagogy_leaders=1)) == (None, "TO_COMPLETE", "READY")
