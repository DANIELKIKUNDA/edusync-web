"""SQL of router.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text



class PostgresSyncDesk:
    def __init__(self, connection):
        self.connection = connection

    def count_outbox_events(self, params):
        return self.connection.execute(text('SELECT count(*) FROM outbox_events WHERE school_id=:sid AND published_at IS NULL'), params).scalar_one()

    def count_devices(self, params):
        return self.connection.execute(text('SELECT count(*) FROM devices WHERE school_id=:sid AND revoked_at IS NULL'), params).scalar_one()

    def select_devices(self, params):
        return self.connection.execute(text("SELECT id,label,platform,last_seen_at,created_at,revoked_at FROM devices WHERE school_id=:sid ORDER BY created_at DESC"), params)

    def insert_devices(self, params):
        return self.connection.execute(text("INSERT INTO devices(id,school_id,user_id,label,platform,last_seen_at) VALUES(:id,:sid,:uid,:l,:p,now())"), params)

    def update_devices(self, params):
        return self.connection.execute(text("UPDATE devices SET revoked_at=coalesce(revoked_at,now()) WHERE id=:id AND school_id=:sid"), params)

    def conflicts(self, params, *, after: bool):
        page = " AND (received_at,id) < (:ca,:cid)" if after else ""
        return self.connection.execute(text("SELECT id,device_id,operation_type,aggregate_type,aggregate_id,status,received_at,processed_at FROM sync_inbox"
                                            " WHERE school_id=:sid AND status IN ('CONFLICT','REJECTED')" + page +
                                            " ORDER BY received_at DESC,id DESC LIMIT :lim"), params).all()

    def pending_outbox(self, params, *, after: bool):
        page = " AND (created_at,id) < (:ca,:cid)" if after else ""
        return self.connection.execute(text("SELECT id,event_type,aggregate_type,aggregate_id,created_at,attempts FROM outbox_events"
                                            " WHERE school_id=:sid AND published_at IS NULL" + page +
                                            " ORDER BY created_at DESC,id DESC LIMIT :lim"), params).all()

    def select_sync_conflicts(self, params):
        return self.connection.execute(text("SELECT id,device_id,aggregate_type,aggregate_id,expected_version,actual_version,policy,status,created_at FROM sync_conflicts WHERE school_id=:sid AND status='OPEN' ORDER BY created_at DESC,id DESC LIMIT :lim"), params).all()

    def select_sync_conflicts_2(self, params):
        return self.connection.execute(text("SELECT id,status,aggregate_type,aggregate_id FROM sync_conflicts WHERE id=:id AND school_id=:sid FOR UPDATE"), params).first()

    def update_sync_conflicts(self, params):
        return self.connection.execute(text("UPDATE sync_conflicts SET status=:st,resolved_at=now(),resolved_by=:uid,resolution_note=:note WHERE id=:id AND school_id=:sid AND status='OPEN'"), params)
