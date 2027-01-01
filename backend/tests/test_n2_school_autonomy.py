"""N2 — a school administrates its own users (owner decisions 2026-10-14). Live behaviour: certification/n2-20261014/n2_probe.py."""
import ast
from pathlib import Path

from edusync.modules.settings.domain.new_year import SAME, TO_CONFIRM, price_status
from edusync.shared.infrastructure.security import new_temporary_password

_ADAPTERS = ('postgres_access_admin', 'postgres_iam_sessions')

def _adapters() -> str:
    """The SQL moved to adapters (architecture of 20/12/2026): the checks look there too."""
    return "".join((Path(__file__).resolve().parents[1] / "src/edusync/adapters" / f"{n}.py").read_text(encoding="utf-8")
                   for n in _ADAPTERS)


ROOT = Path(__file__).resolve().parents[2]
ACCESS = (ROOT / "backend/src/edusync/modules/access/api/router.py").read_text(encoding="utf-8")
IAM = (ROOT / "backend/src/edusync/modules/iam/api/router.py").read_text(encoding="utf-8")


def _fn(source: str, name: str) -> str:
    body = source[source.index(f"def {name}("):]
    return body[:body.index("\n@router.") if "\n@router." in body else len(body)]


def test_member_routes_exist_and_use_the_owner_approved_capabilities():
    tree = ast.parse(ACCESS)
    paths = {d.args[0].value for n in tree.body if isinstance(n, ast.FunctionDef) for d in n.decorator_list
             if isinstance(d, ast.Call) and d.args and isinstance(d.args[0], ast.Constant)}
    for path in ("/members", "/members/{membership_id}", "/members/{membership_id}/deactivate", "/members/{membership_id}/activate",
                 "/members/{membership_id}/credentials-reset"):
        assert path in paths, path
    assert '_need(actor, "access.users.create")' in _fn(ACCESS, "create_member")
    assert '_need(actor, "access.users.update")' in _fn(ACCESS, "update_member")
    assert '_need(actor, "access.users.activate")' in _fn(ACCESS, "_set_member_active")
    assert '_need(actor, "access.users.credentials.reset")' in _fn(ACCESS, "reset_member_credentials")


def test_temporary_password_shown_once_never_stored_nor_replayed():
    create = _fn(ACCESS, "create_member")
    assert 'issued["temporary_password"] = temporary' in create and "return 201, out" in create
    assert '"temporary_password": temporary' not in create.split("issued[")[0]  # not in the registered response
    reset = _fn(ACCESS, "reset_member_credentials")
    assert "_idempotent" not in reset  # a lost response is answered by a new reset, never by an old password
    assert "must_change_password=true" in (reset + _adapters()) and "must_change_password,password_set_by" in (create + _adapters())


def test_shared_accounts_are_never_reset_nor_renamed_by_a_school():
    assert "def _account_shared(" in ACCESS
    for fn in ("update_member", "reset_member_credentials"):
        assert "_account_shared(conn, m[\"user_id\"], actor.school_id)" in _fn(ACCESS, fn), fn


def test_targets_are_scoped_to_the_school_never_self_never_more_governance():
    target = _fn(ACCESS, "_target")
    assert "m.school_id=:s" in (target + _adapters()) and "str(actor.membership_id)" in target and "_governance(_member_caps(" in target


def test_anti_escalation_on_governance_capabilities():
    assert 'GOVERNANCE_PREFIX = "access."' in ACCESS
    for fn in ("create_role", "update_role", "assign", "create_member"):
        assert "_assert_can_delegate(actor," in _fn(ACCESS, fn), fn


def test_deactivation_keeps_an_access_manager_and_ends_sessions_of_this_school():
    body = _fn(ACCESS, "_set_member_active")
    assert "_assert_managers_remain(conn, actor.school_id)" in body and "_revoke_member_sessions(" in body and "version=version+1" in (body + _adapters())


def test_first_sign_in_replaces_the_temporary_password_before_any_session():
    login = IAM[IAM.index("def login("):]
    assert login.index("must_change_password") < login.index('if body.scope == "AUTO"')
    first = _fn(IAM, "first_password_change")
    assert 'load_challenge(body.change_token, "PASSWORD")' in first
    assert "must_change_password=false" in (first + _adapters()) and "verify_password(body.new_password, user.password_hash)" in first
    assert "_issue_" not in first  # no session here: the client signs in again
    sql = (ROOT / "backend/migrations/0058_school_user_management.sql").read_text(encoding="utf-8")
    assert "must_change_password boolean NOT NULL DEFAULT false" in sql and "'PASSWORD'" in sql


def test_temporary_password_shape():
    pw = new_temporary_password()
    assert len(pw) == 14 and pw.count("-") == 2 and not any(c in pw for c in "0O1lI")
    assert len({new_temporary_password() for _ in range(50)}) == 50


def test_frontend_offers_member_management_and_first_sign_in_screen():
    access = (ROOT / "frontend/src/access.tsx").read_text(encoding="utf-8")
    for marker in ("AddMemberDialog", "MemberSheet", "SecretDialog", "credentials-reset", "Ajouter un membre", "Compte partagé"):
        assert marker in access, marker
    login = (ROOT / "frontend/src/login.tsx").read_text(encoding="utf-8")
    assert "PasswordChangeScreen" in login and "isPasswordChangeStep(r)" in login


def test_settings_centre_confirms_year_transitions_and_uploads_a_verified_logo():
    app = (ROOT / "frontend/src/App.tsx").read_text(encoding="utf-8") + (ROOT / "frontend/src/settings_page.tsx").read_text(encoding="utf-8")
    years = app[app.index("function Years("):app.index("function IdentitySettings(")]  # Fees moved to settings_fees.tsx (2026-11-08)
    assert "await confirmAction(confirmText[action](y))" in years and "Préparer une nouvelle année" in years
    assert "URL du logo" not in app and "<LogoField token={token}" in app and "uploadSchoolLogo(token,f)" in app
    structure = (ROOT / "frontend/src/settings_structure.tsx").read_text(encoding="utf-8")  # Structure moved there (2026-11-06)
    assert "import {Structure} from './settings_structure'" in app and "import {Fees} from './settings_fees'" in app
    assert "async function changeStatus(c: SchoolClass" in structure and "await confirmAction(ask)" in structure  # state changes are confirmed
    assert "PageTrail parents={shown==='overview'" in app and "edusyncSettingsDetail" in app  # 2026-10-24: back = breadcrumb  # phone: list of sections → section screen


def test_amounts_are_formatted_from_strings_never_through_floats():
    fmt = (ROOT / "frontend/src/platform/format.ts").read_text(encoding="utf-8")
    body = fmt[fmt.index("export function formatMoney("):fmt.index("export function formatDate(")]
    assert "Number(" not in body and "parseFloat" not in body
    app = (ROOT / "frontend/src/App.tsx").read_text(encoding="utf-8") + (ROOT / "frontend/src/settings_page.tsx").read_text(encoding="utf-8")
    tariffs = (ROOT / "frontend/src/settings_tariffs.tsx").read_text(encoding="utf-8")
    products = (ROOT / "frontend/src/settings_products.tsx").read_text(encoding="utf-8")   # articles moved there (2026-10-24)
    assert "formatMoney(t.amount, t.currency)" in tariffs and "formatMoney(p.unit_price, p.currency)" in products
    assert "lineValue(p.unit_price" in products and "Number(p.unit_price)" not in products        # stock value in exact cents


def test_sidebar_collapse_is_an_icon_button_with_rail_overlay_and_pin():
    shell = (ROOT / "frontend/src/platform/shell.tsx").read_text(encoding="utf-8")
    assert '<span className="es-nav-label">Réduire le menu</span>' not in shell  # no full-width "Réduire le menu" line
    assert "aria-label={collapseLabel}" in shell and "'Épingler le menu'" in shell
    assert "(hover:hover) and (pointer:fine)" in shell and "schedulePeek(true, 280)" in shell  # mouse only, after a delay
    assert ":focus-visible" in shell and "e.key === 'Escape' && peek" in shell  # keyboard opens it, Esc closes it
    assert "if (mq.matches) { setDrawer(false); setMe(false); }" in shell  # the phone menu and « Moi » close when the layout becomes desktop


def test_enrollment_rules_screen_matches_what_the_schooling_module_enforces():
    app = (ROOT / "frontend/src/App.tsx").read_text(encoding="utf-8") + (ROOT / "frontend/src/settings_page.tsx").read_text(encoding="utf-8")
    uc = (ROOT / "backend/src/edusync/modules/schooling/domain/enrollment_batch.py").read_text(encoding="utf-8")
    for field in ("birth_date", "birth_place", "nationality", "address", "previous_school"):
        assert f"'{field}'" in app and f'"{field}"' in uc, field  # only fields the server accepts as extra requirements
    assert "guardian_required_at_enrollment:guardian" in app and "guardian_phone_required:phone" in app
    assert "can('settings.enrollment_policy.manage')" in app and "expected_version:policy?.version??null" in app


def test_readiness_is_a_guided_path_to_the_sections_that_settle_each_item():
    app = (ROOT / "frontend/src/App.tsx").read_text(encoding="utf-8") + (ROOT / "frontend/src/settings_page.tsx").read_text(encoding="utf-8")
    assert "const READINESS_TARGET:Record<string,TabKey>={IDENTITY:'identity',ACADEMIC_YEAR:'years',STRUCTURE:'structure',FEE_TYPES:'fees',TARIFFS:'tariffs'," \
        "LATE_ARRIVALS:'tariffs',ENROLLMENT_POLICY:'enrollment',PAYMENT_POLICY:'payment'}" in app
    assert "Prochaine étape" in app and "onOpen(READINESS_TARGET[next.code])" in app


def test_section_options_are_managed_without_deletion():
    app = (ROOT / "frontend/src/App.tsx").read_text(encoding="utf-8") + (ROOT / "frontend/src/settings_page.tsx").read_text(encoding="utf-8")
    api = (ROOT / "frontend/src/api.ts").read_text(encoding="utf-8")
    assert "export async function putOption(" in api and "settings/options/${encodeURIComponent(input.code)}" in api
    structure = (ROOT / "frontend/src/settings_structure.tsx").read_text(encoding="utf-8")  # Structure moved there (2026-11-06)
    wizards = (ROOT / "frontend/src/settings_wizards.tsx").read_text(encoding="utf-8")
    assert "canManage={can('settings.options.manage')}" in structure and "expected_version:o.version" in wizards
    assert "enabled:!o.enabled" in wizards and "option_id:p.option?.id??null" in wizards  # closed, never deleted
    assert "deleteOption" not in api and "deleteOption" not in wizards


def test_first_school_admin_created_by_the_platform_must_choose_his_password():
    uc = (ROOT / "backend/src/edusync/modules/platform/application/use_cases.py").read_text(encoding="utf-8")
    body = uc[uc.index("class BootstrapSchoolAdmin:"):]
    new_user = body[body.index("else:"):body.index("membership = self.memberships.get_for_user_school")]
    assert 'self.users.require_password_change(user.id, set_by="PLATFORM")' in new_user  # only a NEW account
    assert "require_password_change" not in body[:body.index("else:")]  # an attached existing account keeps its password
    repo = (ROOT / "backend/src/edusync/adapters/postgres_repositories.py").read_text(encoding="utf-8")
    assert "UPDATE users SET must_change_password=true,password_set_by=:by" in repo


def test_class_states_copy_the_desktop_golden_master():
    sql = (ROOT / "backend/migrations/0059_class_status_desktop_parity.sql").read_text(encoding="utf-8")
    assert "CHECK (status IN ('ACTIVE', 'INACTIVE', 'ARCHIVED'))" in sql and "CHECK (enabled = (status = 'ACTIVE'))" in sql
    repo = (ROOT / "backend/src/edusync/adapters/postgres_settings.py").read_text(encoding="utf-8")
    start = repo.index("def set_class_status(")
    st = repo[start:repo.index("\n    def ", start + 10)]
    assert "Une classe contenant des inscriptions actives ne peut pas être archivée" in st and "status='VALIDATED'" in st
    assert "Une classe archivée ne change plus de statut" in st
    assert "if cls['year_status'] in ('CLOSED','ARCHIVED')" in repo  # Desktop _ensure_configuration_year_editable
    eff = (ROOT / "backend/src/edusync/adapters/postgres_effectifs.py").read_text(encoding="utf-8")
    assert "sc.status<>'ARCHIVED'" in eff and "AND sc.enabled AND" not in eff  # a paused class never leaves the headcounts
    sch = (ROOT / "backend/src/edusync/adapters/postgres_schooling.py").read_text(encoding="utf-8")
    assert "Classe cible inactive ou hors année active" in sch  # not a normal class-change destination


def test_class_state_and_rename_use_separate_capabilities():
    router = (ROOT / "backend/src/edusync/modules/settings/api/router.py").read_text(encoding="utf-8")
    upd = router[router.index("def update_class("):router.index("def change_class_status(")]
    assert "_need(actor,'settings.classes.rename')" in upd and "settings.classes.activate" not in upd
    assert "pas par un renommage" in upd  # a direct API call with enabled cannot reopen a class
    chg = router[router.index("def change_class_status("):]
    assert "_need(actor,'settings.classes.activate')" in chg.split("\n@router.")[0] and "SCHOOL_CLASS_STATUS_CHANGED" in chg


def test_tariff_rules_copy_the_desktop_resolution():
    repo = (ROOT / "backend/src/edusync/adapters/postgres_settings.py").read_text(encoding="utf-8")
    assert 'TARIFF_PRIORITY = {"CLASS": 600, "ACADEMIC_CLASS": 500, "OPTION_GROUP": 350, "SECTION": 200, "SCHOOL": 100}' in repo
    assert 'TARIFF_GROUPS = {"GENERAL": "Humanités générales", "TECHNICAL": "Humanités techniques", "OTHER": "Autre groupe"}' in repo
    assert "Un tarif actif doit avoir un montant" in repo and "La date d'effet doit appartenir à l'année scolaire" in repo
    # copied year: amounts to confirm, unless the school itself answers « the same prices » (owner, 2026-12-28)
    assert price_status("ACTIVE", TO_CONFIRM) == "PENDING_OFFICIAL" and price_status("ACTIVE", SAME) == "ACTIVE"
    assert price_status("PENDING_OFFICIAL", SAME) == "PENDING_OFFICIAL"
    sql = (ROOT / "backend/migrations/0060_tariff_rules_desktop_parity.sql").read_text(encoding="utf-8")
    assert "DROP INDEX IF EXISTS uq_tariffs_active_exact_scope" in sql and "uq_tariffs_rule" in sql
    router = (ROOT / "backend/src/edusync/modules/settings/api/router.py").read_text(encoding="utf-8")
    put = router[router.index("def put_tariff_rule("):router.index("def resolve_tariff(")]
    assert "_need(actor,'settings.tariffs.manage')" in put and "_need(actor,'settings.tariff_groups.manage')" in put
    assert "_need(actor,'settings.billing_months.manage')" in router and "_need(actor,'settings.option_tariff_group.manage')" in router


def test_fee_schedules_and_due_charges_copy_the_desktop():
    repo = (ROOT / "backend/src/edusync/adapters/postgres_fee_schedules.py").read_text(encoding="utf-8")
    assert 'TERMS = (("T1", "1re tranche", 9), ("T2", "2e tranche", 1), ("T3", "3e tranche", 4))' in repo
    assert 'if rule["status"] != "ACTIVE" or rule["amount"] is None:' in repo and 'out["pending_skipped"] += 1' in repo
    assert "cette échéance contient déjà un paiement" in repo and "Impossible de réduire ce barème sous le montant déjà payé" in repo
    assert 'if fee["periodicity"] == "OPTIONAL":' in repo  # Web-only optional fees are never generated automatically
    sql = (ROOT / "backend/migrations/0061_fee_schedules_charge_generation.sql").read_text(encoding="utf-8")
    assert "uq_finance_charges_schedule" in sql and "GRANT UPDATE (label, currency, net_amount" in sql and "paid_amount" not in sql.split("GRANT UPDATE")[1]
    sch = (ROOT / "backend/src/edusync/adapters/postgres_schooling.py").read_text(encoding="utf-8")
    # 2026-12-25: the policy is decided (owner) — from the month of the change, the price of the new class; the Desktop block is gone.
    assert "La politique de transfert financier" not in sch and "follow_fees(" in sch
    router = (ROOT / "backend/src/edusync/modules/settings/api/router.py").read_text(encoding="utf-8")
    assert "_need(actor,'settings.tariffs.apply')" in router


def test_benefit_policies_copy_the_desktop():
    uc = (ROOT / "backend/src/edusync/modules/schooling/domain/enrollment_batch.py").read_text(encoding="utf-8")
    for message in ("Un même élève ne peut pas cumuler deux réductions financières sans politique explicite",
                    "La politique Famille nombreuse n'est pas activée", "La politique Enfants du personnel n'est pas activée",
                    "Cette famille ne peut avoir que", "Cet agent ne peut avoir que"):
        assert message in uc, message
    from edusync.modules.schooling.domain.benefits import policy_percent
    assert policy_percent({"free_beneficiaries": 1}) == 100 and ">= 5" not in uc  # free = 100 %; no hard-coded threshold any more
    fees = (ROOT / "backend/src/edusync/adapters/postgres_fee_schedules.py").read_text(encoding="utf-8")
    # Settings parity pass 2 (2026-10-24): same exact-or-prefix rule, for every fee the benefit covers.
    assert 'same_fee(c, fee_code) for c in codes' in fees  # 2026-10-25: shared tuition-aware matcher (fee_codes.py) and "ORDER BY kind LIMIT 1" in fees
    router = (ROOT / "backend/src/edusync/modules/settings/api/router.py").read_text(encoding="utf-8")
    assert "_need(actor,'settings.benefits.manage')" in router
    wizard = (ROOT / "frontend/src/schooling.tsx").read_text(encoding="utf-8")
    assert "large_family_beneficiary" in wizard and "staff_beneficiary" in wizard and "enrollmentBenefits(token,family?.id)" in wizard


def test_admission_conditions_copy_the_desktop():
    fees = (ROOT / "backend/src/edusync/adapters/postgres_fee_schedules.py").read_text(encoding="utf-8")
    assert 'LEGACY_BUNDLE = (("INSCRIPTION", None), ("SCOLARITE", "06"))' in fees
    assert "a.required AND a.payment_timing='AT_ENROLLMENT'" in fees and 'is_tuition_code(code) and month' in fees  # SCOLARITE or Web MINERVAL (fee_codes.py)
    checkout = (ROOT / "backend/src/edusync/modules/finance_checkout/domain/payment.py").read_text(encoding="utf-8")
    assert "Les obligations exigées à l'inscription doivent être soldées avant les autres frais" in checkout
    router = (ROOT / "backend/src/edusync/modules/settings/api/router.py").read_text(encoding="utf-8")
    for cap in ("settings.enrollment_policy.manage", "settings.enrollment_policy.activate", "settings.enrollment_policy.review"):
        assert f"_need(actor,'{cap}')" in router, cap


def test_cash_desk_rules_copy_the_desktop():
    checkout = (ROOT / "backend/src/edusync/modules/finance_checkout/domain/payment.py").read_text(encoding="utf-8")
    for message in ("Les paiements partiels ne sont pas autorisés par la politique de l'école", "L'acompte minimum autorisé est de",
                    "Le paiement d'un mois futur est désactivé par la politique de l'école",
                    "Ce mode de paiement n'est pas autorisé par la configuration de l'école"):
        assert message in checkout, message
    assert "payment_mode,payment_reference" in (ROOT / "backend/src/edusync/adapters/postgres_payment_ledger.py").read_text(encoding="utf-8")
    repo = (ROOT / "backend/src/edusync/adapters/postgres_settings.py").read_text(encoding="utf-8")
    assert "Au moins un mode de paiement doit être autorisé" in repo
    router = (ROOT / "backend/src/edusync/modules/settings/api/router.py").read_text(encoding="utf-8")
    assert "_need(actor,'settings.payment_policy.manage')" in router


def test_receipt_settings_copy_the_desktop():
    checkout = (ROOT / "backend/src/edusync/adapters/postgres_finance_checkout.py").read_text(encoding="utf-8")
    assert 'return f"{prefix}-{year}-{int(n):06d}"' in checkout and "INSERT INTO finance_receipt_sequences" in checkout
    assert 'receipt=f"REC-{' not in checkout and 'receipt=f"VTE-{' not in checkout  # one sequence for every cash entry
    receipts = (ROOT / "backend/src/edusync/adapters/documents/receipts.py").read_text(encoding="utf-8")
    from edusync.adapters.documents.receipts import _size
    from reportlab.lib.units import mm
    assert abs(_size("80MM", 1)[0] - 72 * mm) < 0.01 and abs(_size("58MM", 1)[0] - 58 * mm) < 0.01
    assert "Copie {copy_index}/{copies}" in receipts
    sql = (ROOT / "backend/migrations/0065_receipt_settings_desktop_parity.sql").read_text(encoding="utf-8")
    assert "receipt_copies BETWEEN 1 AND 5" in sql and "'58MM'" in sql


def test_anticipation_plans_copy_the_desktop():
    # Parity lot L6 (owner decision 2026-10-14): Plan anticipé ≠ Fonds anticipé. Live: certification/n2-20261014/anticipation_probe.py.
    from decimal import Decimal
    from edusync.adapters.postgres_anticipation import split_equal, month_list
    # owner 2026-12-07: the rounding remainder goes on the LAST part; whole francs stay whole (Desktop put it first)
    assert split_equal(Decimal("100.00"), 3) == [Decimal("33.00"), Decimal("33.00"), Decimal("34.00")]
    assert split_equal(Decimal("55000"), 3) == [Decimal("18333.00"), Decimal("18333.00"), Decimal("18334.00")]
    assert split_equal(Decimal("100.50"), 3) == [Decimal("33.50"), Decimal("33.50"), Decimal("33.50")]
    assert split_equal(Decimal("100.01"), 3) == [Decimal("33.33"), Decimal("33.33"), Decimal("33.35")]
    assert sum(split_equal(Decimal("10.01"), 4)) == Decimal("10.01")
    assert month_list(["9", "10", "10"]) == ["09", "10"]
    repo = (ROOT / "backend/src/edusync/adapters/postgres_anticipation.py").read_text(encoding="utf-8")
    for message in ("Un mois cible ne peut pas être aussi un mois de contribution dans le même plan", "Un plan anticipé doit porter sur un frais mensuel",
                    "Désactivez-le et créez une nouvelle version", "CDF et USD restent séparés : aucune conversion implicite",
                    "aucun autre mois ne peut être alimenté", "Adhésion automatique : plan obligatoire",
                    "Ce mois ne fait pas partie de la période de contribution du plan"):
        assert message in repo, message
    assert "INSERT INTO anticipation_payment_links" in repo and "finance_advance_allocations" not in repo  # no provision
    collect = (ROOT / "backend/src/edusync/modules/finance_checkout/application/collect_payment.py").read_text(encoding="utf-8")
    assert collect.index("if command.use_anticipation:") < collect.index("self.ledger.open_session()")  # old path refused first
    router = (ROOT / "backend/src/edusync/modules/finance_checkout/api/router.py").read_text(encoding="utf-8")
    for cap in ("finance.anticipation_plans.read", "finance.anticipation_membership.set", "finance.anticipation.collect"):
        assert f"need(actor,'{cap}')" in router, cap
    settings = (ROOT / "backend/src/edusync/modules/settings/api/router.py").read_text(encoding="utf-8")
    assert "_need(actor,'finance.anticipation_plans.manage')" in settings
    ui = (ROOT / "frontend/src/settings_anticipation.tsx").read_text(encoding="utf-8")
    assert "c’est différent d’une avance libre (fonds anticipé)" in ui and "créez une nouvelle version" in ui


def test_n3a_admin_school_holds_plan_management_only():
    # N3-A / G-PLAN-1: ADMIN_SYSTEME_ECOLE gets plan management; no other standard role is widened.
    sql = (ROOT / "backend/migrations/0067_admin_school_anticipation_plans.sql").read_text(encoding="utf-8")
    assert "('ADMIN_SYSTEME_ECOLE','finance.anticipation_plans.manage')" in sql
    granted = {line.split("'")[1] for line in sql.splitlines() if line.strip().startswith("('")}
    assert granted == {"ADMIN_SYSTEME_ECOLE"}
    prov = (ROOT / "backend/scripts/provision_database.py").read_text(encoding="utf-8")
    assert "0067_admin_school_anticipation_plans.sql" in prov


def test_n3a_role_governance_follows_owner_decision():
    # G-ROLE-1 (owner decision 2026-10-15): no 1:1 Desktop → Web role mapping; GESTIONNAIRE = superior financial authority.
    import json
    fin = json.loads((ROOT / "contracts/POINT3B_ROLE_DECISIONS_FINAL.json").read_text(encoding="utf-8"))
    caps = {r["code"]: set(r["final_capabilities"]) for r in fin["roles"]}
    # Amendment 2026-10-27: closing / reopening the school cash day is no longer a Gestionnaire right (registry, migration 0096).
    for cap in ("finance.payments.reverse.supervisor", "finance.advance_funds.refund",
                "finance.decisions.create", "finance.decisions.cancel", "finance.responsibility.set", "personnel.staff_children.finance_mode",
                "personnel.payroll_deduction.confirm", "personnel.payroll_deduction.cancel"):
        assert cap in caps["GESTIONNAIRE"], cap
        assert cap not in caps["ADMIN_SYSTEME_ECOLE"], cap
    assert "finance.cash.expense.create" in caps["CAISSIER"] and "finance.payments.reverse" in caps["CAISSIER"]
    assert "finance.advance_funds.refund" not in caps["CAISSIER"] and "finance.payments.reverse.supervisor" not in caps["CAISSIER"]
    sql = (ROOT / "backend/migrations/0068_n3a_role_governance.sql").read_text(encoding="utf-8")
    for untouched in ("PROMOTEUR", "RESPONSABLE_FINANCE", "PREFET_ETUDES", "DIRECTION_SECTION", "ADMIN_SYSTEME_ECOLE"):
        assert f"('{untouched}'," not in sql, untouched
