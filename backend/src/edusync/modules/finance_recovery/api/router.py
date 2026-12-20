from __future__ import annotations
from io import BytesIO
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException,Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel,Field
from edusync.bootstrap.dependencies import get_services,require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.shared.application.context import ActorContext
from edusync.adapters.postgres_finance_recovery import PostgresFinanceRecoveryRepository
from edusync.modules.finance_recovery.domain.monthly import monthly_total
from edusync.modules.finance_recovery.application.documents import monthly_pdf,monthly_xlsx
router=APIRouter(tags=['Recouvrement'])
def need(a,c):
    try:a.require(c)
    except PermissionError as e:raise HTTPException(403,str(e)) from e
def load(actor,services,year_id,currency):
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        repo=PostgresFinanceRecoveryRepository(conn);y=repo.year(actor.school_id,year_id)
        if not y:raise HTTPException(409,'Année scolaire introuvable')
        scopes=actor.scopes_for('finance.recovery.monthly.read'); rows=repo.monthly(actor.school_id,y['id'],currency,scopes=scopes);return y,repo.school_identity(actor.school_id),rows,monthly_total(rows)
from edusync.modules.documents.application.object_store import archive_generated_tx
def _printed(school):
    """Letterhead text kept with the screen (owner, 09/12/2026): offline, the device draws the same PDF header. No storage key."""
    return {k:(school or {}).get(k) for k in ('name','address','city','province','phone','email','motto')}
@router.get('/monthly')
def monthly(year_id:UUID|None=None,currency:str=Query('CDF',pattern='^(CDF|USD)$'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,'finance.recovery.monthly.read');need(actor,'finance.recovery.tab.monthly');y,s,rows,total=load(actor,services,year_id,currency);return {'academic_year':{k:str(v) for k,v in y.items()},'currency':currency,'items':rows,'total':total,'school':_printed(s)}
# Existing VF-01 export rights are deliberately reused; no fictitious global export permission is introduced.
@router.get('/monthly.pdf')
def pdf(year_id:UUID|None=None,currency:str=Query('CDF',pattern='^(CDF|USD)$'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,'finance.recovery.monthly.read');need(actor,'finance.recovery.tab.monthly');need(actor,'finance.views.vf01.export');y,s,rows,total=load(actor,services,year_id,currency);data=monthly_pdf(school=s,year_label=y['label'],currency=currency,rows=rows,total=total);archive_generated_tx(services,actor,data=data,fmt='PDF',required_capability='finance.recovery.monthly.read',document_code=f'finance.recovery.monthly.{currency}',title=f'Suivi mensuel du recouvrement ({"FC" if currency=="CDF" else currency})',file_name=f'suivi_mensuel_recouvrement_{currency}.pdf',academic_year_id=y['id']);return StreamingResponse(BytesIO(data),media_type='application/pdf',headers={'Content-Disposition':'inline; filename="suivi_mensuel_recouvrement.pdf"'})
@router.get('/monthly.xlsx')
def xlsx(year_id:UUID|None=None,currency:str=Query('CDF',pattern='^(CDF|USD)$'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,'finance.recovery.monthly.read');need(actor,'finance.recovery.tab.monthly');need(actor,'finance.views.vf01.export');y,s,rows,total=load(actor,services,year_id,currency);data=monthly_xlsx(school=s,year_label=y['label'],currency=currency,rows=rows,total=total);archive_generated_tx(services,actor,data=data,fmt='XLSX',required_capability='finance.recovery.monthly.read',document_code=f'finance.recovery.monthly.{currency}',title=f'Suivi mensuel du recouvrement ({"FC" if currency=="CDF" else currency})',file_name=f'suivi_mensuel_recouvrement_{currency}.xlsx',academic_year_id=y['id']);return StreamingResponse(BytesIO(data),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename="suivi_mensuel_recouvrement.xlsx"'})

from edusync.modules.finance_recovery.application.documents import class_register_pdf,class_register_xlsx,class_register_bundle_pdf,class_register_bundle_xlsx
# Owner, 2026-11-17: « un préfet dans finance voit toute l'école dans registre des classes, synthèse par classe, synthèse par
# section ». Every recovery read is limited to the actor's scope (SCHOOL = all; SECTION/CYCLE/CLASS = only those classes),
# like the monthly view and the direction report already were. Enforced here, on the server, not only in the screens.
def _visible(repo,actor):
    return repo.scope_classes(actor.school_id,actor.scopes_for('finance.recovery.monthly.read'))
def _guard_class(repo,actor,class_id):
    v=_visible(repo,actor)
    if v is not None and class_id not in v:raise HTTPException(403,'Cette classe est hors de votre périmètre')
@router.get('/classes')
def recovery_classes(year_id:UUID|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,'finance.recovery.monthly.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        repo=PostgresFinanceRecoveryRepository(conn);y=repo.year(actor.school_id,year_id)
        if not y:raise HTTPException(409,'Année scolaire introuvable')
        v=_visible(repo,actor);items=[c for c in repo.classes(actor.school_id,y['id']) if v is None or c['id'] in v]
        return {'academic_year':{'id':str(y['id']),'label':y['label']},'items':items}
def _register_load(actor,services,year_id,class_id,currency):
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        repo=PostgresFinanceRecoveryRepository(conn);y=repo.year(actor.school_id,year_id)
        if not y:raise HTTPException(409,'Année scolaire introuvable')
        _guard_class(repo,actor,class_id)
        d=repo.class_register(actor.school_id,y['id'],class_id,currency)
        if not d:raise HTTPException(404,'Classe introuvable')
        return y,repo.register_identity(actor.school_id),d
@router.get('/class-register')
def class_register(class_id:UUID,year_id:UUID|None=None,currency:str=Query('CDF',pattern='^(CDF|USD)$'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,'finance.recovery.monthly.read');need(actor,'finance.recovery.tab.register');y,s,d=_register_load(actor,services,year_id,class_id,currency);return {'academic_year':{'id':str(y['id']),'label':y['label']},**d,'school':_printed(s)}
@router.get('/class-register.pdf')
def class_register_pdf_route(class_id:UUID,year_id:UUID|None=None,currency:str=Query('CDF',pattern='^(CDF|USD)$'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,'finance.recovery.monthly.read');need(actor,'finance.recovery.tab.register');need(actor,'finance.views.vf01.export');y,s,d=_register_load(actor,services,year_id,class_id,currency);data=class_register_pdf(school=s,year_label=y['label'],data=d);archive_generated_tx(services,actor,data=data,fmt='PDF',required_capability='finance.recovery.monthly.read',document_code=f'finance.recovery.class_register.{class_id}.{currency}',title=f'Registre de classe ({currency})',file_name=f'registre_classe_{currency}.pdf',academic_year_id=y['id']);return StreamingResponse(BytesIO(data),media_type='application/pdf',headers={'Content-Disposition':'inline; filename="registre_classe.pdf"'})
@router.get('/class-register.xlsx')
def class_register_xlsx_route(class_id:UUID,year_id:UUID|None=None,currency:str=Query('CDF',pattern='^(CDF|USD)$'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,'finance.recovery.monthly.read');need(actor,'finance.recovery.tab.register');need(actor,'finance.views.vf01.export');y,s,d=_register_load(actor,services,year_id,class_id,currency);data=class_register_xlsx(school=s,year_label=y['label'],data=d);archive_generated_tx(services,actor,data=data,fmt='XLSX',required_capability='finance.recovery.monthly.read',document_code=f'finance.recovery.class_register.{class_id}.{currency}',title=f'Registre de classe ({currency})',file_name=f'registre_classe_{currency}.xlsx',academic_year_id=y['id']);return StreamingResponse(BytesIO(data),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename="registre_classe.xlsx"'})

@router.get('/class-register-bundle.{fmt}')
def class_register_bundle(fmt:str,scope:str=Query('section',pattern='^(section|school)$'),section_id:UUID|None=None,year_id:UUID|None=None,currency:str=Query('CDF',pattern='^(CDF|USD)$'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,'finance.recovery.monthly.read');need(actor,'finance.recovery.tab.register');need(actor,'finance.views.vf01.export')
    if fmt not in ('pdf','xlsx'):raise HTTPException(404,'Format inconnu')
    if scope=='section' and section_id is None:raise HTTPException(422,'Choisissez une section')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        repo=PostgresFinanceRecoveryRepository(conn);y=repo.year(actor.school_id,year_id)
        if not y:raise HTTPException(409,'Année scolaire introuvable')
        school=repo.register_identity(actor.school_id);classes=repo.classes(actor.school_id,y['id'])
        if scope=='section':classes=[c for c in classes if c['section_id']==section_id]
        v=_visible(repo,actor);classes=[c for c in classes if v is None or c['id'] in v]
        registers=[repo.class_register(actor.school_id,y['id'],c['id'],currency) for c in classes]
    registers=[r for r in registers if r]
    if not registers:raise HTTPException(404,'Aucun registre disponible pour ce périmètre')
    data=class_register_bundle_pdf(school=school,year_label=y['label'],registers=registers) if fmt=='pdf' else class_register_bundle_xlsx(school=school,year_label=y['label'],registers=registers)
    title='Registres de la section' if scope=='section' else "Registres de l’école"
    archive_generated_tx(services,actor,data=data,fmt=fmt.upper(),required_capability='finance.recovery.monthly.read',document_code=f'finance.recovery.class_register.{scope}.{currency}',title=f'{title} ({currency})',file_name=f'registres_{scope}_{currency}.{fmt}',academic_year_id=y['id'])
    media='application/pdf' if fmt=='pdf' else 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    return StreamingResponse(BytesIO(data),media_type=media,headers={'Content-Disposition':f'{"inline" if fmt=="pdf" else "attachment"}; filename="registres_{scope}.{fmt}"'})

from edusync.modules.finance_recovery.domain.summaries import total_row
from edusync.modules.finance_recovery.application.documents import summary_pdf,summary_xlsx
@router.get('/sections')
def sections(year_id:UUID|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,'finance.recovery.monthly.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        repo=PostgresFinanceRecoveryRepository(conn);y=repo.year(actor.school_id,year_id)
        if not y:raise HTTPException(409,'Année scolaire introuvable')
        v=_visible(repo,actor);items=repo.section_list(actor.school_id,y['id'])
        if v is not None:
            mine={c['section_id'] for c in repo.classes(actor.school_id,y['id']) if c['id'] in v};items=[s for s in items if s['id'] in mine]
        return {'items':items}

@router.get('/fees')
def fees(year_id:UUID|None=None,section_id:UUID|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    need(actor,'finance.recovery.monthly.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        repo=PostgresFinanceRecoveryRepository(conn);y=repo.year(actor.school_id,year_id)
        if not y:raise HTTPException(409,'Année scolaire introuvable')
        return {'items':repo.fees(actor.school_id,y['id'],section_id)}

def _summary_load(actor,services,kind,year_id,currency,class_id=None,section_id=None,period_order=None,fee_type_id=None):
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        repo=PostgresFinanceRecoveryRepository(conn);y=repo.year(actor.school_id,year_id);school=repo.school_identity(actor.school_id)
        if not y:raise HTTPException(409,'Année scolaire introuvable')
        v=_visible(repo,actor);mine=lambda rs:[r for r in rs if v is None or r['class_id'] in v]
        if kind=='class':
            _guard_class(repo,actor,class_id)
            rows=repo.class_monthly(actor.school_id,y['id'],class_id,currency); rows=[{'label':r['month_label'],**r} for r in rows]; total=total_row(rows,sum_counts=False); title='SYNTHÈSE MENSUELLE PAR CLASSE'
        elif kind=='section':
            rows=mine(repo.scope_summary(actor.school_id,y['id'],currency,section_id,period_order,fee_type_id));rows=[{'label':r['class_label'],**r} for r in rows];total=total_row(rows, sum_counts=True);title=('SYNTHÈSE CIBLÉE DE LA SECTION' if period_order is not None or fee_type_id else 'SYNTHÈSE DE LA SECTION')
        else:
            raw=mine(repo.scope_summary(actor.school_id,y['id'],currency,period_order=period_order,fee_type_id=fee_type_id)); groups={}
            for r in raw:
                g=groups.setdefault(str(r['section_id']),{'label':r['section_label'],'debtors':0,'in_order':0,'not_in_order':0,'expected':0,'cash_collected':0,'outside_cash':0,'regularized_total':0,'remaining':0})
                for k in ('debtors','in_order','not_in_order','expected','cash_collected','outside_cash','regularized_total','remaining'):g[k]+=r[k] or 0
            rows=list(groups.values())
            for r in rows:r['recovery_rate']=0 if not r['expected'] else round(r['regularized_total']*100/r['expected'],1)
            total=total_row(rows, sum_counts=True)
            if v is not None:title=("SYNTHÈSE MENSUELLE DE VOTRE PÉRIMÈTRE" if period_order is not None else "SYNTHÈSE DE VOTRE PÉRIMÈTRE")
            else:title=("SYNTHÈSE MENSUELLE GLOBALE DE L'ÉCOLE" if period_order is not None else "SYNTHÈSE GLOBALE DE L'ÉCOLE")
        lab=repo.summary_scope(actor.school_id,y['id'],class_id=class_id if kind=='class' else None,section_id=section_id if kind=='section' else None,
                               fee_type_id=fee_type_id if kind!='class' else None,period_order=period_order if kind!='class' else None)
        return y,school,rows,total,title,summary_scope_line(kind,lab)
def summary_scope_line(kind,lab):
    """« Frais : Minerval · Période : Octobre · Section : Secondaire » — never a synthesis that does not say what it counts."""
    parts=[]
    if kind=='class':
        parts.append(f"Classe : {lab.get('class') or '—'}");parts.append('Frais : tous les frais, mois par mois')
    else:
        if kind=='section':parts.append(f"Section : {lab.get('section') or '—'}")
        parts.append(f"Frais : {lab['fee']}" if lab.get('fee') else 'Frais : tous les frais')
        parts.append(f"Période : {lab['period']}" if lab.get('period') else "Période : toute l'année")
    return ' · '.join(parts)
# 08/12/2026: the export route must come FIRST — otherwise « /summary/school.pdf » reaches summary() as kind='school.pdf' (« Synthèse inconnue »).
@router.get('/summary/{kind}.{fmt}')
def summary_export(kind:str,fmt:str,year_id:UUID|None=None,class_id:UUID|None=None,section_id:UUID|None=None,fee_type_id:UUID|None=None,period_order:int|None=Query(None,ge=1,le=12),currency:str=Query('CDF',pattern='^(CDF|USD)$'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    if kind not in ('class','section','school') or fmt not in ('pdf','xlsx'):raise HTTPException(404,'Export inconnu')
    need(actor,'finance.recovery.monthly.read');need(actor,'finance.recovery.tab.summaries');need(actor,'finance.views.vf01.export');y,s,rows,total,title,scope=_summary_load(actor,services,kind,year_id,currency,class_id,section_id,period_order,fee_type_id);data=summary_pdf(school=s,title=title,year_label=y['label'],currency=currency,rows=rows,total=total,scope=scope) if fmt=='pdf' else summary_xlsx(school=s,title=title,year_label=y['label'],currency=currency,rows=rows,total=total,scope=scope);archive_generated_tx(services,actor,data=data,fmt='PDF' if fmt=='pdf' else 'XLSX',required_capability='finance.recovery.monthly.read',document_code=f'finance.recovery.summary.{kind}.{currency}',title=title.capitalize(),file_name=f'synthese_{kind}_{currency}.{fmt}',academic_year_id=y['id']);return StreamingResponse(BytesIO(data),media_type='application/pdf' if fmt=='pdf' else 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':f'{"inline" if fmt=="pdf" else "attachment"}; filename="synthese_{kind}_{currency}.{fmt}"'})


@router.get('/summary/{kind}')
def summary(kind:str,year_id:UUID|None=None,class_id:UUID|None=None,section_id:UUID|None=None,fee_type_id:UUID|None=None,period_order:int|None=Query(None,ge=1,le=12),currency:str=Query('CDF',pattern='^(CDF|USD)$'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    if kind not in ('class','section','school'):raise HTTPException(404,'Synthèse inconnue')
    need(actor,'finance.recovery.monthly.read');need(actor,'finance.recovery.tab.summaries');y,s,rows,total,title,scope=_summary_load(actor,services,kind,year_id,currency,class_id,section_id,period_order,fee_type_id);return {'scope':scope,'academic_year':{'id':str(y['id']),'label':y['label']},'title':title,'items':rows,'total':total,'currency':currency,'school':_printed(s)}
# ---------------------------------------------------------------- 2026-10-25 — Suivi financier d'un frais (en ordre / non en ordre)
from edusync.modules.finance_recovery.domain.followup import class_followup as _followup, default_column as _default_column, fee_groups as _fee_groups, offline_pack
from edusync.modules.finance_recovery.application.documents import followup_pdf as _followup_pdf, followup_xlsx as _followup_xlsx


def _followup_load(actor, services, class_id, year_id, currency, column, cumulative):
    y, school, reg = _register_load(actor, services, year_id, class_id, currency)
    col = column or _default_column(reg)
    if not col:
        return y, school, {"class_label": reg["class_label"], "currency": currency, "fees": [], "data": None}
    try:
        data = _followup(reg, col, cumulative)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    return y, school, {"class_label": reg["class_label"], "currency": currency, "fees": _fee_groups(reg["columns"]), "data": data}


@router.get('/followup')
def followup(class_id: UUID, column: str | None = Query(None, max_length=200), cumulative: bool = True, year_id: UUID | None = None,
             currency: str = Query('CDF', pattern='^(CDF|USD)$'), actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    need(actor,'finance.recovery.monthly.read');need(actor,'finance.recovery.tab.followup');
    y, _, out = _followup_load(actor, services, class_id, year_id, currency, column, cumulative)
    return {'academic_year': {'id': str(y['id']), 'label': y['label']}, **out}


@router.get('/class-offline-pack')
def class_offline_pack(class_id: UUID, year_id: UUID, currency: str = Query('CDF', pattern='^(CDF|USD)$'),
                       actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    need(actor,'finance.recovery.monthly.read');need(actor,'finance.recovery.tab.followup');
    year, _, register = _register_load(actor, services, year_id, class_id, currency)
    return {'academic_year': {'id': str(year['id']), 'label': year['label']}, **offline_pack(register)}


@router.get('/followup.{fmt}')
def followup_export(fmt: str, class_id: UUID, column: str | None = Query(None, max_length=200), cumulative: bool = True, all_students: bool = False,
                    year_id: UUID | None = None, currency: str = Query('CDF', pattern='^(CDF|USD)$'),
                    actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    if fmt not in ('pdf', 'xlsx'): raise HTTPException(404, 'Format inconnu')
    need(actor,'finance.recovery.monthly.read');need(actor,'finance.recovery.tab.followup'); need(actor, 'finance.views.vf01.export')
    y, school, out = _followup_load(actor, services, class_id, year_id, currency, column, cumulative)
    if not out['data']: raise HTTPException(409, 'Aucun frais généré pour cette classe')
    d = out['data']; name = f"suivi_{(d['class_label'] or 'classe').replace(' ', '_')}_{d['period_label'].replace(' ', '_')}"
    if fmt == 'pdf':
        data = _followup_pdf(school=school, year_label=y['label'], data=d, only_not_in_order=not all_students); media = 'application/pdf'
    else:
        data = _followup_xlsx(school=school, year_label=y['label'], data=d); media = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    archive_generated_tx(services, actor, data=data, fmt=fmt.upper(), required_capability='finance.views.vf01.export', document_code='finance.recovery.followup',
                         title=f"Suivi financier {d['class_label']} — {d['title']}", file_name=f"{name}.{fmt}")
    return StreamingResponse(BytesIO(data), media_type=media, headers={'Content-Disposition': f'{"inline" if fmt == "pdf" else "attachment"}; filename="{name}.{fmt}"'})


# ------------------------------------------------------------------ executive money view (owner, 2026-11-08)
# « Le tableau de bord du promoteur : l'argent — aujourd'hui, la semaine, le mois, depuis la rentrée — et le reste à recouvrer. »
# Net cash actually received by the school's cash desks: receipts + advance funds, minus cancellations / refunds (in a
# session or by a supervisor), counted by business date. Same definition as the day summary of the cash desks.
PILOTAGE_SQL = """
WITH b AS (SELECT CAST(%(today)s AS date) d, date_trunc('week', CAST(%(today)s AS date))::date w,
                  date_trunc('month', CAST(%(today)s AS date))::date m, CAST(%(start)s AS date) y),
mv AS (
  SELECT s.business_date AS bday, p.currency, p.amount, 'R' AS kind FROM finance_payments p JOIN finance_cash_sessions s ON s.id=p.cash_session_id
   WHERE s.school_id=%(sid)s AND s.business_date >= (SELECT least(y, w) FROM b)
  UNION ALL
  SELECT s.business_date, f.currency, f.amount, 'R' FROM finance_advance_funds f JOIN finance_cash_sessions s ON s.id=f.cash_session_id
   WHERE s.school_id=%(sid)s AND s.business_date >= (SELECT least(y, w) FROM b)
  UNION ALL
  SELECT r.business_date, r.currency, -r.amount, 'C' FROM finance_payment_reversals r
   WHERE r.school_id=%(sid)s AND r.business_date >= (SELECT least(y, w) FROM b)
  UNION ALL
  SELECT c.business_date, f.currency, -c.amount, 'C' FROM finance_advance_fund_closures c JOIN finance_advance_funds f ON f.id=c.fund_id
   WHERE c.school_id=%(sid)s AND c.business_date >= (SELECT least(y, w) FROM b) AND c.closure_type IN ('ANNULATION','REMBOURSEMENT')
  UNION ALL
  -- Owner, 2026-11-15: the payments taken over from the previous system are real money received by the school, at their
  -- real date. Counted here (kind 'H', one ledger line per source payment) but never in a cash desk balance.
  SELECT l.historical_paid_on, l.currency, l.amount, 'H' FROM financial_history_import_ledger l
   JOIN finance_charges fc ON fc.id=l.charge_id AND fc.school_id=l.school_id JOIN enrollments e ON e.id=fc.enrollment_id
   WHERE l.school_id=%(sid)s AND e.academic_year_id=%(yid)s AND l.historical_paid_on >= (SELECT least(y, w) FROM b) AND NOT EXISTS (SELECT 1 FROM financial_history_cancellations hx WHERE hx.ledger_id=l.id))
SELECT mv.currency,
       COALESCE(sum(amount) FILTER (WHERE bday = b.d),0) AS today,
       COALESCE(sum(amount) FILTER (WHERE bday >= b.w AND bday <= b.d),0) AS week,
       COALESCE(sum(amount) FILTER (WHERE bday >= b.m AND bday <= b.d),0) AS month,
       COALESCE(sum(amount) FILTER (WHERE bday >= b.y AND bday <= b.d),0) AS year,
       COALESCE(sum(amount) FILTER (WHERE bday = b.d AND kind='R'),0) AS today_receipts,
       COALESCE(-sum(amount) FILTER (WHERE bday = b.d AND kind='C'),0) AS today_cancellations,
       COALESCE(sum(amount) FILTER (WHERE bday >= b.y AND bday <= b.d AND kind='H'),0) AS year_history
  FROM mv, b GROUP BY mv.currency"""


from edusync.modules.finance_recovery.application.by_fee import PILOTAGE_BY_FEE_SQL, by_fee_breakdown  # noqa: E402

@router.get('/pilotage')
def pilotage(year_id:UUID|None=None,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
    # Cash desks are school-wide: their money only for whoever supervises them (finance.cash.other.read). A section leader
    # (préfet, direction de section) given the finances follows the recovery of HIS section only (scoped like the tables).
    need(actor,'finance.recovery.monthly.read');sees_cash='finance.cash.other.read' in actor.permissions
    from psycopg.rows import dict_row as _dr
    with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as conn:
        repo=PostgresFinanceRecoveryRepository(conn);y=repo.year(actor.school_id,year_id)
        # « Today » is the business day of the cash desks themselves (sessions open on the database's CURRENT_DATE), so the
        # promoteur's day and the cashier's day are always the same day.
        with repo.conn.cursor() as c:
            c.execute("SELECT CURRENT_DATE");today=c.fetchone()[0]
        if not y:raise HTTPException(409,'Année scolaire introuvable')
        # « Depuis la rentrée » starts when enrolment opens (owner, 2026-11-15): enrolment money (June paid at enrolment in
        # July and August) belongs to the year.
        start=min(y['start_date'],y.get('enrollment_start') or y['start_date'],today)
        cash=None
        if sees_cash:
            with repo.conn.cursor(row_factory=_dr) as c:
                c.execute(PILOTAGE_SQL,{'sid':actor.school_id,'yid':y['id'],'today':today,'start':start});rows={r['currency']:r for r in c.fetchall()}
                # today's detail, so that the figure reconciles with the cash desks: receipts − cancellations = today;
                # expenses are NOT deducted from the money received (they are in the theoretical balance of the desks).
                c.execute("""SELECT e.currency AS cur, COALESCE(sum(e.amount),0) AS amt FROM finance_cash_expenses e JOIN finance_cash_sessions s ON s.id=e.cash_session_id
                             WHERE s.school_id=%(sid)s AND s.business_date=%(today)s GROUP BY e.currency""",{'sid':actor.school_id,'today':today})
                expenses={r['cur']:r['amt'] for r in c.fetchall()}
                with repo.whole_school_read(): c.execute(PILOTAGE_BY_FEE_SQL,{'sid':actor.school_id,'yid':y['id'],'today':today,'start':start})
                by_fee=by_fee_breakdown(c.fetchall())
            keys=('today','week','month','year','today_receipts','today_cancellations','year_history')
            cash={cur:{**{k:str(rows.get(cur,{}).get(k,0) or 0) for k in keys},'today_expenses':str(expenses.get(cur,0) or 0),'by_fee':by_fee[cur]} for cur in ('CDF','USD')}
        scopes=actor.scopes_for('finance.recovery.monthly.read');recovery={}
        for cur in ('CDF','USD'):
            items=repo.monthly(actor.school_id,y['id'],cur,scopes=scopes);t=monthly_total(items)
            recovery[cur]={'expected':str(t['expected']),'regularized':str(t['regularized_total']),'remaining':str(t['remaining']),'rate':str(t['recovery_rate']),
                           # owner 2026-11-29: the card split by fee type (minerval, frais de pratique, frais connexes…)
                           'by_fee':repo.remaining_by_fee(actor.school_id,y['id'],cur,scopes=scopes)}
    return {'academic_year':{'id':str(y['id']),'label':y['label'],'start_date':str(y['start_date']),'period_start':str(start)},'today':str(today),
            'week_start':str(today.fromordinal(today.toordinal()-today.weekday())),'month_start':str(today.replace(day=1)),'cash':cash,'recovery':recovery}


# ------------------------------------------------------------------ rapport de recouvrement de direction (owner, 2026-11-14)
# « Le rapport d'octobre, mais produit par le système, par type de frais » : one fee and one period, one fee up to the
# situation date, or every fee already due at that date. Same rights as the other recovery exports.
from datetime import date as _date
from edusync.modules.finance_recovery.domain.direction_report import build_direction_report as _build_direction_report
from edusync.modules.finance_recovery.application.direction_report_document import direction_report_pdf as _direction_report_pdf


def _direction_load(actor, services, year_id, currency, fee_type_id, period_order, as_of):
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as conn:
        repo = PostgresFinanceRecoveryRepository(conn); y = repo.year(actor.school_id, year_id)
        if not y: raise HTTPException(409, 'Année scolaire introuvable')
        fee_label = period_label = None
        if fee_type_id is not None:
            fee_label, period_label = repo.fee_label(actor.school_id, fee_type_id, period_order)
            if fee_label is None: raise HTTPException(404, 'Type de frais introuvable')
        elif period_order is not None:
            # owner 2026-11-29: « Septembre : 6 non en ordre » → those pupils, every fee of that month (minerval, pratique…)
            with repo.conn.cursor() as c:
                c.execute("SELECT period_label FROM finance_charges WHERE school_id=%s AND period_order=%s AND period_label IS NOT NULL LIMIT 1",(actor.school_id,period_order))
                r = c.fetchone(); period_label = r[0] if r else None
            fee_label = 'Tous les frais'
        when = as_of or _date.today()
        charges, exempt = repo.direction_report_rows(actor.school_id, y['id'], currency, as_of=when, fee_type_id=fee_type_id, period_order=period_order,
                                                     scopes=actor.scopes_for('finance.recovery.monthly.read'))
        school = repo.school_identity(actor.school_id)
    report = _build_direction_report(charges, exempt, as_of=when, currency=currency, fee_label=fee_label, period_label=period_label)
    return y, school, report


@router.get('/direction-report')
def direction_report(year_id: UUID | None = None, fee_type_id: UUID | None = None, period_order: int | None = Query(None, ge=1, le=99),
                     as_of: _date | None = None, currency: str = Query('CDF', pattern='^(CDF|USD)$'),
                     actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    need(actor,'finance.recovery.monthly.read');need(actor,'finance.recovery.tab.unpaid');
    y, _, report = _direction_load(actor, services, year_id, currency, fee_type_id, period_order, as_of)
    return {'academic_year': {'id': str(y['id']), 'label': y['label']}, **report}


@router.get('/unpaid-summary')
def unpaid_summary(currency: str = Query('CDF', pattern='^(CDF|USD)$'), actor: ActorContext = Depends(require_school_actor),
                   services: AppServices = Depends(get_services)):
    """Badge « Impayés » of the phone bar (owner, 2026-11-30): EXACTLY the list « Qui n'a pas payé ? » of today (every fee
    already due, the reader's scope), so the number on the badge is the number of pupils the list shows."""
    need(actor,'finance.recovery.monthly.read');need(actor,'finance.recovery.tab.unpaid');
    try:
        _, _, report = _direction_load(actor, services, None, currency, None, None, None)
    except HTTPException as e:
        if e.status_code == 409: return {'currency': currency, 'not_in_order': 0, 'remaining': '0'}
        raise
    t = report.get('total') or {}
    return {'currency': currency, 'not_in_order': int(t.get('not_in_order') or 0), 'remaining': str(t.get('remaining') or 0)}

@router.get('/direction-report.pdf')
def direction_report_export(year_id: UUID | None = None, fee_type_id: UUID | None = None, period_order: int | None = Query(None, ge=1, le=99),
                            as_of: _date | None = None, currency: str = Query('CDF', pattern='^(CDF|USD)$'),
                            actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    need(actor,'finance.recovery.monthly.read');need(actor,'finance.recovery.tab.unpaid'); need(actor, 'finance.views.vf01.export')
    y, school, report = _direction_load(actor, services, year_id, currency, fee_type_id, period_order, as_of)
    data = _direction_report_pdf(school=school, year_label=y['label'], report=report)
    name = 'rapport_recouvrement_' + report['as_of'].isoformat()
    archive_generated_tx(services, actor, data=data, fmt='PDF', required_capability='finance.recovery.monthly.read',
                         document_code=f'finance.recovery.direction_report.{currency}', title=f"Rapport de recouvrement — {report['title']}",
                         file_name=f'{name}.pdf', academic_year_id=y['id'])
    return StreamingResponse(BytesIO(data), media_type='application/pdf', headers={'Content-Disposition': f'inline; filename="{name}.pdf"'})


# ------------------------------------------------------------------ rapport de la semaine / du mois (owner, 2026-11-19)
# « Le rapport doit parler comme une vraie personne » : a letter built only from real figures, for the reader's scope
# (whole school, or his section), with the money part only for those who supervise the cash desks.
from edusync.modules.access.domain.titles import role_title as _role_title
from edusync.modules.finance_recovery.domain import digest as _dg
from edusync.modules.finance_recovery.application.digest_document import digest_pdf as _digest_pdf

ROLE_ORDER = ('PROMOTEUR', 'GESTIONNAIRE', 'RESPONSABLE_FINANCE', 'PREFET_ETUDES', 'DIRECTION_SECTION', 'DIRECTEUR_ETUDES')


def _reader(conn, actor):
    """(civility, title) of the reader, from his most senior role."""
    from sqlalchemy import text as _t
    rows = conn.execute(_t("""SELECT r.code, r.kind, r.label, m.civility FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
        JOIN school_memberships m ON m.id=a.membership_id WHERE a.membership_id=:m AND a.active"""), {'m': str(actor.membership_id)}).mappings().all()
    if not rows:
        return None, None
    best = sorted(rows, key=lambda x: ROLE_ORDER.index(x['code']) if x['code'] in ROLE_ORDER else 99)[0]
    return best['civility'], _role_title(best['code'], best['kind'], best['label'], best['civility'])


def _digest_load(actor, services, kind, as_of, currency):
    from datetime import date as _d
    when = as_of or _d.today()
    start, end = _dg.period_of(kind, when)
    prev_start, prev_end = _dg.previous_period(kind, start)
    scopes = actor.scopes_for('finance.recovery.monthly.read')
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as conn:
        repo = PostgresFinanceRecoveryRepository(conn); y = repo.year(actor.school_id, None)
        if not y: raise HTTPException(409, 'Année scolaire introuvable')
        school = repo.school_identity(actor.school_id); v = _visible(repo, actor)
        sections = sorted({c['section_label'] for c in repo.classes(actor.school_id, y['id']) if v is None or c['id'] in v})
        scope_label = None if v is None else (f"la section {sections[0]}" if len(sections) == 1 else 'vos sections')
        whole = v is None and 'finance.cash.other.read' in actor.permissions
        cash, attention = repo.digest_cash(actor.school_id, currency, start, end, prev_start, prev_end) if whole else (None, {})
        other = {}
        if whole:
            for cur in ('CDF', 'USD'):
                if cur != currency:
                    oc, _ = repo.digest_cash(actor.school_id, cur, start, end, prev_start, prev_end)
                    if oc.get('movements'): other[cur] = oc
        total = monthly_total(repo.monthly(actor.school_id, y['id'], currency, scopes=scopes))
        classes = [r for r in repo.scope_summary(actor.school_id, y['id'], currency) if v is None or r['class_id'] in v]
        weakest = min((r for r in classes if (r['expected'] or 0) > 0), key=lambda r: r['recovery_rate'], default=None)
        pupils = repo.digest_pupils(actor.school_id, y['id'], start, end, v)
        civility, rtitle = _reader(conn, actor)
    d = _dg.Digest(kind=kind, start=start, end=end, school_name=school.get('name') or 'l’école', scope_label=scope_label, currency=currency,
                   cash=cash, other_cash=other, recovery={'expected': total['expected'], 'regularized': total['regularized_total'], 'remaining': total['remaining'],
                                        'rate': total['recovery_rate']},
                   weakest_class={'label': weakest['class_label'], 'rate': weakest['recovery_rate']} if weakest else None,
                   pupils=pupils, attention=attention)
    return y, d, _dg.greeting(civility, rtitle), classes


@router.get('/digest')
def digest(kind: str = Query('WEEK', pattern='^(WEEK|MONTH|QUARTER)$'), as_of: _date | None = None, currency: str = Query('CDF', pattern='^(CDF|USD)$'),
           actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    need(actor, 'finance.recovery.monthly.read')
    _, d, hello, _ = _digest_load(actor, services, kind, as_of, currency)
    return {'title': _dg.title(d), 'greeting': hello, 'paragraphs': [{'heading': h, 'text': t} for h, t in _dg.paragraphs(d)],
            'period': {'start': str(d.start), 'end': str(d.end)}, 'scope': d.scope_label or 'SCHOOL'}


@router.get('/digest.pdf')
def digest_pdf_route(kind: str = Query('WEEK', pattern='^(WEEK|MONTH|QUARTER)$'), as_of: _date | None = None, currency: str = Query('CDF', pattern='^(CDF|USD)$'),
                     actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    need(actor, 'finance.recovery.monthly.read'); need(actor, 'finance.views.vf01.export')
    y, d, hello, classes = _digest_load(actor, services, kind, as_of, currency)
    with services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id) as conn:
        school = PostgresFinanceRecoveryRepository(conn).register_identity(actor.school_id)
    data = _digest_pdf(digest=d, greeting=hello, classes=classes, signature=f"EduSync — pour {d.school_name}", school=school)
    name = f"rapport_{ {'WEEK': 'semaine', 'MONTH': 'mois', 'QUARTER': 'trimestre'}[kind]}_{d.start.isoformat()}"
    archive_generated_tx(services, actor, data=data, fmt='PDF', required_capability='finance.recovery.monthly.read',
                         document_code=f'finance.recovery.digest.{kind.lower()}', title=_dg.title(d), file_name=f'{name}.pdf', academic_year_id=y['id'])
    return StreamingResponse(BytesIO(data), media_type='application/pdf', headers={'Content-Disposition': f'inline; filename="{name}.pdf"'})


class DigestSendBody(BaseModel):
    kind: str = Field('WEEK', pattern='^(WEEK|MONTH|QUARTER)$')
    as_of: _date | None = None
    currency: str = Field('CDF', pattern='^(CDF|USD)$')


@router.post('/digest/send')
def digest_send(body: DigestSendBody, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services)):
    """« Envoyer aux responsables » (owner, 2026-11-19): each responsible receives HIS report by e-mail, PDF attached.
    Only a whole-school supervisor of the cash desks may send it (promoteur, gestionnaire, chargé financier…)."""
    need(actor, 'finance.recovery.monthly.read'); need(actor, 'finance.cash.other.read')
    if not any(t == 'SCHOOL' for t, _ in actor.scopes_for('finance.cash.other.read')):
        raise HTTPException(403, 'Envoi réservé aux responsables de toute l’école')
    from edusync.modules.finance_recovery.application.digest_send import send_digest
    return send_digest(services, actor, kind=body.kind, as_of=body.as_of, currency=body.currency, load=_digest_load)
