"""Recouvrement (owner 2026-12-15): finance.recovery.monthly.read stays the entry of the module; each sub-tab has its own
right. The authorization runs before any database access: the real routes are called through FastAPI with the school actor
replaced (same method as test_gestionnaire_routes_permissions), so this needs no database."""
from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from edusync.bootstrap.dependencies import require_school_actor
from edusync.shared.application.context import ActorContext
from test_gestionnaire_routes_permissions import APP, GEST, ROUTES

ROOT = Path(__file__).resolve().parents[2]
TABS = ["finance.recovery.tab.monthly", "finance.recovery.tab.register", "finance.recovery.tab.summaries",
        "finance.recovery.tab.unpaid", "finance.recovery.tab.followup"]
ASSISTANT = frozenset({"finance.recovery.monthly.read", "finance.recovery.tab.register", "finance.recovery.tab.unpaid"})
YEAR, CLASS = str(uuid4()), str(uuid4())
CALLS = {"class-register": f"/class-register?academic_year_id={YEAR}&class_id={CLASS}&currency=CDF",
         "direction-report": f"/direction-report?academic_year_id={YEAR}&currency=CDF",
         "summary-school": f"/summary/school?academic_year_id={YEAR}&currency=CDF",
         "followup": f"/followup?class_id={CLASS}&currency=CDF",
         "monthly": f"/monthly?academic_year_id={YEAR}&currency=CDF"}
PREFIX = next(p[: -len("/class-register")] for p, r in ROUTES if p.endswith("/recovery/class-register"))


def _status(perms: frozenset[str], key: str) -> tuple[int, str]:
    actor = ActorContext(user_id=uuid4(), school_id=uuid4(), membership_id=uuid4(), permissions=perms)
    APP.dependency_overrides[require_school_actor] = lambda: actor
    try:
        with TestClient(APP, raise_server_exceptions=False) as client:
            r = client.get(PREFIX + CALLS[key])
            return r.status_code, r.text
    finally:
        APP.dependency_overrides.pop(require_school_actor, None)


@pytest.mark.parametrize("key", ["class-register", "direction-report"])
def test_the_assistant_opens_the_tabs_he_was_given(key):
    code, text = _status(ASSISTANT, key)
    assert code != 403, (key, text[:200])          # the permission check passes (the data itself needs the database)


@pytest.mark.parametrize("key,cap", [("summary-school", "finance.recovery.tab.summaries"), ("followup", "finance.recovery.tab.followup"),
                                     ("monthly", "finance.recovery.tab.monthly")])
def test_the_assistant_is_refused_the_tabs_he_was_not_given(key, cap):
    code, text = _status(ASSISTANT, key)
    assert code == 403 and cap in text, (key, code, text[:200])


def test_the_entry_of_the_module_is_still_required():
    code, text = _status(frozenset(TABS), "class-register")
    assert code == 403 and "finance.recovery.monthly.read" in text


@pytest.mark.parametrize("key", list(CALLS))
def test_an_existing_gestionnaire_keeps_every_tab(key):
    assert set(TABS) <= GEST
    code, text = _status(GEST, key)
    assert code != 403, (key, text[:200])


def test_the_migration_gives_the_five_rights_to_every_role_that_had_the_entry():
    sql = (ROOT / "backend/migrations/0145_recovery_tab_capabilities.sql").read_text(encoding="utf-8")
    assert all(f"'{c}'" in sql for c in TABS)
    assert "WHERE rc.capability_code='finance.recovery.monthly.read'" in sql and sql.count("ON CONFLICT DO NOTHING") >= 1
    reg = json.loads((ROOT / "contracts/CAPABILITY_REGISTRY.json").read_text(encoding="utf-8"))
    for code, role in reg["standard_roles"].items():
        if "finance.recovery.monthly.read" in role["capabilities"]:
            assert set(TABS) <= set(role["capabilities"]), code
