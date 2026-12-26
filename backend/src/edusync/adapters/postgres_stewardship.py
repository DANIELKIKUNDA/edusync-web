"""The books of the stewardship on PostgreSQL: one school, one person working in it."""
from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import text


class PostgresStewardshipDesk:
    def __init__(self, connection, school_id: UUID, user_id: UUID | None = None):
        self.connection, self.school_id, self.user_id = connection, school_id, user_id

    def _run(self, sql: str, **params: Any):
        return self.connection.execute(text(sql), {"sid": self.school_id, **params})

    def _rows(self, sql: str, **params: Any) -> list[dict[str, Any]]:
        return [dict(r) for r in self._run(sql, **params).mappings()]

    # --- stock -------------------------------------------------------------------------------------------------------
    def location_exists(self, location_id):
        return self._run('SELECT 1 FROM inventory_locations WHERE id=:id AND school_id=:sid', id=location_id).first() is not None

    def code_taken(self, code):
        return self._run('SELECT 1 FROM inventory_items WHERE school_id=:sid AND upper(code)=:c', c=code).first() is not None

    def add_item(self, *, code, label, unit, low_threshold, location_id):
        return dict(self._run("INSERT INTO inventory_items(school_id,code,label,item_kind,unit,low_threshold,location_id) VALUES(:sid,:c,:l,'CONSUMABLE',:u,:t,:loc) RETURNING id,code,label,unit,quantity,low_threshold,version",
                              c=code, l=label, u=unit, t=low_threshold, loc=location_id).mappings().one())

    def item_version(self, item_id):
        return self._run('SELECT version FROM inventory_items WHERE id=:id AND school_id=:sid FOR UPDATE', id=item_id).scalar_one_or_none()

    def save_item(self, item_id, *, label, unit, low_threshold, location_id, enabled):
        return dict(self._run('UPDATE inventory_items SET label=:l,unit=:u,low_threshold=:t,location_id=:loc,enabled=:e,version=version+1,updated_at=now() WHERE id=:id AND school_id=:sid RETURNING id,code,label,unit,quantity,low_threshold,enabled,version',
                              l=label, u=unit, t=low_threshold, loc=location_id, e=enabled, id=item_id).mappings().one())

    def quantity(self, item_id):
        return self._run('SELECT quantity FROM inventory_items WHERE id=:id AND school_id=:sid AND enabled FOR UPDATE', id=item_id).scalar_one_or_none()

    def move(self, item_id, kind, delta, *, reason, destination=None, reference=None):
        self._run('UPDATE inventory_items SET quantity=quantity+:d,version=version+1,updated_at=now() WHERE id=:id AND school_id=:sid', d=delta, id=item_id)
        self._run("INSERT INTO inventory_item_movements(school_id,item_id,movement_type,quantity_delta,reason,destination,reference,actor_user_id) VALUES(:sid,:id,:t,:d,:r,:dest,:ref,:uid)",
                  id=item_id, t=kind, d=delta, r=reason, dest=destination, ref=reference, uid=self.user_id)

    # --- assets ------------------------------------------------------------------------------------------------------
    def asset_type_exists(self, asset_type_id):
        return self._run('SELECT 1 FROM inventory_asset_types WHERE id=:id AND school_id=:sid AND enabled', id=asset_type_id).first() is not None

    def add_asset(self, *, asset_type_id, tag, quantity, location_id, status, notes):
        asset_id = self._run("INSERT INTO inventory_assets(school_id,asset_type_id,asset_tag,quantity,location_id,status,notes) VALUES(:sid,:t,:tag,:q,:loc,:st,:n) RETURNING id",
                             t=asset_type_id, tag=tag, q=quantity, loc=location_id, st=status, n=notes).scalar_one()
        self._run("INSERT INTO inventory_asset_events(school_id,asset_id,event_type,to_status,to_location_id,reason,actor_user_id) VALUES(:sid,:id,'CREATE',:st,:loc,'Création du bien',:uid)",
                  id=asset_id, st=status, loc=location_id, uid=self.user_id)
        return asset_id

    def asset(self, asset_id):
        return self._run("SELECT id,version,asset_tag,notes,quantity,status,location_id FROM inventory_assets WHERE id=:id AND school_id=:sid FOR UPDATE",
                         id=asset_id).mappings().first()

    def edit_asset(self, asset_id, *, tag, notes, quantity, reason):
        version = self._run('UPDATE inventory_assets SET asset_tag=:tag,notes=:notes,quantity=:q,version=version+1,updated_at=now() WHERE id=:id AND school_id=:sid RETURNING version',
                            tag=tag, notes=notes, q=quantity, id=asset_id).scalar_one()
        self._run("INSERT INTO inventory_asset_events(school_id,asset_id,event_type,reason,actor_user_id) VALUES(:sid,:id,'UPDATE',:reason,:uid)",
                  id=asset_id, reason=reason, uid=self.user_id)
        return version

    def change_status(self, asset, status, location_id, reason):
        self._run("UPDATE inventory_assets SET status=:st,location_id=coalesce(CAST(:loc AS uuid),location_id),version=version+1,updated_at=now() WHERE id=:id AND school_id=:sid",
                  st=status, loc=location_id, id=asset["id"])
        self._run("INSERT INTO inventory_asset_events(school_id,asset_id,event_type,from_status,to_status,from_location_id,to_location_id,reason,actor_user_id) VALUES(:sid,:id,'STATUS',:fs,:ts,CAST(:fl AS uuid),coalesce(CAST(:tl AS uuid),CAST(:fl AS uuid)),:r,:uid)",
                  id=asset["id"], fs=asset["status"], ts=status, fl=asset["location_id"], tl=location_id, r=reason, uid=self.user_id)

    def record_repair(self, asset, status, reason):
        self._run('UPDATE inventory_assets SET status=:st,version=version+1,updated_at=now() WHERE id=:id AND school_id=:sid', st=status, id=asset["id"])
        self._run("INSERT INTO inventory_asset_events(school_id,asset_id,event_type,from_status,to_status,from_location_id,to_location_id,reason,actor_user_id) VALUES(:sid,:id,'REPAIR',:fs,:ts,:loc,:loc,:r,:uid)",
                  id=asset["id"], fs=asset["status"], ts=status, loc=asset["location_id"], r=reason, uid=self.user_id)

    # --- counts ------------------------------------------------------------------------------------------------------
    def open(self, notes):
        return self._run("INSERT INTO inventory_counts(school_id,code,counted_on,status,notes,created_by_user_id) VALUES(:sid,'INV-'||to_char(clock_timestamp(),'YYYYMMDD-HH24MISSMS'),current_date,'DRAFT',:n,:uid) RETURNING id",
                         n=notes, uid=self.user_id).scalar_one()

    def count_status(self, count_id):
        return self._run("SELECT status FROM inventory_counts WHERE id=:cid AND school_id=:sid FOR UPDATE", cid=count_id).scalar_one_or_none()

    def write_line(self, count_id, item_id, *, theoretical, counted, reason):
        self._run("INSERT INTO inventory_count_lines(count_id,school_id,item_id,theoretical_quantity,counted_quantity,reason) VALUES(:cid,:sid,:iid,:t,:c,:r) ON CONFLICT(count_id,item_id) DO UPDATE SET counted_quantity=excluded.counted_quantity,reason=excluded.reason",
                  cid=count_id, iid=item_id, t=theoretical, c=counted, r=reason)

    def lines_to_validate(self, count_id):
        return self._run("SELECT item_id,theoretical_quantity,counted_quantity,reason FROM inventory_count_lines WHERE count_id=:cid AND school_id=:sid ORDER BY item_id",
                         cid=count_id).mappings().all()

    def validate(self, count_id):
        self._run("UPDATE inventory_counts SET status='VALIDATED',validated_by_user_id=:uid,validated_at=now() WHERE id=:cid AND school_id=:sid AND status='DRAFT'",
                  uid=self.user_id, cid=count_id)


class PostgresStewardshipReads(PostgresStewardshipDesk):
    """What the screens, the sheets and the exports show."""

    def locations_by_status(self):
        return self._rows("SELECT status,count(*) n FROM inventory_locations WHERE school_id=:sid GROUP BY status")

    def assets_by_status(self):
        return self._rows("SELECT status,coalesce(sum(quantity),0) n FROM inventory_assets WHERE school_id=:sid GROUP BY status")

    def lowest_items(self):
        return self._rows("SELECT id,code,label,unit,quantity,low_threshold FROM inventory_items WHERE school_id=:sid AND enabled AND quantity<=low_threshold ORDER BY quantity, label LIMIT 12")

    def products_for_sale(self):
        return self._rows("SELECT p.id,p.code,p.label,p.currency,p.unit_price,coalesce(s.quantity,0) quantity,coalesce(s.low_threshold,0) low_threshold FROM school_products p LEFT JOIN inventory_stock s ON s.school_id=p.school_id AND s.product_id=p.id WHERE p.school_id=:sid AND p.enabled AND p.stock_tracking ORDER BY p.label")

    def sale_shelf(self):
        return self._rows("SELECT p.id,p.code,p.label,p.currency,p.unit_price,p.version,coalesce(s.quantity,0) quantity,coalesce(s.low_threshold,0) low_threshold FROM school_products p LEFT JOIN inventory_stock s ON s.school_id=p.school_id AND s.product_id=p.id WHERE p.school_id=:sid AND p.enabled AND p.stock_tracking ORDER BY p.label")

    def items(self, limit, offset):
        return (self._rows("SELECT i.*,l.label location_label FROM inventory_items i LEFT JOIN inventory_locations l ON l.id=i.location_id AND l.school_id=i.school_id WHERE i.school_id=:sid AND i.enabled ORDER BY i.item_kind,i.label LIMIT :limit OFFSET :offset", limit=limit, offset=offset),
                self._run("SELECT count(*) FROM inventory_items i WHERE i.school_id=:sid AND i.enabled").scalar_one())

    def items_under_threshold(self, limit, offset):
        return (self._rows("SELECT i.id,i.code,i.label,i.unit,i.quantity,i.low_threshold,(i.quantity<=0) out_of_stock,l.label location_label FROM inventory_items i LEFT JOIN inventory_locations l ON l.id=i.location_id AND l.school_id=i.school_id WHERE i.school_id=:sid AND i.enabled AND i.quantity<=i.low_threshold ORDER BY (i.quantity<=0) DESC,i.quantity,i.label LIMIT :limit OFFSET :offset", limit=limit, offset=offset),
                self._run('SELECT count(*) FROM inventory_items WHERE school_id=:sid AND enabled AND quantity<=low_threshold').scalar_one())

    def movements(self, limit, offset):
        return (self._rows("SELECT m.*,i.label item_label,i.unit FROM inventory_item_movements m JOIN inventory_items i ON i.id=m.item_id AND i.school_id=m.school_id WHERE m.school_id=:sid ORDER BY m.created_at DESC LIMIT :limit OFFSET :offset", limit=limit, offset=offset),
                self._run("SELECT count(*) FROM inventory_item_movements WHERE school_id=:sid").scalar_one())

    def assets(self, limit, offset):
        return (self._rows("SELECT a.*,t.label asset_type,l.label location_label FROM inventory_assets a JOIN inventory_asset_types t ON t.id=a.asset_type_id AND t.school_id=a.school_id LEFT JOIN inventory_locations l ON l.id=a.location_id AND l.school_id=a.school_id WHERE a.school_id=:sid ORDER BY t.label,l.label LIMIT :limit OFFSET :offset", limit=limit, offset=offset),
                self._run("SELECT count(*) FROM inventory_assets WHERE school_id=:sid").scalar_one())

    def locations(self, limit, offset):
        return (self._rows("SELECT * FROM inventory_locations WHERE school_id=:sid ORDER BY label LIMIT :limit OFFSET :offset", limit=limit, offset=offset),
                self._run("SELECT count(*) FROM inventory_locations WHERE school_id=:sid").scalar_one())

    def asset_types(self):
        return self._rows("SELECT id,code,label,unit,enabled FROM inventory_asset_types WHERE school_id=:sid AND enabled ORDER BY label")

    def asset_exists(self, asset_id):
        return self._run('SELECT 1 FROM inventory_assets WHERE id=:id AND school_id=:sid', id=asset_id).first() is not None

    def asset_events(self, asset_id, limit, offset):
        return self._rows("SELECT * FROM inventory_asset_events WHERE school_id=:sid AND asset_id=:id ORDER BY created_at DESC,id DESC LIMIT :limit OFFSET :offset",
                          id=asset_id, limit=limit, offset=offset)

    def counts(self, limit, offset):
        return self._rows("SELECT c.id,c.code,c.counted_on,c.status,c.notes,c.created_at,c.validated_at,count(l.id) line_count,coalesce(sum(abs(l.counted_quantity-l.theoretical_quantity)),0) total_variance FROM inventory_counts c LEFT JOIN inventory_count_lines l ON l.count_id=c.id AND l.school_id=c.school_id WHERE c.school_id=:sid GROUP BY c.id ORDER BY c.created_at DESC LIMIT :limit OFFSET :offset",
                          limit=limit, offset=offset)

    def count(self, count_id):
        found = self._run("SELECT id,code,counted_on,status,notes,created_at,validated_at FROM inventory_counts WHERE id=:id AND school_id=:sid", id=count_id).mappings().first()
        return dict(found) if found else None

    def count_lines(self, count_id):
        return self._rows("SELECT l.*,i.code item_code,i.label item_label,i.unit,(l.counted_quantity-l.theoretical_quantity) variance FROM inventory_count_lines l JOIN inventory_items i ON i.id=l.item_id AND i.school_id=l.school_id WHERE l.count_id=:id AND l.school_id=:sid ORDER BY i.label",
                          id=count_id)

    def stock_sheet(self):
        return self._rows("SELECT code,label,item_kind,unit,quantity,low_threshold FROM inventory_items WHERE school_id=:sid AND enabled ORDER BY label,code")
