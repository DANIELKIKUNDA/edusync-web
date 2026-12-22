"""Read side of stewardship (lifted from the routes, architecture of 20/12/2026)."""
from __future__ import annotations

from edusync.adapters.postgres_stewardship import PostgresStewardshipDesk
from edusync.shared.application.errors import NotFound


def dashboard(c, *, actor):
    p={'sid':str(actor.school_id)}
    permissions=set(actor.permissions)
    # Enforce each permission before running its SQL query, not only on output.
    locations=PostgresStewardshipDesk(c).list_inventory_locations(p) if 'inventory.assets.read' in permissions else []
    assets=PostgresStewardshipDesk(c).list_inventory_assets(p) if 'inventory.assets.read' in permissions else []
    low=PostgresStewardshipDesk(c).list_inventory_items(p) if 'inventory.stock.low_alerts.read' in permissions else []
    sales=PostgresStewardshipDesk(c).list_school_products(p) if 'inventory.stock.read' in permissions else []
    return {'locations':locations,'assets':assets,'low_stock':low,'sale_stock':sales}


def stock(c, *, actor, limit, offset):
    p={'sid':str(actor.school_id),'limit':limit,'offset':offset}; items=PostgresStewardshipDesk(c).list_inventory_items_2(p); total=PostgresStewardshipDesk(c).count_inventory_items({'sid':str(actor.school_id)}); return {'items':items,'total':int(total),'limit':limit,'offset':offset}


def low_alerts(c, *, actor, limit, offset):
    p={'sid':str(actor.school_id),'limit':limit,'offset':offset}
    items=PostgresStewardshipDesk(c).list_inventory_items_3(p)
    total=PostgresStewardshipDesk(c).count_inventory_items_2({'sid':str(actor.school_id)})
    return {'items':items,'total':int(total),'limit':limit,'offset':offset}


def movement_list(c, *, actor, limit, offset):
    p={'sid':str(actor.school_id),'limit':limit,'offset':offset}; items=PostgresStewardshipDesk(c).list_inventory_item_movements(p); total=PostgresStewardshipDesk(c).count_inventory_item_movements({'sid':str(actor.school_id)}); return {'items':items,'total':int(total),'limit':limit,'offset':offset}


def assets(c, *, actor, limit, offset):
    p={'sid':str(actor.school_id),'limit':limit,'offset':offset}; items=PostgresStewardshipDesk(c).list_inventory_assets_2(p); total=PostgresStewardshipDesk(c).count_inventory_assets({'sid':str(actor.school_id)}); return {'items':items,'total':int(total),'limit':limit,'offset':offset}


def locations(c, *, actor, limit, offset):
    p={'sid':str(actor.school_id),'limit':limit,'offset':offset}; items=PostgresStewardshipDesk(c).list_inventory_locations_2(p); total=PostgresStewardshipDesk(c).count_inventory_locations({'sid':str(actor.school_id)}); return {'items':items,'total':int(total),'limit':limit,'offset':offset}


def sale_stock(c, *, actor):
    return {'items':PostgresStewardshipDesk(c).list_school_products_2({'sid':str(actor.school_id)})}


def asset_history(c, *, actor, asset_id, limit, offset):
    exists=PostgresStewardshipDesk(c).select_inventory_assets_4({'id':asset_id,'sid':actor.school_id})
    if not exists:raise NotFound('Bien introuvable')
    return {'items':PostgresStewardshipDesk(c).list_inventory_asset_events({'sid':str(actor.school_id),'id':str(asset_id),'limit':limit,'offset':offset})}


def asset_types(c, *, actor):
    return {'items':PostgresStewardshipDesk(c).list_inventory_asset_types({'sid':str(actor.school_id)})}


def count_list(c, *, actor, limit, offset):
    return {'items':PostgresStewardshipDesk(c).list_inventory_counts({'sid':str(actor.school_id),'limit':limit,'offset':offset}), 'limit':limit,'offset':offset}


def count_detail(c, *, actor, count_id):
    head=PostgresStewardshipDesk(c).select_inventory_counts_2({'id':count_id,'sid':actor.school_id})
    if not head:raise NotFound('Inventaire introuvable')
    lines=PostgresStewardshipDesk(c).list_inventory_count_lines({'id':str(count_id),'sid':str(actor.school_id)})
    return {'count':dict(head),'items':lines}
