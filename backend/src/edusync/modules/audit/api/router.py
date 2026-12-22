from __future__ import annotations
from datetime import datetime
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException,Query
from edusync.adapters.postgres_audit_reads import SCOPED_KINDS, PostgresAuditReadDesk
from edusync.bootstrap.dependencies import get_services,require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.shared.application.context import ActorContext

router=APIRouter(tags=['Audit transversal'])


def _actor_names(services:AppServices,school_id,items:list[dict])->list[dict]:
    """WHO acted (journal screen, 2026-10-28). The tenant role reads only its own users row (RLS users_tenant_self), so names
    come from the platform connection — strictly for members of THIS school and only the ids on the page."""
    ids=sorted({str(i['actor_user_id']) for i in items if i.get('actor_user_id')})
    names={}
    if ids:
        with services.platform_db.platform_transaction() as pc:
            names={str(r[0]):r[1] for r in PostgresAuditReadDesk(pc).select_users({'sid':str(school_id),'ids':ids})}
    return [{**i,'actor_name':names.get(str(i.get('actor_user_id')))} for i in items]
def need(a:ActorContext,c:str):
    try:a.require(c)
    except PermissionError as e:raise HTTPException(403,str(e)) from e

@router.get('/events')
def events(action:str|None=None,entity_type:str|None=None,entity_types:list[str]|None=Query(None,max_length=40),actor_user_id:UUID|None=None,date_from:datetime|None=None,date_to:datetime|None=None,limit:int=Query(100,ge=1,le=500),cursor_at:datetime|None=None,cursor_id:UUID|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    """Journal append-only paginé par keyset (occurred_at,id), stable à grande profondeur."""
    need(actor,'audit.school.read')
    if any(x is not None for x in (action,entity_type,entity_types,actor_user_id,date_from,date_to)): need(actor,'audit.school.filter')
    if (cursor_at is None) != (cursor_id is None): raise HTTPException(422,'Le curseur doit contenir cursor_at et cursor_id')
    where=['e.school_id=:sid'];p={'sid':str(actor.school_id),'lim':limit+1}
    if action:where.append('e.action=:action');p['action']=action
    if entity_type:where.append('e.entity_type=:et');p['et']=entity_type
    # a domain of the journal screen (finances, schooling…) is several entity types at once
    if entity_types:where.append('e.entity_type = ANY(:ets)');p['ets']=list(entity_types)
    if actor_user_id:where.append('e.actor_user_id=:uid');p['uid']=str(actor_user_id)
    if date_from:where.append('e.occurred_at>=:df');p['df']=date_from
    if date_to:where.append('e.occurred_at<=:dt');p['dt']=date_to
    if cursor_at is not None:
        where.append('(e.occurred_at,e.id) < (:cursor_at,:cursor_id)');p['cursor_at']=cursor_at;p['cursor_id']=str(cursor_id)
    # actor_name (2026-10-28): the school journal screen shows WHO acted, not a bare identifier.
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
        rows=PostgresAuditReadDesk(c).events(p, where=where);has_more=len(rows)>limit;rows=rows[:limit];items=[dict(r._mapping) for r in rows]
    items=_actor_names(services,actor.school_id,items)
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


def _entity_visible(conn, actor: ActorContext, entity_type: str, entity_id: UUID) -> bool:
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


@router.get('/entities/{entity_type}/{entity_id}')
def entity_history(entity_type:str,entity_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,'audit.entity.history.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
        if not _entity_visible(c, actor, entity_type, entity_id):
            raise HTTPException(404, 'Historique introuvable pour cet élément')
        rows=PostgresAuditReadDesk(c).select_audit_events({'sid':str(actor.school_id),'et':entity_type,'eid':str(entity_id)})
    return {'items':_actor_names(services,actor.school_id,[dict(r._mapping) for r in rows])}
