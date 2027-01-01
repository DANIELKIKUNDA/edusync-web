"""Recovery: HTTP only. Rules in domain/, reads and the letter in application/, SQL in the adapters.

Existing VF-01 export rights are deliberately reused; no fictitious global export permission is introduced."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date
from io import BytesIO
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from edusync.adapters.postgres_digest_delivery import PostgresLetterPost, digest_query
from edusync.adapters.postgres_finance_recovery import PostgresFinanceRecoveryRepository
from edusync.adapters.postgres_recovery_cash import PostgresCashMovements
from edusync.bootstrap.dependencies import get_services, require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.adapters.document_archive import archive_generated_tx
from edusync.adapters.documents.recovery_digest import digest_pdf
from edusync.modules.finance_recovery.application.digest_send import SendDigestHandler
from edusync.adapters.documents.direction_report import direction_report_pdf
from edusync.adapters.documents.recovery import (class_register_bundle_pdf, class_register_bundle_xlsx, class_register_pdf, class_register_xlsx,
                                                                    followup_pdf, followup_xlsx, monthly_pdf, monthly_xlsx, summary_pdf, summary_xlsx)
from edusync.modules.finance_recovery.application.queries import RecoveryQueries
from edusync.modules.finance_recovery.domain import digest as letters
from edusync.modules.finance_recovery.domain.followup import offline_pack
from edusync.modules.finance_recovery.domain.refusals import NotFound, OutOfScope
from edusync.shared.application.context import ActorContext
from edusync.shared.infrastructure.school_time import school_now

router=APIRouter(tags=['Recouvrement'])
MEDIA={'pdf':'application/pdf','xlsx':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'}
READ='finance.recovery.monthly.read'


def need(a,c):
    try:a.require(c)
    except PermissionError as e:raise HTTPException(403,str(e)) from e


@contextmanager
def _refusals():
    try:yield
    except NotFound as e:raise HTTPException(404,str(e)) from e
    except OutOfScope as e:raise HTTPException(403,str(e)) from e
    except ValueError as e:raise HTTPException(409,str(e)) from e


@contextmanager
def _conn(services,actor):
    with _refusals(),services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:yield conn


@contextmanager
def _recovery(services,actor):
    with _conn(services,actor) as conn:
        yield RecoveryQueries(PostgresFinanceRecoveryRepository(conn),actor.school_id,scopes=actor.scopes_for('finance.recovery.monthly.read'))


def _printed(school):
    """Letterhead text kept with the screen (owner, 09/12/2026): offline, the device draws the same PDF header. No storage key."""
    return {k:(school or {}).get(k) for k in ('name','address','city','province','phone','email','motto')}


def _year(y):return {'id':str(y['id']),'label':y['label']}


def _file(services,actor,data,fmt,*,code,title,name,shown=None,year_id=None,right=READ):
    """Kept in Documents, then shown (PDF) or downloaded (Excel)."""
    archive_generated_tx(services,actor,data=data,fmt=fmt.upper(),required_capability=right,document_code=code,title=title,file_name=f'{name}.{fmt}',academic_year_id=year_id)
    return StreamingResponse(BytesIO(data),media_type=MEDIA[fmt],headers={'Content-Disposition':f'{"inline" if fmt=="pdf" else "attachment"}; filename="{shown or name}.{fmt}"'})


# ------------------------------------------------------------------ suivi mensuel
@router.get('/monthly')
def monthly(year_id:UUID|None=None,currency:str=Query('CDF',pattern='^(CDF|USD)$'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,READ);need(actor,'finance.recovery.tab.monthly')
    with _recovery(services,actor) as q:y,s,rows,total=q.monthly(year_id,currency)
    return {'academic_year':{k:str(v) for k,v in y.items()},'currency':currency,'items':rows,'total':total,'school':_printed(s)}


def _monthly_file(fmt,draw,year_id,currency,actor,services):
    need(actor,READ);need(actor,'finance.recovery.tab.monthly');need(actor,'finance.views.vf01.export')
    with _recovery(services,actor) as q:y,s,rows,total=q.monthly(year_id,currency)
    data=draw(school=s,year_label=y['label'],currency=currency,rows=rows,total=total)
    return _file(services,actor,data,fmt,code=f'finance.recovery.monthly.{currency}',title=f'Suivi mensuel du recouvrement ({"FC" if currency=="CDF" else currency})',
                 name=f'suivi_mensuel_recouvrement_{currency}',shown='suivi_mensuel_recouvrement',year_id=y['id'])


@router.get('/monthly.pdf')
def pdf(year_id:UUID|None=None,currency:str=Query('CDF',pattern='^(CDF|USD)$'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    return _monthly_file('pdf',monthly_pdf,year_id,currency,actor,services)


@router.get('/monthly.xlsx')
def xlsx(year_id:UUID|None=None,currency:str=Query('CDF',pattern='^(CDF|USD)$'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    return _monthly_file('xlsx',monthly_xlsx,year_id,currency,actor,services)


# ------------------------------------------------------------------ registre des classes
@router.get('/classes')
def recovery_classes(year_id:UUID|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,READ)
    with _recovery(services,actor) as q:y,items=q.classes(year_id)
    return {'academic_year':_year(y),'items':items}


@router.get('/class-register')
def class_register(class_id:UUID,year_id:UUID|None=None,currency:str=Query('CDF',pattern='^(CDF|USD)$'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,READ);need(actor,'finance.recovery.tab.register')
    with _recovery(services,actor) as q:y,s,d=q.class_register(year_id,class_id,currency)
    return {'academic_year':_year(y),**d,'school':_printed(s)}


def _register_file(fmt,draw,class_id,year_id,currency,actor,services):
    need(actor,READ);need(actor,'finance.recovery.tab.register');need(actor,'finance.views.vf01.export')
    with _recovery(services,actor) as q:y,s,d=q.class_register(year_id,class_id,currency)
    return _file(services,actor,draw(school=s,year_label=y['label'],data=d),fmt,code=f'finance.recovery.class_register.{class_id}.{currency}',
                 title=f'Registre de classe ({currency})',name=f'registre_classe_{currency}',shown='registre_classe',year_id=y['id'])


@router.get('/class-register.pdf')
def class_register_pdf_route(class_id:UUID,year_id:UUID|None=None,currency:str=Query('CDF',pattern='^(CDF|USD)$'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    return _register_file('pdf',class_register_pdf,class_id,year_id,currency,actor,services)


@router.get('/class-register.xlsx')
def class_register_xlsx_route(class_id:UUID,year_id:UUID|None=None,currency:str=Query('CDF',pattern='^(CDF|USD)$'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    return _register_file('xlsx',class_register_xlsx,class_id,year_id,currency,actor,services)


@router.get('/class-register-bundle.{fmt}')
def class_register_bundle(fmt:str,scope:str=Query('section',pattern='^(section|school)$'),section_id:UUID|None=None,year_id:UUID|None=None,currency:str=Query('CDF',pattern='^(CDF|USD)$'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,READ);need(actor,'finance.recovery.tab.register');need(actor,'finance.views.vf01.export')
    if fmt not in MEDIA:raise HTTPException(404,'Format inconnu')
    if scope=='section' and section_id is None:raise HTTPException(422,'Choisissez une section')
    with _recovery(services,actor) as q:y,school,registers=q.class_registers(year_id,section_id if scope=='section' else None,currency)
    data=(class_register_bundle_pdf if fmt=='pdf' else class_register_bundle_xlsx)(school=school,year_label=y['label'],registers=registers)
    title='Registres de la section' if scope=='section' else "Registres de l’école"
    return _file(services,actor,data,fmt,code=f'finance.recovery.class_register.{scope}.{currency}',title=f'{title} ({currency})',name=f'registres_{scope}_{currency}',
                 shown=f'registres_{scope}',year_id=y['id'])


# ------------------------------------------------------------------ synthèses
@router.get('/sections')
def sections(year_id:UUID|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,READ)
    with _recovery(services,actor) as q:return {'items':q.sections(year_id)}


@router.get('/fees')
def fees(year_id:UUID|None=None,section_id:UUID|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,READ)
    with _recovery(services,actor) as q:return {'items':q.fees(year_id,section_id)}


# 08/12/2026: the export route must come FIRST — otherwise « /summary/school.pdf » reaches summary() as kind='school.pdf' (« Synthèse inconnue »).
@router.get('/summary/{kind}.{fmt}')
def summary_export(kind:str,fmt:str,year_id:UUID|None=None,class_id:UUID|None=None,section_id:UUID|None=None,fee_type_id:UUID|None=None,period_order:int|None=Query(None,ge=1,le=12),currency:str=Query('CDF',pattern='^(CDF|USD)$'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    if kind not in ('class','section','school') or fmt not in MEDIA:raise HTTPException(404,'Export inconnu')
    need(actor,READ);need(actor,'finance.recovery.tab.summaries');need(actor,'finance.views.vf01.export')
    with _recovery(services,actor) as q:r=q.summary(kind,year_id,currency,class_id,section_id,period_order,fee_type_id)
    data=(summary_pdf if fmt=='pdf' else summary_xlsx)(school=r.school,title=r.title,year_label=r.year['label'],currency=currency,rows=r.rows,total=r.total,scope=r.scope)
    return _file(services,actor,data,fmt,code=f'finance.recovery.summary.{kind}.{currency}',title=r.title.capitalize(),name=f'synthese_{kind}_{currency}',year_id=r.year['id'])


@router.get('/summary/{kind}')
def summary(kind:str,year_id:UUID|None=None,class_id:UUID|None=None,section_id:UUID|None=None,fee_type_id:UUID|None=None,period_order:int|None=Query(None,ge=1,le=12),currency:str=Query('CDF',pattern='^(CDF|USD)$'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    if kind not in ('class','section','school'):raise HTTPException(404,'Synthèse inconnue')
    need(actor,READ);need(actor,'finance.recovery.tab.summaries')
    with _recovery(services,actor) as q:r=q.summary(kind,year_id,currency,class_id,section_id,period_order,fee_type_id)
    return {'scope':r.scope,'academic_year':_year(r.year),'title':r.title,'items':r.rows,'total':r.total,'currency':currency,'school':_printed(r.school)}


# ------------------------------------------------------------------ suivi financier d'un frais (en ordre / non en ordre, 2026-10-25)
@router.get('/followup')
def followup(class_id: UUID, column: str | None = Query(None, max_length=200), cumulative: bool = True, year_id: UUID | None = None,
             currency: str = Query('CDF', pattern='^(CDF|USD)$'), actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    need(actor, READ); need(actor, 'finance.recovery.tab.followup')
    with _recovery(services, actor) as q: y, _, out = q.followup(class_id, year_id, currency, column, cumulative)
    return {'academic_year': _year(y), **out}


@router.get('/class-offline-pack')
def class_offline_pack(class_id: UUID, year_id: UUID, currency: str = Query('CDF', pattern='^(CDF|USD)$'),
                       actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    need(actor, READ); need(actor, 'finance.recovery.tab.followup')
    with _recovery(services, actor) as q: y, _, register = q.class_register(year_id, class_id, currency)
    return {'academic_year': _year(y), **offline_pack(register)}


@router.get('/followup.{fmt}')
def followup_export(fmt: str, class_id: UUID, column: str | None = Query(None, max_length=200), cumulative: bool = True, all_students: bool = False,
                    year_id: UUID | None = None, currency: str = Query('CDF', pattern='^(CDF|USD)$'),
                    actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    if fmt not in MEDIA: raise HTTPException(404, 'Format inconnu')
    need(actor, READ); need(actor, 'finance.recovery.tab.followup'); need(actor, 'finance.views.vf01.export')
    with _recovery(services, actor) as q: y, school, out = q.followup(class_id, year_id, currency, column, cumulative)
    if not out['data']: raise HTTPException(409, 'Aucun frais généré pour cette classe')
    d = out['data']; name = f"suivi_{(d['class_label'] or 'classe').replace(' ', '_')}_{d['period_label'].replace(' ', '_')}"
    data = followup_pdf(school=school, year_label=y['label'], data=d, only_not_in_order=not all_students) if fmt == 'pdf' else followup_xlsx(school=school, year_label=y['label'], data=d)
    return _file(services, actor, data, fmt, code='finance.recovery.followup', title=f"Suivi financier {d['class_label']} — {d['title']}", name=name, right='finance.views.vf01.export')


# ------------------------------------------------------------------ executive money view (owner, 2026-11-08)
# « Le tableau de bord du promoteur : l'argent — aujourd'hui, la semaine, le mois, depuis la rentrée — et le reste à recouvrer. »
@router.get('/pilotage')
def pilotage(year_id:UUID|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,READ)
    with _conn(services,actor) as conn:
        q=RecoveryQueries(PostgresFinanceRecoveryRepository(conn),actor.school_id,scopes=actor.scopes_for('finance.recovery.monthly.read'))
        return q.pilotage(year_id,PostgresCashMovements(conn,actor.school_id),sees_cash='finance.cash.other.read' in actor.permissions)


# The cash desks' money day by day (owner, 31/12/2026): the device adds the days of any period without network — the
# question engine and the cards give the same figures. Cash desks are school-wide: only for whoever supervises them.
@router.get('/cash-days')
def cash_days(year_id:UUID|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,READ);need(actor,'finance.cash.other.read')
    with _conn(services,actor) as conn:
        q=RecoveryQueries(PostgresFinanceRecoveryRepository(conn),actor.school_id,scopes=actor.scopes_for('finance.recovery.monthly.read'))
        return q.cash_days(year_id,PostgresCashMovements(conn,actor.school_id))


# ------------------------------------------------------------------ rapport de recouvrement de direction (owner, 2026-11-14)
# « Le rapport d'octobre, mais produit par le système, par type de frais » : one fee and one period, one fee up to the
# situation date, or every fee already due at that date. Same rights as the other recovery exports.
@router.get('/direction-report')
def direction_report(year_id: UUID | None = None, fee_type_id: UUID | None = None, period_order: int | None = Query(None, ge=1, le=99),
                     as_of: date | None = None, currency: str = Query('CDF', pattern='^(CDF|USD)$'),
                     actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    need(actor, READ); need(actor, 'finance.recovery.tab.unpaid')
    with _recovery(services, actor) as q: y, _, report = q.direction_report(year_id, currency, fee_type_id, period_order, as_of or school_now().date())
    return {'academic_year': _year(y), **report}


@router.get('/unpaid-summary')
def unpaid_summary(currency: str = Query('CDF', pattern='^(CDF|USD)$'), actor: ActorContext = Depends(require_school_actor),
                   services: AppServices = Depends(get_services)):
    need(actor, READ); need(actor, 'finance.recovery.tab.unpaid')
    with _recovery(services, actor) as q: return q.unpaid_badge(currency, school_now().date())


@router.get('/direction-report.pdf')
def direction_report_export(year_id: UUID | None = None, fee_type_id: UUID | None = None, period_order: int | None = Query(None, ge=1, le=99),
                            as_of: date | None = None, currency: str = Query('CDF', pattern='^(CDF|USD)$'),
                            actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    need(actor, READ); need(actor, 'finance.recovery.tab.unpaid'); need(actor, 'finance.views.vf01.export')
    with _recovery(services, actor) as q: y, school, report = q.direction_report(year_id, currency, fee_type_id, period_order, as_of or school_now().date())
    return _file(services, actor, direction_report_pdf(school=school, year_label=y['label'], report=report), 'pdf', code=f'finance.recovery.direction_report.{currency}',
                 title=f"Rapport de recouvrement — {report['title']}", name='rapport_recouvrement_' + report['as_of'].isoformat(), year_id=y['id'])


# ------------------------------------------------------------------ rapport de la semaine / du mois (owner, 2026-11-19)
@router.get('/digest')
def digest(kind: str = Query('WEEK', pattern='^(WEEK|MONTH|QUARTER)$'), as_of: date | None = None, currency: str = Query('CDF', pattern='^(CDF|USD)$'),
           actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    need(actor, READ)
    with _conn(services, actor) as conn: letter = digest_query(conn, actor)(kind, as_of or school_now().date(), currency)
    d = letter.digest
    return {'title': letters.title(d), 'greeting': letter.greeting, 'paragraphs': [{'heading': h, 'text': t} for h, t in letters.paragraphs(d)],
            'period': {'start': str(d.start), 'end': str(d.end)}, 'scope': d.scope_label or 'SCHOOL'}


@router.get('/digest.pdf')
def digest_pdf_route(kind: str = Query('WEEK', pattern='^(WEEK|MONTH|QUARTER)$'), as_of: date | None = None, currency: str = Query('CDF', pattern='^(CDF|USD)$'),
                     actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    need(actor, 'finance.recovery.monthly.read'); need(actor, 'finance.views.vf01.export')
    with _conn(services, actor) as conn:
        letter = digest_query(conn, actor)(kind, as_of or school_now().date(), currency)
        school = PostgresFinanceRecoveryRepository(conn).register_identity(actor.school_id)
    data = digest_pdf(digest=letter.digest, greeting=letter.greeting, classes=letter.classes, signature=letter.signature, school=school)
    return _file(services, actor, data, 'pdf', code=f'finance.recovery.digest.{kind.lower()}', title=letters.title(letter.digest), name=letter.file_name.removesuffix('.pdf'),
                 year_id=letter.year['id'])


class DigestSendBody(BaseModel):
    kind: str = Field('WEEK', pattern='^(WEEK|MONTH|QUARTER)$')
    as_of: date | None = None
    currency: str = Field('CDF', pattern='^(CDF|USD)$')


@router.post('/digest/send')
def digest_send(body: DigestSendBody, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    """« Envoyer aux responsables » (owner, 2026-11-19): each responsible receives HIS report by e-mail, PDF attached.
    Only a whole-school supervisor of the cash desks may send it (promoteur, gestionnaire, chargé financier…)."""
    need(actor, READ); need(actor, 'finance.cash.other.read')
    if not any(t == 'SCHOOL' for t, _ in actor.scopes_for('finance.cash.other.read')):
        raise HTTPException(403, 'Envoi réservé aux responsables de toute l’école')
    with _refusals(): return SendDigestHandler(PostgresLetterPost(services, actor), digest_pdf)(body.kind, body.as_of, body.currency)
