"""Who may read the history (old and new values) of one record. Pure rules.

`audit.entity.history.read` alone is NOT a back door to the values of any record (certification 2026-10-30):
(1) the actor must also read the domain of the entity; (2) an actor whose history right is limited to sections or classes
only reaches pupils, families and staff that belong to them. Everything else answers « not found » (existence is not disclosed)."""
from __future__ import annotations

from collections.abc import Collection, Iterable
from dataclasses import dataclass

_FINANCE = ('finance.cash.read','finance.cash.other.read','finance.recovery.monthly.read','finance.reports.history.read','finance.decisions.read','finance.receipts.read')
_SETTINGS = ('settings.structure.read','settings.academic_year.read','settings.school_identity.read')
ENTITY_DOMAINS = {
    'Student': ('student', ('students.read',)), 'Family': ('family', ('families.read',)),
    'Staff': ('staff', ('personnel.read',)), 'StaffMember': ('staff', ('personnel.read',)), 'StaffAssignment': ('assignment', ('personnel.read',)),
    'inventory_item': ('school', ('inventory.stock.read',)), 'InventoryAsset': ('school', ('inventory.assets.read',)),
    'material_contribution': ('school', ('contributions.register.read',)), 'ContributionType': ('school', ('contributions.read','settings.contributions.read')),
    **{t: ('school', _FINANCE) for t in ('FinancePayment','FinanceReceipt','CashExpense','CashDay','AdvanceFund','FinancialDecision','ChargeResponsibility',
                                          'GeneratedReport','financial_history_import_batch','AnticipationPlan','AnticipationMembership','StaffNoncashSettlement')},
    **{t: ('school', ('settings.tariffs.read','settings.fee_types.read') + _FINANCE) for t in ('Tariff','FeeType','SchoolPaymentPolicy','SchoolBillingPolicy')},
    **{t: ('school', _SETTINGS) for t in ('School','SchoolBranding','SchoolClass','SchoolSection','SchoolOption','AcademicYear','SchoolPolicy','SchoolPrintSettings','AdmissionCondition','BenefitPolicy')},
    **{t: ('school', ('access.users.read','access.roles.manage')) for t in ('school_membership','SchoolMembership','Membership','rbac_role','rbac_assignment','rbac_change_request')},
    'SchoolProduct': ('school', ('settings.products.read','finance.products.read','inventory.stock.read')),
    **{t: ('school', ('communications.read','communications.history.read')) for t in ('CommunicationMessage','CommunicationTemplate','CommunicationSettings','CommunicationDelivery','SchoolSmsWallet')},
    'StaffFunction': ('school', ('personnel.functions.read',)), 'StaffAccessLink': ('school', ('personnel.access_link.read',)),
    **{t: ('school', ('personnel.staff_children.read',)) for t in ('StaffStudentLink','StaffStudentFinancePreference')},
    'student_import_batch': ('school', ('migration.students.analyze',)), 'staff_import_batch': ('school', ('migration.staff.analyze',)),
    # User / UserSecurity / platform / probe / retention entries are personal or platform security records: never here.
}
SECTION_KINDS = frozenset({'student', 'family', 'staff', 'assignment'})     # what a section or a class can own


@dataclass(frozen=True, slots=True)
class Reach:
    """What the actor may reach: the whole school, or only what belongs to these sections and classes."""
    kind: str
    sections: tuple[str, ...] = ()
    classes: tuple[str, ...] = ()

    @property
    def whole_school(self) -> bool:
        return not self.sections and not self.classes


def reach(entity_type: str, permissions: Collection[str], scopes: Iterable[tuple[str, str | None]]) -> Reach | None:
    """None = this record's history is not for this person."""
    known = ENTITY_DOMAINS.get(entity_type)
    if known is None or not any(right in permissions for right in known[1]):
        return None
    kind, scopes = known[0], list(scopes)
    if not scopes or any(t == 'SCHOOL' for t, _ in scopes):   # no scope row = whole school (server-wide doctrine)
        return Reach(kind)
    values = lambda wanted: tuple(sorted({str(v).upper() for t, v in scopes if t == wanted and v}))
    sections, classes = values('SECTION'), values('CLASS')
    if kind not in SECTION_KINDS or not (sections or classes):    # school-level records are not section data
        return None
    return Reach(kind, sections, classes)
