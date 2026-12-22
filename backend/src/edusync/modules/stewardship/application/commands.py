"""Write side of stewardship (lifted from the routes, architecture of 20/12/2026)."""
from __future__ import annotations

from decimal import Decimal
from edusync.adapters.postgres_stewardship import PostgresStewardshipDesk
from edusync.modules.stewardship.domain import rules
from edusync.shared.application.errors import NotFound, Refused


def _audit_item(c,actor,action,item_id,data):
 from edusync.adapters.postgres_repositories import PostgresAuditRepository
 from edusync.modules.audit.domain.audit import AuditRecord
 PostgresAuditRepository(c).append(AuditRecord(action=action,entity_type='inventory_item',entity_id=item_id,actor_user_id=actor.user_id,membership_id=actor.membership_id,school_id=actor.school_id,source=actor.source,new_data={k:str(v) if v is not None else None for k,v in data.items()}))


def create_item_action(c, *, actor, b):
    code=b.code.strip().upper()
    if PostgresStewardshipDesk(c).select_inventory_items({'sid':str(actor.school_id),'c':code}):raise Refused('Ce code article existe déjà', 409)
    if b.location_id and not PostgresStewardshipDesk(c).select_inventory_locations({'l':str(b.location_id),'sid':str(actor.school_id)}):raise NotFound('Local introuvable')
    row=PostgresStewardshipDesk(c).insert_inventory_items({'sid':str(actor.school_id),'c':code,'l':b.label.strip(),'u':b.unit.strip(),'t':b.low_threshold,'loc':str(b.location_id) if b.location_id else None})
    out={k:(str(v) if not isinstance(v,(int,str)) else v) for k,v in dict(row).items()}
    _audit_item(c,actor,'INVENTORY_ITEM_CREATED',row['id'],out);return 201,out


def update_item_run(c, *, actor, b, if_match, item_id):
    cur=PostgresStewardshipDesk(c).select_inventory_items_2({'id':str(item_id),'sid':str(actor.school_id)})
    if cur is None:raise NotFound('Article introuvable')
    rules.same_version(cur, if_match, 'Article modifié par un autre utilisateur : rechargez')
    if b.location_id and not PostgresStewardshipDesk(c).select_inventory_locations_2({'id':b.location_id,'sid':actor.school_id}):raise NotFound('Local introuvable')
    row=PostgresStewardshipDesk(c).update_inventory_items({'l':b.label.strip(),'u':b.unit.strip(),'t':b.low_threshold,'loc':str(b.location_id) if b.location_id else None,'e':b.enabled,'id':str(item_id),'sid':str(actor.school_id)})
    out={k:(str(v) if not isinstance(v,(int,str,bool)) else v) for k,v in dict(row).items()}
    _audit_item(c,actor,'INVENTORY_ITEM_UPDATED',item_id,out);return out


def asset_update_run(c, *, actor, asset_id, b):
    old=PostgresStewardshipDesk(c).select_inventory_assets({'id':asset_id,'sid':actor.school_id})
    if not old:raise NotFound('Bien introuvable')
    rules.editable_asset(old['status'])
    rules.same_version(int(old['version']), b.version, 'Fiche modifiée entre-temps : actualisez les données')
    if rules.edit_changes_nothing(old, tag=b.tag, notes=b.notes, quantity=b.quantity):return {'ok':True,'version':b.version}
    version=PostgresStewardshipDesk(c).update_inventory_assets({'tag':b.tag,'notes':b.notes,'q':b.quantity,'id':asset_id,'sid':actor.school_id})
    PostgresStewardshipDesk(c).insert_inventory_asset_events_2({'sid':actor.school_id,'id':asset_id,'reason':'Modification de la fiche patrimoniale (référence, quantité ou observations)','uid':actor.user_id})
    return {'ok':True,'version':version}


def asset_status_run(c, *, actor, asset_id, b):
    old=PostgresStewardshipDesk(c).select_inventory_assets_2({'id':asset_id,'sid':actor.school_id})
    if not old:raise NotFound('Bien introuvable')
    rules.editable_asset(old['status'], 'Un bien sorti du patrimoine ne peut plus changer de statut ou de local')
    if b.location_id and not PostgresStewardshipDesk(c).select_inventory_locations_2({'id':b.location_id,'sid':actor.school_id}):raise NotFound('Local introuvable')
    if rules.status_change_changes_nothing(old, status=b.status, location_id=b.location_id):return {'ok':True,'unchanged':True}
    PostgresStewardshipDesk(c).update_inventory_assets_2({'st':b.status,'loc':b.location_id,'id':asset_id,'sid':actor.school_id});PostgresStewardshipDesk(c).insert_inventory_asset_events_3({'sid':actor.school_id,'id':asset_id,'fs':old['status'],'ts':b.status,'fl':old['location_id'],'tl':b.location_id,'r':b.reason,'uid':actor.user_id});return {'ok':True}


def asset_repair_run(c, *, actor, asset_id, b):
    old=PostgresStewardshipDesk(c).select_inventory_assets_3({'id':asset_id,'sid':actor.school_id})
    if not old:raise NotFound('Bien introuvable')
    status=rules.repair_target(old['status'], completed=b.completed)
    PostgresStewardshipDesk(c).update_inventory_assets_3({'st':status,'id':asset_id,'sid':actor.school_id})
    PostgresStewardshipDesk(c).insert_inventory_asset_events_4({'sid':actor.school_id,'id':asset_id,'fs':old['status'],'ts':status,'loc':old['location_id'],'r':b.reason.strip(),'uid':actor.user_id})
    return {'ok':True,'status':status}


def count_line_run(c, *, actor, b, count_id):
    state=PostgresStewardshipDesk(c).select_inventory_counts({'cid':count_id,'sid':actor.school_id})
    if state is None:raise NotFound('Inventaire introuvable')
    rules.open_count(state)
    theoretical=PostgresStewardshipDesk(c).select_inventory_items_4({'id':b.item_id,'sid':actor.school_id})
    if theoretical is None:raise NotFound('Article introuvable')
    rules.justified_variance(b.counted_quantity, theoretical, b.reason)
    PostgresStewardshipDesk(c).insert_inventory_count_lines({'cid':count_id,'sid':actor.school_id,'iid':b.item_id,'t':theoretical,'c':b.counted_quantity,'r':b.reason});return {'variance':str(b.counted_quantity-Decimal(str(theoretical)))}


def count_validate_run(c, *, actor, count_id):
    state=PostgresStewardshipDesk(c).select_inventory_counts({'cid':count_id,'sid':actor.school_id})
    if state is None:raise NotFound('Inventaire introuvable')
    rules.open_count(state, 'Cet inventaire est déjà validé')
    lines=PostgresStewardshipDesk(c).select_inventory_count_lines({'cid':count_id,'sid':actor.school_id})
    rules.something_counted(lines)
    for x in lines:
     delta=rules.justified_variance(x['counted_quantity'], x['theoretical_quantity'], x['reason'])
     if delta:
      # Apply the variance observed at count time to the CURRENT stock: movements recorded between counting
      # and validation are preserved, and the movement ledger keeps summing to the quantity.
      current=PostgresStewardshipDesk(c).select_inventory_items_4({'id':x['item_id'],'sid':actor.school_id})
      if current is None:raise Refused('Article désactivé ou introuvable : inventaire à revoir', 409)
      rules.stock_after(current, delta, message='Écart incompatible avec le stock actuel : recomptez cet article')
      PostgresStewardshipDesk(c).update_inventory_items_3({'d':delta,'id':x['item_id'],'sid':actor.school_id});PostgresStewardshipDesk(c).insert_inventory_item_movements_2({'sid':actor.school_id,'id':x['item_id'],'d':delta,'r':x['reason'],'ref':str(count_id),'uid':actor.user_id})
    PostgresStewardshipDesk(c).update_inventory_counts({'uid':actor.user_id,'cid':count_id,'sid':actor.school_id});return {'status':'VALIDATED'}


def apply_movement(c,actor,b,delta):
  cur=PostgresStewardshipDesk(c).select_inventory_items_3({'id':str(b.item_id),'sid':str(actor.school_id)})
  if cur is None:raise NotFound('Article introuvable')
  after=rules.stock_after(cur, delta)
  PostgresStewardshipDesk(c).update_inventory_items_2({'d':delta,'id':str(b.item_id),'sid':str(actor.school_id)})
  PostgresStewardshipDesk(c).insert_inventory_item_movements({'sid':str(actor.school_id),'id':str(b.item_id),'t':b.movement_type,'d':delta,'r':b.reason,'dest':b.destination,'ref':b.reference,'uid':str(actor.user_id)})
  return {'ok':True,'quantity':str(after)}


def asset_create(c,actor,b):
 if not PostgresStewardshipDesk(c).select_inventory_asset_types({'id':b.asset_type_id,'sid':actor.school_id}):raise NotFound('Type de bien introuvable')
 if b.location_id and not PostgresStewardshipDesk(c).select_inventory_locations_2({'id':b.location_id,'sid':actor.school_id}):raise NotFound('Local introuvable')
 aid=PostgresStewardshipDesk(c).insert_inventory_assets({'sid':actor.school_id,'t':b.asset_type_id,'tag':b.tag,'q':b.quantity,'loc':b.location_id,'st':b.status,'n':b.notes});PostgresStewardshipDesk(c).insert_inventory_asset_events({'sid':actor.school_id,'id':aid,'st':b.status,'loc':b.location_id,'uid':actor.user_id});return {'id':str(aid)}


def count_create(c,actor,b):
 cid=PostgresStewardshipDesk(c).insert_inventory_counts({'sid':actor.school_id,'n':b.notes,'uid':actor.user_id});return {'id':str(cid)}
