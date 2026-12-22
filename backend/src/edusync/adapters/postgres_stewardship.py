"""SQL of router.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text



class PostgresStewardshipDesk:
    def __init__(self, connection):
        self.connection = connection

    def count_inventory_items(self, params):
        return self.connection.execute(text("SELECT count(*) FROM inventory_items i WHERE i.school_id=:sid AND i.enabled"), params).scalar_one()

    def select_inventory_items(self, params):
        return self.connection.execute(text('SELECT 1 FROM inventory_items WHERE school_id=:sid AND upper(code)=:c'), params).first()

    def select_inventory_locations(self, params):
        return self.connection.execute(text('SELECT 1 FROM inventory_locations WHERE id=:l AND school_id=:sid'), params).first()

    def insert_inventory_items(self, params):
        return self.connection.execute(text("INSERT INTO inventory_items(school_id,code,label,item_kind,unit,low_threshold,location_id) VALUES(:sid,:c,:l,'CONSUMABLE',:u,:t,:loc) RETURNING id,code,label,unit,quantity,low_threshold,version"), params).mappings().one()

    def select_inventory_items_2(self, params):
        return self.connection.execute(text('SELECT version FROM inventory_items WHERE id=:id AND school_id=:sid FOR UPDATE'), params).scalar_one_or_none()

    def select_inventory_locations_2(self, params):
        return self.connection.execute(text('SELECT 1 FROM inventory_locations WHERE id=:id AND school_id=:sid'), params).first()

    def update_inventory_items(self, params):
        return self.connection.execute(text('UPDATE inventory_items SET label=:l,unit=:u,low_threshold=:t,location_id=:loc,enabled=:e,version=version+1,updated_at=now() WHERE id=:id AND school_id=:sid RETURNING id,code,label,unit,quantity,low_threshold,enabled,version'), params).mappings().one()

    def select_inventory_items_3(self, params):
        return self.connection.execute(text('SELECT quantity FROM inventory_items WHERE id=:id AND school_id=:sid AND enabled FOR UPDATE'), params).scalar_one_or_none()

    def update_inventory_items_2(self, params):
        return self.connection.execute(text('UPDATE inventory_items SET quantity=quantity+:d,version=version+1,updated_at=now() WHERE id=:id AND school_id=:sid'), params)

    def insert_inventory_item_movements(self, params):
        return self.connection.execute(text("INSERT INTO inventory_item_movements(school_id,item_id,movement_type,quantity_delta,reason,destination,reference,actor_user_id) VALUES(:sid,:id,:t,:d,:r,:dest,:ref,:uid)"), params)

    def count_inventory_items_2(self, params):
        return self.connection.execute(text('SELECT count(*) FROM inventory_items WHERE school_id=:sid AND enabled AND quantity<=low_threshold'), params).scalar_one()

    def count_inventory_item_movements(self, params):
        return self.connection.execute(text("SELECT count(*) FROM inventory_item_movements WHERE school_id=:sid"), params).scalar_one()

    def count_inventory_assets(self, params):
        return self.connection.execute(text("SELECT count(*) FROM inventory_assets WHERE school_id=:sid"), params).scalar_one()

    def count_inventory_locations(self, params):
        return self.connection.execute(text("SELECT count(*) FROM inventory_locations WHERE school_id=:sid"), params).scalar_one()

    def select_inventory_asset_types(self, params):
        return self.connection.execute(text('SELECT 1 FROM inventory_asset_types WHERE id=:id AND school_id=:sid AND enabled'), params).first()

    def insert_inventory_assets(self, params):
        return self.connection.execute(text("INSERT INTO inventory_assets(school_id,asset_type_id,asset_tag,quantity,location_id,status,notes) VALUES(:sid,:t,:tag,:q,:loc,:st,:n) RETURNING id"), params).scalar_one()

    def insert_inventory_asset_events(self, params):
        return self.connection.execute(text("INSERT INTO inventory_asset_events(school_id,asset_id,event_type,to_status,to_location_id,reason,actor_user_id) VALUES(:sid,:id,'CREATE',:st,:loc,'Création du bien',:uid)"), params)

    def select_inventory_assets(self, params):
        return self.connection.execute(text('SELECT version,asset_tag,notes,quantity,status FROM inventory_assets WHERE id=:id AND school_id=:sid FOR UPDATE'), params).mappings().first()

    def update_inventory_assets(self, params):
        return self.connection.execute(text('UPDATE inventory_assets SET asset_tag=:tag,notes=:notes,quantity=:q,version=version+1,updated_at=now() WHERE id=:id AND school_id=:sid RETURNING version'), params).scalar_one()

    def insert_inventory_asset_events_2(self, params):
        return self.connection.execute(text("INSERT INTO inventory_asset_events(school_id,asset_id,event_type,reason,actor_user_id) VALUES(:sid,:id,'UPDATE',:reason,:uid)"), params)

    def select_inventory_assets_2(self, params):
        return self.connection.execute(text("SELECT status,location_id FROM inventory_assets WHERE id=:id AND school_id=:sid FOR UPDATE"), params).mappings().first()

    def update_inventory_assets_2(self, params):
        return self.connection.execute(text("UPDATE inventory_assets SET status=:st,location_id=coalesce(CAST(:loc AS uuid),location_id),version=version+1,updated_at=now() WHERE id=:id AND school_id=:sid"), params)

    def insert_inventory_asset_events_3(self, params):
        return self.connection.execute(text("INSERT INTO inventory_asset_events(school_id,asset_id,event_type,from_status,to_status,from_location_id,to_location_id,reason,actor_user_id) VALUES(:sid,:id,'STATUS',:fs,:ts,CAST(:fl AS uuid),coalesce(CAST(:tl AS uuid),CAST(:fl AS uuid)),:r,:uid)"), params)

    def select_inventory_assets_3(self, params):
        return self.connection.execute(text('SELECT status,location_id FROM inventory_assets WHERE id=:id AND school_id=:sid FOR UPDATE'), params).mappings().first()

    def update_inventory_assets_3(self, params):
        return self.connection.execute(text('UPDATE inventory_assets SET status=:st,version=version+1,updated_at=now() WHERE id=:id AND school_id=:sid'), params)

    def insert_inventory_asset_events_4(self, params):
        return self.connection.execute(text("INSERT INTO inventory_asset_events(school_id,asset_id,event_type,from_status,to_status,from_location_id,to_location_id,reason,actor_user_id) VALUES(:sid,:id,'REPAIR',:fs,:ts,:loc,:loc,:r,:uid)"), params)

    def select_inventory_assets_4(self, params):
        return self.connection.execute(text('SELECT 1 FROM inventory_assets WHERE id=:id AND school_id=:sid'), params).first()

    def insert_inventory_counts(self, params):
        return self.connection.execute(text("INSERT INTO inventory_counts(school_id,code,counted_on,status,notes,created_by_user_id) VALUES(:sid,'INV-'||to_char(clock_timestamp(),'YYYYMMDD-HH24MISSMS'),current_date,'DRAFT',:n,:uid) RETURNING id"), params).scalar_one()

    def select_inventory_counts(self, params):
        return self.connection.execute(text("SELECT status FROM inventory_counts WHERE id=:cid AND school_id=:sid FOR UPDATE"), params).scalar_one_or_none()

    def select_inventory_items_4(self, params):
        return self.connection.execute(text("SELECT quantity FROM inventory_items WHERE id=:id AND school_id=:sid AND enabled FOR UPDATE"), params).scalar_one_or_none()

    def insert_inventory_count_lines(self, params):
        return self.connection.execute(text("INSERT INTO inventory_count_lines(count_id,school_id,item_id,theoretical_quantity,counted_quantity,reason) VALUES(:cid,:sid,:iid,:t,:c,:r) ON CONFLICT(count_id,item_id) DO UPDATE SET counted_quantity=excluded.counted_quantity,reason=excluded.reason"), params)

    def select_inventory_count_lines(self, params):
        return self.connection.execute(text("SELECT item_id,theoretical_quantity,counted_quantity,reason FROM inventory_count_lines WHERE count_id=:cid AND school_id=:sid ORDER BY item_id"), params).mappings().all()

    def update_inventory_items_3(self, params):
        return self.connection.execute(text("UPDATE inventory_items SET quantity=quantity+:d,version=version+1,updated_at=now() WHERE id=:id AND school_id=:sid"), params)

    def insert_inventory_item_movements_2(self, params):
        return self.connection.execute(text("INSERT INTO inventory_item_movements(school_id,item_id,movement_type,quantity_delta,reason,reference,actor_user_id) VALUES(:sid,:id,'COUNT_ADJUSTMENT',:d,:r,:ref,:uid)"), params)

    def update_inventory_counts(self, params):
        return self.connection.execute(text("UPDATE inventory_counts SET status='VALIDATED',validated_by_user_id=:uid,validated_at=now() WHERE id=:cid AND school_id=:sid AND status='DRAFT'"), params)

    def select_inventory_counts_2(self, params):
        return self.connection.execute(text("SELECT id,code,counted_on,status,notes,created_at,validated_at FROM inventory_counts WHERE id=:id AND school_id=:sid"), params).mappings().first()

    def select_inventory_counts_3(self, params):
        return self.connection.execute(text('SELECT code FROM inventory_counts WHERE id=:id AND school_id=:sid'), params).scalar_one_or_none()

    def list_inventory_locations(self, params):
        r = self.connection.execute(text("SELECT status,count(*) n FROM inventory_locations WHERE school_id=:sid GROUP BY status"), params)
        return [dict(x._mapping) for x in r]

    def list_inventory_assets(self, params):
        r = self.connection.execute(text("SELECT status,coalesce(sum(quantity),0) n FROM inventory_assets WHERE school_id=:sid GROUP BY status"), params)
        return [dict(x._mapping) for x in r]

    def list_inventory_items(self, params):
        r = self.connection.execute(text("SELECT id,code,label,unit,quantity,low_threshold FROM inventory_items WHERE school_id=:sid AND enabled AND quantity<=low_threshold ORDER BY quantity, label LIMIT 12"), params)
        return [dict(x._mapping) for x in r]

    def list_school_products(self, params):
        r = self.connection.execute(text("SELECT p.id,p.code,p.label,p.currency,p.unit_price,coalesce(s.quantity,0) quantity,coalesce(s.low_threshold,0) low_threshold FROM school_products p LEFT JOIN inventory_stock s ON s.school_id=p.school_id AND s.product_id=p.id WHERE p.school_id=:sid AND p.enabled AND p.stock_tracking ORDER BY p.label"), params)
        return [dict(x._mapping) for x in r]

    def list_inventory_items_2(self, params):
        r = self.connection.execute(text("SELECT i.*,l.label location_label FROM inventory_items i LEFT JOIN inventory_locations l ON l.id=i.location_id AND l.school_id=i.school_id WHERE i.school_id=:sid AND i.enabled ORDER BY i.item_kind,i.label LIMIT :limit OFFSET :offset"), params)
        return [dict(x._mapping) for x in r]

    def list_inventory_items_3(self, params):
        r = self.connection.execute(text("SELECT i.id,i.code,i.label,i.unit,i.quantity,i.low_threshold,(i.quantity<=0) out_of_stock,l.label location_label FROM inventory_items i LEFT JOIN inventory_locations l ON l.id=i.location_id AND l.school_id=i.school_id WHERE i.school_id=:sid AND i.enabled AND i.quantity<=i.low_threshold ORDER BY (i.quantity<=0) DESC,i.quantity,i.label LIMIT :limit OFFSET :offset"), params)
        return [dict(x._mapping) for x in r]

    def list_inventory_item_movements(self, params):
        r = self.connection.execute(text("SELECT m.*,i.label item_label,i.unit FROM inventory_item_movements m JOIN inventory_items i ON i.id=m.item_id AND i.school_id=m.school_id WHERE m.school_id=:sid ORDER BY m.created_at DESC LIMIT :limit OFFSET :offset"), params)
        return [dict(x._mapping) for x in r]

    def list_inventory_assets_2(self, params):
        r = self.connection.execute(text("SELECT a.*,t.label asset_type,l.label location_label FROM inventory_assets a JOIN inventory_asset_types t ON t.id=a.asset_type_id AND t.school_id=a.school_id LEFT JOIN inventory_locations l ON l.id=a.location_id AND l.school_id=a.school_id WHERE a.school_id=:sid ORDER BY t.label,l.label LIMIT :limit OFFSET :offset"), params)
        return [dict(x._mapping) for x in r]

    def list_inventory_locations_2(self, params):
        r = self.connection.execute(text("SELECT * FROM inventory_locations WHERE school_id=:sid ORDER BY label LIMIT :limit OFFSET :offset"), params)
        return [dict(x._mapping) for x in r]

    def list_school_products_2(self, params):
        r = self.connection.execute(text("SELECT p.id,p.code,p.label,p.currency,p.unit_price,p.version,coalesce(s.quantity,0) quantity,coalesce(s.low_threshold,0) low_threshold FROM school_products p LEFT JOIN inventory_stock s ON s.school_id=p.school_id AND s.product_id=p.id WHERE p.school_id=:sid AND p.enabled AND p.stock_tracking ORDER BY p.label"), params)
        return [dict(x._mapping) for x in r]

    def list_inventory_asset_events(self, params):
        r = self.connection.execute(text("SELECT * FROM inventory_asset_events WHERE school_id=:sid AND asset_id=:id ORDER BY created_at DESC,id DESC LIMIT :limit OFFSET :offset"), params)
        return [dict(x._mapping) for x in r]

    def list_inventory_asset_types(self, params):
        r = self.connection.execute(text("SELECT id,code,label,unit,enabled FROM inventory_asset_types WHERE school_id=:sid AND enabled ORDER BY label"), params)
        return [dict(x._mapping) for x in r]

    def list_inventory_counts(self, params):
        r = self.connection.execute(text("SELECT c.id,c.code,c.counted_on,c.status,c.notes,c.created_at,c.validated_at,count(l.id) line_count,coalesce(sum(abs(l.counted_quantity-l.theoretical_quantity)),0) total_variance FROM inventory_counts c LEFT JOIN inventory_count_lines l ON l.count_id=c.id AND l.school_id=c.school_id WHERE c.school_id=:sid GROUP BY c.id ORDER BY c.created_at DESC LIMIT :limit OFFSET :offset"), params)
        return [dict(x._mapping) for x in r]

    def list_inventory_count_lines(self, params):
        r = self.connection.execute(text("SELECT l.*,i.code item_code,i.label item_label,i.unit,(l.counted_quantity-l.theoretical_quantity) variance FROM inventory_count_lines l JOIN inventory_items i ON i.id=l.item_id AND i.school_id=l.school_id WHERE l.count_id=:id AND l.school_id=:sid ORDER BY i.label"), params)
        return [dict(x._mapping) for x in r]

    def list_inventory_items_4(self, params):
        r = self.connection.execute(text("SELECT code,label,item_kind,unit,quantity,low_threshold FROM inventory_items WHERE school_id=:sid AND enabled ORDER BY label,code"), params)
        return [dict(x._mapping) for x in r]

    def list_inventory_count_lines_2(self, params):
        r = self.connection.execute(text("SELECT i.code,i.label,i.unit,l.theoretical_quantity,l.counted_quantity,(l.counted_quantity-l.theoretical_quantity) variance,l.reason FROM inventory_count_lines l JOIN inventory_items i ON i.id=l.item_id AND i.school_id=l.school_id WHERE l.count_id=:id AND l.school_id=:sid ORDER BY i.label"), params)
        return [dict(x._mapping) for x in r]

    def list_inventory_items_5(self, params):
        r = self.connection.execute(text("SELECT code,label,unit,quantity,low_threshold FROM inventory_items WHERE school_id=:sid AND enabled ORDER BY label,code"), params)
        return [dict(x._mapping) for x in r]
