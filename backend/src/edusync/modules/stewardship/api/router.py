from decimal import Decimal
from typing import Literal
from uuid import UUID
from fastapi import APIRouter,Depends,Header,HTTPException,Query,Response
from edusync.modules.stewardship.application.commands import AssetHandler, CountHandler, ItemCard, NewAsset, NewItem, StockHandler, StockMovement
from edusync.modules.stewardship.application.queries import StewardshipQueries
from edusync.shared.application.errors import NotFound, Refused
from edusync.shared.domain.errors import RuleViolation
from edusync.modules.stewardship.domain.rules import movement_delta
from edusync.adapters.documents.stewardship import printable_table, workbook_bytes
from edusync.adapters.postgres_repositories import PostgresAuditRepository
from edusync.adapters.postgres_school_identity import load_school_identity
from edusync.adapters.postgres_stewardship import PostgresStewardshipDesk, PostgresStewardshipReads
from pydantic import BaseModel,Field
from edusync.bootstrap.dependencies import get_services,require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.shared.application.context import ActorContext
from edusync.shared.application.idempotency import IdempotentExecutor
from edusync.shared.domain.concurrency import IdempotencyConflict, IdempotencyInProgress
from edusync.adapters.postgres_idempotency import PostgresIdempotencyRepository
router=APIRouter(tags=['Intendance'])
def _stock(c,actor):return StockHandler(PostgresStewardshipDesk(c,actor.school_id,actor.user_id),PostgresAuditRepository(c),actor)
def _assets(c,actor):return AssetHandler(PostgresStewardshipDesk(c,actor.school_id,actor.user_id))
def _counts(c,actor):return CountHandler(PostgresStewardshipDesk(c,actor.school_id,actor.user_id))
def _reads(c,actor):return StewardshipQueries(PostgresStewardshipReads(c,actor.school_id))
def need(a,c):
 try:a.require(c)
 except PermissionError as e:raise HTTPException(403,str(e)) from e
def _found(read):
 try:return read()
 except NotFound as e:raise HTTPException(404,str(e)) from e
@router.get('/dashboard')
def dashboard(actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 try:
  if not ({'inventory.stock.read','inventory.assets.read','inventory.counts.read','inventory.stock.low_alerts.read'} & set(actor.permissions)): raise HTTPException(403,'Permission Intendance requise')
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
   return _reads(c,actor).dashboard(actor.permissions)
 except (NotFound, Refused) as e:
  raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e

def _letterhead(conn,school_id):
 """What a printed page shows of the school (name, address, contacts, motto): never its storage keys."""
 identity=load_school_identity(conn,school_id)
 return {k:identity.get(k) for k in ('name','address','city','province','phone','email','motto')}
@router.get('/stock')
def stock(limit:int=Query(100,ge=1,le=500),offset:int=Query(0,ge=0),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 try:
  need(actor,'inventory.stock.read')
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
   # the letterhead of the stock sheet the device draws without network (31/12/2026)
   return {**_reads(c,actor).stock(limit,offset),'school':_letterhead(c,actor.school_id)}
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
   return 201,_stock(c,actor).create_item(NewItem(**b.model_dump()))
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
   return _stock(c,actor).update_item(item_id,ItemCard(**b.model_dump()),if_match)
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
     payload=b.model_dump(mode='json'),school_id=str(actor.school_id),actor_user_id=str(actor.user_id),action=lambda:(201,_stock(c,actor).move(StockMovement(b.item_id,b.movement_type,delta,b.reason,b.destination,b.reference)))).body
 except (IdempotencyConflict,IdempotencyInProgress) as e:raise HTTPException(409,str(e)) from e
@router.get('/stock/low-alerts')
def low_alerts(limit:int=Query(100,ge=1,le=500),offset:int=Query(0,ge=0),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 """Active consumables at or under their alert threshold (a threshold of 0 alerts only on a stock-out)."""
 try:
  need(actor,'inventory.stock.low_alerts.read')
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
   return _reads(c,actor).low_alerts(limit,offset)
 except (NotFound, Refused) as e:
  raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e
@router.get('/stock/movements')
def movement_list(limit:int=Query(100,ge=1,le=500),offset:int=Query(0,ge=0),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 try:
  need(actor,'inventory.stock.movements.read')
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:return _reads(c,actor).movements(limit,offset)
 except (NotFound, Refused) as e:
  raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e
@router.get('/assets')
def assets(limit:int=Query(100,ge=1,le=500),offset:int=Query(0,ge=0),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 try:
  need(actor,'inventory.assets.read')
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:return _reads(c,actor).assets(limit,offset)
 except (NotFound, Refused) as e:
  raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e
@router.get('/locations')
def locations(limit:int=Query(100,ge=1,le=500),offset:int=Query(0,ge=0),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 try:
  need(actor,'inventory.assets.read')
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:return _reads(c,actor).locations(limit,offset)
 except (NotFound, Refused) as e:
  raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e
@router.get('/sale-stock')
def sale_stock(actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 try:
  need(actor,'inventory.stock.read')
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:return _reads(c,actor).sale_stock()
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
 return _idempotent_create(services,actor,idempotency_key,'STEWARDSHIP_ASSET_CREATE',b.model_dump(mode='json'),lambda c:_assets(c,actor).create(NewAsset(**b.model_dump())))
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
   return _assets(c,actor).edit(asset_id,**b.model_dump())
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
   return _assets(c,actor).change_status(asset_id,**b.model_dump())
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
   return _assets(c,actor).record_repair(asset_id,**b.model_dump())
  return _idempotent(services,actor,idempotency_key,'STEWARDSHIP_ASSET_REPAIR',{'id':str(asset_id),**b.model_dump(mode='json')},run)
 except (NotFound, Refused) as e:
  raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e

@router.get('/assets/{asset_id}/history')
def asset_history(asset_id:UUID,limit:int=Query(100,ge=1,le=500),offset:int=Query(0,ge=0),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 try:
  need(actor,'inventory.assets.history.read')
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
   return _reads(c,actor).asset_history(asset_id,limit,offset)
 except (NotFound, Refused) as e:
  raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e
class CountInput(BaseModel):notes:str|None=Field(None,max_length=1000)
@router.post('/counts',status_code=201)
def count_create(b:CountInput,idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'inventory.counts.create')
 return _idempotent_create(services,actor,idempotency_key,'STEWARDSHIP_COUNT_CREATE',b.model_dump(mode='json'),lambda c:_counts(c,actor).open(b.notes))
class CountLine(BaseModel):item_id:UUID;counted_quantity:Decimal=Field(ge=0);reason:str|None=Field(None,max_length=700)
@router.post('/counts/{count_id}/lines')
def count_line(count_id:UUID,b:CountLine,idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 try:
  need(actor,'inventory.counts.record')
  def run(c):
   return _counts(c,actor).write_line(count_id,item_id=b.item_id,counted=b.counted_quantity,reason=b.reason)
  return _idempotent(services,actor,idempotency_key,'STEWARDSHIP_COUNT_LINE',{'count_id':str(count_id),**b.model_dump(mode='json')},run)
 except (NotFound, Refused) as e:
  raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e
@router.post('/counts/{count_id}/validate')
def count_validate(count_id:UUID,idempotency_key:str|None=Header(None,alias='Idempotency-Key'),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 try:
  need(actor,'inventory.counts.validate')
  def run(c):
   return _counts(c,actor).validate(count_id)
  return _idempotent(services,actor,idempotency_key,'STEWARDSHIP_COUNT_VALIDATE',{'count_id':str(count_id)},run)
 except (NotFound, Refused) as e:
  raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e


@router.get('/asset-types')
def asset_types(actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 try:
  if not ({'inventory.assets.read','inventory.assets.create'} & set(actor.permissions)):raise HTTPException(403,'Permission patrimoine requise')
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:return _reads(c,actor).asset_types()
 except (NotFound, Refused) as e:
  raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e

@router.get('/counts')
def count_list(limit:int=Query(50,ge=1,le=200),offset:int=Query(0,ge=0),actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 try:
  need(actor,'inventory.counts.read')
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:return _reads(c,actor).counts(limit,offset)
 except (NotFound, Refused) as e:
  raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e

@router.get('/counts/{count_id}')
def count_detail(count_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 try:
  need(actor,'inventory.counts.read')
  with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
   return _reads(c,actor).count(count_id)
 except (NotFound, Refused) as e:
  raise HTTPException(404 if isinstance(e, NotFound) else e.status, str(e)) from e

@router.get('/stock/export.xlsx')
def stock_export(actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'inventory.stock.export_xlsx')
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
  data=_reads(c,actor).stock_sheet()
 payload=workbook_bytes('Stock', ['Code','Article','Type','Unité','Quantité','Seuil faible'],[(r['code'],r['label'],r['item_kind'],r['unit'],r['quantity'],r['low_threshold']) for r in data])
 return Response(content=payload,media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename="intendance_stock.xlsx"','Cache-Control':'no-store'})

@router.get('/counts/{count_id}/export.xlsx')
def count_export(count_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'inventory.counts.export')   # Excel and PDF are aliases of the business capability
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
  data=_found(lambda:_reads(c,actor).count(count_id))['items']
 payload=workbook_bytes('Inventaire',['Code','Article','Unité','Théorique','Compté','Écart','Justification'],[(r['item_code'],r['item_label'],r['unit'],r['theoretical_quantity'],r['counted_quantity'],r['variance'],r['reason']) for r in data])
 return Response(content=payload,media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename="intendance_inventaire.xlsx"','Cache-Control':'no-store'})

@router.get('/stock/print.pdf')
def stock_print(actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'inventory.stock.sheet.print')
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
  data=_reads(c,actor).stock_sheet()
  school=load_school_identity(c,actor.school_id)
 payload=printable_table('Fiche de stock',['Code','Article','Unité','Disponible','Seuil'],[(r['code'],r['label'],r['unit'],r['quantity'],r['low_threshold']) for r in data],school)
 return Response(content=payload,media_type='application/pdf',headers={'Content-Disposition':'inline; filename="intendance_stock.pdf"','Cache-Control':'no-store'})

@router.get('/counts/{count_id}/print.pdf')
def count_print(count_id:UUID,actor:ActorContext=Depends(require_school_actor),services:AppServices=Depends(get_services)):
 need(actor,'inventory.counts.export')
 with services.tenant_db.tenant_transaction(school_id=actor.school_id,user_id=actor.user_id) as c:
  found=_found(lambda:_reads(c,actor).count(count_id));code,data=found['count']['code'],found['items']
  school=load_school_identity(c,actor.school_id)
 payload=printable_table('Inventaire '+str(code),['Code','Article','Unité','Théorique','Compté','Écart','Motif'],[(r['item_code'],r['item_label'],r['unit'],r['theoretical_quantity'],r['counted_quantity'],r['variance'],r['reason']) for r in data],school)
 return Response(content=payload,media_type='application/pdf',headers={'Content-Disposition':'inline; filename="intendance_inventaire.pdf"','Cache-Control':'no-store'})
