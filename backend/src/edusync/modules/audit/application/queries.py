"""Read side of the school's audit journal and of the history of one record."""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from edusync.adapters.postgres_audit_reads import SCOPED_KINDS, PostgresAuditReadDesk
from edusync.shared.application.context import ActorContext
from edusync.shared.application.errors import NotFound, Refused


def journal(desk: PostgresAuditReadDesk, *, school_id: UUID, action: str | None, entity_type: str | None,
            entity_types: list[str] | None, actor_user_id: UUID | None, date_from: datetime | None, date_to: datetime | None,
            limit: int, cursor_at: datetime | None, cursor_id: UUID | None) -> dict:
    """Append-only journal, keyset page on (occurred_at,id), stable at any depth."""
    if (cursor_at is None) != (cursor_id is None):
        raise Refused('Le curseur doit contenir cursor_at et cursor_id', 422)
    where=['e.school_id=:sid'];p={'sid':str(school_id),'lim':limit+1}
    if action:where.append('e.action=:action');p['action']=action
    if entity_type:where.append('e.entity_type=:et');p['et']=entity_type
    # a domain of the journal screen (finances, schooling…) is several entity types at once
    if entity_types:where.append('e.entity_type = ANY(:ets)');p['ets']=list(entity_types)
    if actor_user_id:where.append('e.actor_user_id=:uid');p['uid']=str(actor_user_id)
    if date_from:where.append('e.occurred_at>=:df');p['df']=date_from
    if date_to:where.append('e.occurred_at<=:dt');p['dt']=date_to
    if cursor_at is not None:
        where.append('(e.occurred_at,e.id) < (:cursor_at,:cursor_id)');p['cursor_at']=cursor_at;p['cursor_id']=str(cursor_id)
    rows=desk.events(p, where=where);has_more=len(rows)>limit;items=[dict(r._mapping) for r in rows[:limit]]
    last=items[-1] if has_more and items else None
    return {'items':items,'limit':limit,'has_more':has_more,'next_cursor':({'occurred_at':last['occurred_at'],'id':last['id']} if last else None)}


# Entity history (certification 2026-10-30, reserve of the handoff): audit.entity.history.read alone is NOT a back door to
# the old / new values of any record. (1) Domain: the actor must also read the domain of the entity. (2) Scope: an actor
# whose history right is limited to sections / classes only reaches pupils, families and staff that belong to them;
# every other entity, or one outside the scope, answers 404 (existence is not disclosed).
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


def entity_visible(conn, actor: ActorContext, entity_type: str, entity_id: UUID) -> bool:
    domain = ENTITY_DOMAINS.get(entity_type)
    if domain is None:
        return False
    kind, read_caps = domain
    if not any(cap in actor.permissions for cap in read_caps):
        return False
    scopes = actor.scopes_for('audit.entity.history.read')
    if not scopes or any(t == 'SCHOOL' for t, _ in scopes):   # no scope row = whole school (server-wide doctrine)
        return True
    if kind not in SCOPED_KINDS:
        return False                                   # school-level records are not section data
    secs = sorted({str(v).upper() for t, v in scopes if t == 'SECTION' and v})
    cls = sorted({str(v).upper() for t, v in scopes if t == 'CLASS' and v})
    if not secs and not cls:
        return False
    return PostgresAuditReadDesk(conn).run_entity_visible({'sid': str(actor.school_id), 'eid': str(entity_id), 'secs': secs, 'cls': cls}, kind=kind) is not None



def entity_history(conn, actor: ActorContext, *, entity_type: str, entity_id: UUID) -> list[dict]:
    """404 (existence not disclosed) unless the actor may read this record's domain and scope."""
    if not entity_visible(conn, actor, entity_type, entity_id):
        raise NotFound('Historique introuvable pour cet élément')
    rows=PostgresAuditReadDesk(conn).select_audit_events({'sid':str(actor.school_id),'et':entity_type,'eid':str(entity_id)})
    return [dict(r._mapping) for r in rows]
