"""Rules of the modules of a school (owner decisions, 2026-11-22). Pure: no database, unit-tested.

* V1 modules: every school has them (existing schools by migration 0123, new schools at creation). They are RECORDED,
  not enforced, and cannot be withdrawn from the platform: withdrawing a module nobody checks would only mislead.
* FINANCE (owner, 2026-12-23, « modules à la carte »): one switch for the cash desk, the fees, the recovery and the money
  reports. Off = nobody of the school holds a money right, whatever the role (server side). It is off ONLY after an
  explicit withdrawal: a school in service, without row, or whose subscription expired keeps it.
* PEDAGOGY (catalogue code ACADEMIC): the V2, sold separately. No school has it by default; the platform activates or
  withdraws it school by school. It is the one module the server enforces.
* PARENTS (owner, 2026-12-25): sold separately to a school that already uses EduSync, never given with the others; it shows the
  parents what Finance and Pedagogy hold, so it never counts as the module a school lives on.
"""
from __future__ import annotations

from decimal import Decimal

V1_MODULES: tuple[str, ...] = ("CORE_SCHOOL", "ENROLLMENT", "FINANCE", "RECOVERY", "REPORTS", "PERSONNEL", "DOCUMENTS", "COMMUNICATIONS")
PEDAGOGY = "ACADEMIC"
FINANCE = "FINANCE"
PARENTS = "PARENT_PORTAL"
FINANCE_BUNDLE: tuple[str, ...] = ("FINANCE", "RECOVERY", "REPORTS")      # one switch: they come and go together
# Modules the platform may switch on and off school by school (pedagogy 2026-11-22, finance 2026-12-23).
SWITCHABLE: frozenset[str] = frozenset({PEDAGOGY, FINANCE, PARENTS})
# A school works with at least one of these.
MAIN: frozenset[str] = frozenset({PEDAGOGY, FINANCE})
# Modules whose absence the server refuses.
ENFORCED: frozenset[str] = frozenset({PEDAGOGY, FINANCE, PARENTS})

V1_REASON_AT_CREATION = "Modules V1 inclus à la création de l’école"
NOT_TAKEN_REASON = "Module non choisi à la création de l’école"
NOT_ACTIVE_MESSAGE = {PEDAGOGY: "Module Pédagogie non activé pour cette école. Contactez EduSync pour l’activer.",
                      FINANCE: "Module Finance non activé pour cette école. Contactez EduSync pour l’activer.",
                      PARENTS: "Portail parents non activé pour cette école. Contactez EduSync pour l’activer."}

# Every right that shows, sets or moves money. Without the finance module nobody of the school holds any of them.
FINANCE_RIGHTS_PREFIXES: tuple[str, ...] = (
    "finance.", "students.account.", "contributions.", "documents.receipts.", "personnel.payroll_deduction.", "sync.finance.",
    "migration.finance_history.", "migration.historical.", "settings.fee_types.", "settings.tariffs.", "settings.tariff_groups.",
    "settings.option_tariff_group.", "settings.payment_policy.", "settings.billing_months.", "settings.regulatory_fees.",
    "settings.contributions.", "settings.products.", "settings.benefits.", "enrollments.collect", "enrollments.arrears.",
    "personnel.staff_children.finance")


def is_finance_right(code: str) -> bool:
    return code.startswith(FINANCE_RIGHTS_PREFIXES)


def without_finance(permissions, scopes=None):
    """The rights of a member of a school that does not have the finance module."""
    kept = frozenset(c for c in permissions if not is_finance_right(c))
    return kept if scopes is None else (kept, tuple(s for s in scopes if not is_finance_right(s[0])))


# Enrolling belongs to the cashier because it is paid. Without the finance there is no cashier: the secretariat enrolls
# (owner, 2026-12-23). `families.resolve` finds the household, the first step of every enrollment.
ENROLLER_ROLE = "SECRETARIAT"
ENROLLER_RIGHTS: tuple[str, ...] = ("enrollments.create", "enrollments.reenroll", "families.resolve")


def with_enroller(permissions, scopes, granted):
    """`granted`: (right, scope type, scope value) the secretariat holds here; added to what the member already has."""
    more = frozenset(permissions) | {g[0] for g in granted}
    return more if scopes is None else (more, tuple(scopes) + tuple(g for g in granted if g not in set(scopes)))


def bundle(code: str) -> tuple[str, ...]:
    """The catalogue modules one switch moves together."""
    return FINANCE_BUNDLE if code == FINANCE else (code,)


def modules_at_creation(*, finance: bool, pedagogy: bool, parents: bool = False) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(given, not taken) for a new school: the socle always, then Finance, Pédagogie or both — never neither.
    The parents' portal comes on top when the school buys it: it lives on what the other two hold."""
    if not finance and not pedagogy:
        raise ModuleRuleError("Choisissez au moins un module : Finance, Pédagogie ou les deux.")
    given = tuple(m for m in V1_MODULES if finance or m not in FINANCE_BUNDLE) + ((PEDAGOGY,) if pedagogy else ()) + ((PARENTS,) if parents else ())
    return given, () if finance else FINANCE_BUNDLE


def formula(active) -> str:
    """The name of what the school bought (owner, 2026-12-28), read from its modules: never stored, so never out of step."""
    sold = [name for code, name in ((FINANCE, "Finance"), (PEDAGOGY, "Pédagogie"), (PARENTS, "Portail parents")) if code in active]
    return "Système complet" if len(sold) == 3 else " + ".join(sold) or "Aucune formule"


# One month, in dollars (owner, 2026-12-28): the same prices as the public page and « Créer mon école ».
_MONTHLY: dict[frozenset[str], Decimal] = {
    frozenset({FINANCE}): Decimal(30), frozenset({PEDAGOGY}): Decimal(30), frozenset({FINANCE, PEDAGOGY}): Decimal(50),
    frozenset({FINANCE, PARENTS}): Decimal(45), frozenset({PEDAGOGY, PARENTS}): Decimal(45), frozenset({FINANCE, PEDAGOGY, PARENTS}): Decimal(75)}


def monthly_price(active) -> Decimal | None:
    """None when the school has no formula that is sold."""
    return _MONTHLY.get(SWITCHABLE & frozenset(active))


def reason_at_creation(code: str) -> str:
    return V1_REASON_AT_CREATION if code in V1_MODULES else "Module choisi à la création de l’école"


class ModuleRuleError(ValueError):
    """A module change that the rules refuse (the API answers 409 with this message)."""


def check_activation(code: str, *, known: set[str], active: set[str], dependencies: list[str], school_status: str) -> None:
    if code not in known:
        raise LookupError("Module inconnu")
    if code not in SWITCHABLE:
        raise ModuleRuleError("Ce module fait partie de la V1 : il est déjà inclus pour toutes les écoles.")
    if school_status != "ACTIVE":
        raise ModuleRuleError("École suspendue ou désactivée : réactivez-la avant d’activer un module.")
    if code in active:
        raise ModuleRuleError("Ce module est déjà actif pour cette école.")
    missing = [d for d in dependencies if d not in active]
    if missing:
        raise ModuleRuleError("Modules requis manquants : " + ", ".join(missing))


def check_withdrawal(code: str, *, known: set[str], active: set[str], dependents: dict[str, list[str]]) -> None:
    """dependents: active module → the modules it needs."""
    if code not in known:
        raise LookupError("Module inconnu")
    if code not in SWITCHABLE:
        raise ModuleRuleError("Les modules V1 ne se retirent pas : ils restent inclus pour toutes les écoles.")
    if code not in active:
        raise ModuleRuleError("Ce module n’est pas actif pour cette école.")
    together = bundle(code)
    if code in MAIN and not (MAIN & active) - set(together):
        raise ModuleRuleError("C’est le seul module de cette école : activez l’autre module avant de retirer celui-ci, ou suspendez l’école.")
    blocking = sorted(m for m, needs in dependents.items() if m in active and m not in together and code in needs)
    if blocking:
        raise ModuleRuleError("D’autres modules en dépendent : " + ", ".join(blocking))


def clean_reason(reason: str) -> str:
    value = " ".join((reason or "").split())
    if len(value) < 5:
        raise ModuleRuleError("Indiquez le motif (au moins 5 caractères).")
    return value[:500]
