from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle
from reportlab.lib import colors
from typing import Literal
from uuid import UUID
from fastapi import APIRouter,Depends,Header,HTTPException,Query,Response
from edusync.modules.stewardship.application import commands, queries
from edusync.shared.application.errors import NotFound, Refused
from edusync.shared.domain.errors import RuleViolation
from edusync.modules.stewardship.domain.rules import movement_delta
from edusync.adapters.postgres_stewardship import PostgresStewardshipDesk
from edusync.modules.stewardship.api.workbook import workbook_bytes
from pydantic import BaseModel,Field
from edusync.bootstrap.dependencies import get_services,require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.shared.application.context import ActorContext
from edusync.shared.application.idempotency import IdempotentExecutor
from edusync.shared.domain.concurrency import IdempotencyConflict, IdempotencyInProgress
from edusync.adapters.postgres_idempotency import PostgresIdempotencyRepository
from edusync.modules.documents.application.letterhead import FitTable
router=APIRouter(tags=['Intendance'])
def need(a,c):
 try:a.require(c)
 except PermissionError as e:raise HTTPException(403,str(e)) from e
@router.get('/dashboard')
def dashboard(actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 try:
  if not ({'inventory.stock.read','inventory.assets.read','inventory.counts.read','inventory.stock.low_alerts.read'} & set(actor.permissions)): raise HTTPException(403,'Permission Intendance requise')
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
   return queries.dashboard(c, actor=actor)
 except (NotFound, Refused) as e:
  raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e

@router.get('/stock')
def stock(limit:int=Query(100,ge=1,le=500),offset:int=Query(0,ge=0),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 try:
  need(actor,'inventory.stock.read')
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:return queries.stock(c, actor=actor, limit=limit, offset=offset)
 except (NotFound, Refused) as e:
  raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e
class Movement(BaseModel):item_id:UUID;movement_type:Literal['RECEIPT','ISSUE','ADJUSTMENT'];quantity:Decimal=Field(gt=0);adjustment_direction:Literal['INCREASE','DECREASE']|None=None;reason:str=Field(min_length=3,max_length=700);destination:str|None=Field(None,max_length=180);reference:str|None=Field(None,max_length=96)
class ItemInput(BaseModel):
 code:str=Field(min_length=1,max_length=64);label:str=Field(min_length=2,max_length=180);unit:str=Field(min_length=1,max_length=32)
 low_threshold:Decimal=Field(default=Decimal('0'),ge=0);location_id:UUID|None=None
class ItemUpdate(BaseModel):
 label:str=Field(min_length=2,max_length=180);unit:str=Field(min_length=1,max_length=32);low_threshold:Decimal=Field(ge=0);location_id:UUID|None=None;enabled:bool=True
@router.post('/items',status_code=201)
def create_item(b:ItemInput,idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """New consumable: stock always starts at 0 and only moves through traced movements (receipt/issue/count)."""
 try:
  need(actor,'inventory.stock.item.manage')
  if not (idempotency_key or '').strip():raise HTTPException(400,'Idempotency-Key obligatoire')
  if len(idempotency_key.strip())>180:raise HTTPException(400,'Idempotency-Key trop longue')
  def action(c):
   return commands.create_item_action(c, actor=actor, b=b)
  try:
   with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
    return IdempotentExecutor(PostgresIdempotencyRepository(c)).execute(scope_key=str(actor.school_id),idempotency_key=idempotency_key.strip(),operation='STEWARDSHIP_ITEM_CREATE',
      payload=b.model_dump(mode='json'),school_id=str(actor.school_id),actor_user_id=str(actor.user_id),action=lambda:action(c)).body
  except (IdempotencyConflict,IdempotencyInProgress) as e:raise HTTPException(409,str(e)) from e
 except (NotFound, Refused) as e:
  raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e
@router.put('/items/{item_id}')
def update_item(item_id:UUID,b:ItemUpdate,if_match:str|None=Header(None,alias='If-Match'),idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """Edits the item card only; quantity is never writable here (movements own it)."""
 try:
  need(actor,'inventory.stock.item.manage')
  def run(c):
   return commands.update_item_run(c, actor=actor, b=b, if_match=if_match, item_id=item_id)
  return _idempotent(services,actor,idempotency_key,'STEWARDSHIP_ITEM_UPDATE',{'id':str(item_id),**b.model_dump(mode='json'),'if_match':if_match},run)
 except (NotFound, Refused) as e:
  raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e
@router.post('/stock/movements',status_code=201)
def movement(b:Movement,idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 cap={'RECEIPT':'inventory.stock.receive','ISSUE':'inventory.stock.issue','ADJUSTMENT':'inventory.stock.adjust'}[b.movement_type];need(actor,cap)
 try:delta=movement_delta(b.movement_type,b.quantity,b.adjustment_direction)
 except RuleViolation as e:raise HTTPException(e.status,str(e)) from e
 if not (idempotency_key or '').strip():raise HTTPException(400,'Idempotency-Key obligatoire')
 if len(idempotency_key.strip())>180:raise HTTPException(400,'Idempotency-Key trop longue')
 try:
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
   # A network retry carrying the same key returns the first result instead of moving stock twice.
   return IdempotentExecutor(PostgresIdempotencyRepository(c)).execute(scope_key=str(actor.school_id),idempotency_key=idempotency_key.strip(),operation='STEWARDSHIP_STOCK_MOVEMENT',
     payload=b.model_dump(mode='json'),school_id=str(actor.school_id),actor_user_id=str(actor.user_id),action=lambda:(201,commands.apply_movement(c,actor,b,delta))).body
 except (IdempotencyConflict,IdempotencyInProgress) as e:raise HTTPException(409,str(e)) from e
@router.get('/stock/low-alerts')
def low_alerts(limit:int=Query(100,ge=1,le=500),offset:int=Query(0,ge=0),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """Active consumables at or under their alert threshold (a threshold of 0 alerts only on a stock-out)."""
 try:
  need(actor,'inventory.stock.low_alerts.read')
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
   return queries.low_alerts(c, actor=actor, limit=limit, offset=offset)
 except (NotFound, Refused) as e:
  raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e
@router.get('/stock/movements')
def movement_list(limit:int=Query(100,ge=1,le=500),offset:int=Query(0,ge=0),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 try:
  need(actor,'inventory.stock.movements.read')
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:return queries.movement_list(c, actor=actor, limit=limit, offset=offset)
 except (NotFound, Refused) as e:
  raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e
@router.get('/assets')
def assets(limit:int=Query(100,ge=1,le=500),offset:int=Query(0,ge=0),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 try:
  need(actor,'inventory.assets.read')
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:return queries.assets(c, actor=actor, limit=limit, offset=offset)
 except (NotFound, Refused) as e:
  raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e
@router.get('/locations')
def locations(limit:int=Query(100,ge=1,le=500),offset:int=Query(0,ge=0),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 try:
  need(actor,'inventory.assets.read')
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:return queries.locations(c, actor=actor, limit=limit, offset=offset)
 except (NotFound, Refused) as e:
  raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e
@router.get('/sale-stock')
def sale_stock(actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 try:
  need(actor,'inventory.stock.read')
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:return queries.sale_stock(c, actor=actor)
 except (NotFound, Refused) as e:
  raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e

def _idempotent(services,actor,key,operation,payload,run,status=200):
 """Any mutation with an optional Idempotency-Key (2026-10-31: every school role works offline, the device replays its
 operations with their key): a replay returns the first answer instead of failing on the moved version (409) or
 writing the event twice. Without a key, the historical behaviour is kept."""
 return _idempotent_create(services,actor,key,operation,payload,run,status)
def _idempotent_create(services,actor,key,operation,payload,create,status=201):
 """Creation with an optional Idempotency-Key: with a key, a retry returns the first result (same payload) or 409
 (different payload); without a key, the historical behaviour is kept (frontend compatibility)."""
 key=(key or '').strip()
 if len(key)>180:raise HTTPException(400,'Idempotency-Key trop longue')
 try:
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
   if not key:return create(c)
   return IdempotentExecutor(PostgresIdempotencyRepository(c)).execute(scope_key=str(actor.school_id),idempotency_key=key,operation=operation,
     payload=payload,school_id=str(actor.school_id),actor_user_id=str(actor.user_id),action=lambda:(status,create(c))).body
 except (IdempotencyConflict,IdempotencyInProgress) as e:raise HTTPException(409,str(e)) from e

class AssetInput(BaseModel): asset_type_id:UUID;tag:str|None=Field(None,max_length=96);quantity:int=Field(ge=1);location_id:UUID|None=None;status:Literal['GOOD','TO_REPAIR','IN_REPAIR','OUT_OF_SERVICE','LOST','DISPOSED']='GOOD';notes:str|None=Field(None,max_length=1000)
@router.post('/assets',status_code=201)
def asset_create(b:AssetInput,idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'inventory.assets.create')
 return _idempotent_create(services,actor,idempotency_key,'STEWARDSHIP_ASSET_CREATE',b.model_dump(mode='json'),lambda c:commands.asset_create(c,actor,b))
class AssetEdit(BaseModel):
 tag:str|None=Field(None,max_length=96)
 notes:str|None=Field(None,max_length=1000)
 quantity:int=Field(ge=1)
 version:int=Field(ge=1)
@router.put('/assets/{asset_id}')
def asset_update(asset_id:UUID,b:AssetEdit,idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 try:
  need(actor,'inventory.assets.update')
  def run(c):
   return commands.asset_update_run(c, actor=actor, asset_id=asset_id, b=b)
  return _idempotent(services,actor,idempotency_key,'STEWARDSHIP_ASSET_UPDATE',{'id':str(asset_id),**b.model_dump(mode='json')},run)
 except (NotFound, Refused) as e:
  raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e

class AssetStatus(BaseModel):status:Literal['GOOD','TO_REPAIR','IN_REPAIR','OUT_OF_SERVICE','LOST','DISPOSED'];reason:str=Field(min_length=3,max_length=700);location_id:UUID|None=None
@router.post('/assets/{asset_id}/status')
def asset_status(asset_id:UUID,b:AssetStatus,idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 try:
  need(actor,'inventory.assets.status.update')
  # 2026-10-30: parameters are typed (CAST … AS uuid) — an untyped NULL location made PostgreSQL fail (AmbiguousParameter, HTTP 500).
  if len(b.reason.strip())<3:raise HTTPException(422,'Motif de changement de statut trop court')
  def run(c):
   return commands.asset_status_run(c, actor=actor, asset_id=asset_id, b=b)
  return _idempotent(services,actor,idempotency_key,'STEWARDSHIP_ASSET_STATUS',{'id':str(asset_id),**b.model_dump(mode='json')},run)
 except (NotFound, Refused) as e:
  raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e
class AssetRepair(BaseModel):
 reason:str=Field(min_length=3,max_length=700)
 completed:bool=False
@router.post('/assets/{asset_id}/repairs')
def asset_repair(asset_id:UUID,b:AssetRepair,idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 try:
  need(actor,'inventory.assets.repair.record')
  if len(b.reason.strip())<3:raise HTTPException(422,'Motif de réparation trop court')
  def run(c):
   return commands.asset_repair_run(c, actor=actor, asset_id=asset_id, b=b)
  return _idempotent(services,actor,idempotency_key,'STEWARDSHIP_ASSET_REPAIR',{'id':str(asset_id),**b.model_dump(mode='json')},run)
 except (NotFound, Refused) as e:
  raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e

@router.get('/assets/{asset_id}/history')
def asset_history(asset_id:UUID,limit:int=Query(100,ge=1,le=500),offset:int=Query(0,ge=0),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 try:
  need(actor,'inventory.assets.history.read')
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
   return queries.asset_history(c, actor=actor, asset_id=asset_id, limit=limit, offset=offset)
 except (NotFound, Refused) as e:
  raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e
class CountInput(BaseModel):notes:str|None=Field(None,max_length=1000)
@router.post('/counts',status_code=201)
def count_create(b:CountInput,idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'inventory.counts.create')
 return _idempotent_create(services,actor,idempotency_key,'STEWARDSHIP_COUNT_CREATE',b.model_dump(mode='json'),lambda c:commands.count_create(c,actor,b))
class CountLine(BaseModel):item_id:UUID;counted_quantity:Decimal=Field(ge=0);reason:str|None=Field(None,max_length=700)
@router.post('/counts/{count_id}/lines')
def count_line(count_id:UUID,b:CountLine,idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 try:
  need(actor,'inventory.counts.record')
  def run(c):
   return commands.count_line_run(c, actor=actor, b=b, count_id=count_id)
  return _idempotent(services,actor,idempotency_key,'STEWARDSHIP_COUNT_LINE',{'count_id':str(count_id),**b.model_dump(mode='json')},run)
 except (NotFound, Refused) as e:
  raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e
@router.post('/counts/{count_id}/validate')
def count_validate(count_id:UUID,idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 try:
  need(actor,'inventory.counts.validate')
  def run(c):
   return commands.count_validate_run(c, actor=actor, count_id=count_id)
  return _idempotent(services,actor,idempotency_key,'STEWARDSHIP_COUNT_VALIDATE',{'count_id':str(count_id)},run)
 except (NotFound, Refused) as e:
  raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e


@router.get('/asset-types')
def asset_types(actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 try:
  if not ({'inventory.assets.read','inventory.assets.create'} & set(actor.permissions)):raise HTTPException(403,'Permission patrimoine requise')
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:return queries.asset_types(c, actor=actor)
 except (NotFound, Refused) as e:
  raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e

@router.get('/counts')
def count_list(limit:int=Query(50,ge=1,le=200),offset:int=Query(0,ge=0),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 try:
  need(actor,'inventory.counts.read')
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:return queries.count_list(c, actor=actor, limit=limit, offset=offset)
 except (NotFound, Refused) as e:
  raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e

@router.get('/counts/{count_id}')
def count_detail(count_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 try:
  need(actor,'inventory.counts.read')
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
   return queries.count_detail(c, actor=actor, count_id=count_id)
 except (NotFound, Refused) as e:
  raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e

@router.get('/stock/export.xlsx')
def stock_export(actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'inventory.stock.export_xlsx')
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
  data=PostgresStewardshipDesk(c).list_inventory_items_4({'sid':str(actor.school_id)})
 payload=workbook_bytes('Stock', ['Code','Article','Type','Unité','Quantité','Seuil faible'],[(r['code'],r['label'],r['item_kind'],r['unit'],r['quantity'],r['low_threshold']) for r in data])
 return Response(content=payload,media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename="intendance_stock.xlsx"','Cache-Control':'no-store'})

@router.get('/counts/{count_id}/export.xlsx')
def count_export(count_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'inventory.counts.export')   # Excel and PDF are aliases of the business capability
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
  head=PostgresStewardshipDesk(c).select_inventory_counts_3({'id':count_id,'sid':actor.school_id})
  if head is None:raise HTTPException(404,'Inventaire introuvable')
  data=PostgresStewardshipDesk(c).list_inventory_count_lines_2({'id':str(count_id),'sid':str(actor.school_id)})
 payload=workbook_bytes('Inventaire',['Code','Article','Unité','Théorique','Compté','Écart','Justification'],[(r['code'],r['label'],r['unit'],r['theoretical_quantity'],r['counted_quantity'],r['variance'],r['reason']) for r in data])
 return Response(content=payload,media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename="intendance_inventaire.xlsx"','Cache-Control':'no-store'})

from edusync.modules.documents.application.letterhead import load_school_identity
def _printable_table(title,headers,records,school=None):
 from edusync.modules.documents.application.letterhead import letterhead,footer_canvas
 school=school or {'name':'École'}
 stream=BytesIO()
 document=SimpleDocTemplate(stream,pagesize=landscape(A4),leftMargin=24,rightMargin=24,topMargin=24,bottomMargin=38,title=title)
 styles=getSampleStyleSheet()
 cells=[[Paragraph(escape(str(v)),styles['BodyText']) for v in headers]]
 cells.extend([[Paragraph(escape(str(v) if v is not None else ''),styles['BodyText']) for v in record] for record in records])
 width=landscape(A4)[0]-48
 table=FitTable(cells,colWidths=[width/len(headers)]*len(headers),repeatRows=1)
 table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.lightgrey),('GRID',(0,0),(-1,-1),0.3,colors.grey),('VALIGN',(0,0),(-1,-1),'TOP')]))
 document.build([*letterhead(school,width,title),table],canvasmaker=footer_canvas(school,title))
 return stream.getvalue()

@router.get('/stock/print.pdf')
def stock_print(actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'inventory.stock.sheet.print')
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
  data=PostgresStewardshipDesk(c).list_inventory_items_5({'sid':str(actor.school_id)})
  school=load_school_identity(c,actor.school_id)
 payload=_printable_table('Fiche de stock',['Code','Article','Unité','Disponible','Seuil'],[(r['code'],r['label'],r['unit'],r['quantity'],r['low_threshold']) for r in data],school)
 return Response(content=payload,media_type='application/pdf',headers={'Content-Disposition':'inline; filename="intendance_stock.pdf"','Cache-Control':'no-store'})

@router.get('/counts/{count_id}/print.pdf')
def count_print(count_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'inventory.counts.export')
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
  code=PostgresStewardshipDesk(c).select_inventory_counts_3({'id':count_id,'sid':actor.school_id})
  if code is None:raise HTTPException(404,'Inventaire introuvable')
  data=PostgresStewardshipDesk(c).list_inventory_count_lines_2({'id':str(count_id),'sid':str(actor.school_id)})
  school=load_school_identity(c,actor.school_id)
 payload=_printable_table('Inventaire '+str(code),['Code','Article','Unité','Théorique','Compté','Écart','Motif'],[(r['code'],r['label'],r['unit'],r['theoretical_quantity'],r['counted_quantity'],r['variance'],r['reason']) for r in data],school)
 return Response(content=payload,media_type='application/pdf',headers={'Content-Disposition':'inline; filename="intendance_inventaire.pdf"','Cache-Control':'no-store'})
