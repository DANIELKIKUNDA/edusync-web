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

    # ----------------------------------------------------- what each installation keeps without network (31/12/2026)
    def active_device(self, params):
        return self.connection.execute(text("SELECT id FROM devices WHERE id=:id AND school_id=:sid AND revoked_at IS NULL"), params).first()

    def touch_device(self, params):
        return self.connection.execute(text("UPDATE devices SET last_seen_at=now() WHERE id=:id AND school_id=:sid AND revoked_at IS NULL"), params)

    def save_device_report(self, params):
        return self.connection.execute(text(
            "INSERT INTO sync_device_reports(school_id,installation_id,user_id,device_id,label,pending,oldest_pending_at,last_sync_at,reported_at)"
            " VALUES(:sid,:inst,:uid,:dev,:label,:pending,:oldest,:last_sync,now())"
            " ON CONFLICT (school_id,installation_id,user_id) DO UPDATE SET device_id=EXCLUDED.device_id,label=EXCLUDED.label,"
            " pending=EXCLUDED.pending,oldest_pending_at=EXCLUDED.oldest_pending_at,last_sync_at=EXCLUDED.last_sync_at,reported_at=now()"), params)

    def keep_refusal(self, params):
        return self.connection.execute(text(
            "INSERT INTO sync_device_refusals(school_id,installation_id,user_id,operation_key,label,reason,made_at)"
            " VALUES(:sid,:inst,:uid,:key,:label,:reason,:made_at)"
            " ON CONFLICT (school_id,installation_id,user_id,operation_key) DO UPDATE SET label=EXCLUDED.label,reason=EXCLUDED.reason,"
            " made_at=EXCLUDED.made_at,settled_at=NULL"), params)

    def settle_other_refusals(self, params):
        return self.connection.execute(text(
            "UPDATE sync_device_refusals SET settled_at=now() WHERE school_id=:sid AND installation_id=:inst AND user_id=:uid"
            " AND settled_at IS NULL AND NOT (operation_key = ANY(:keys))"), params)

    def device_reports(self, params):
        return self.connection.execute(text(
            "SELECT r.installation_id,r.user_id,r.device_id,r.label,r.pending,r.oldest_pending_at,r.last_sync_at,r.reported_at,"
            " (SELECT count(*) FROM sync_device_refusals f WHERE f.school_id=r.school_id AND f.installation_id=r.installation_id"
            "  AND f.user_id=r.user_id AND f.settled_at IS NULL) AS open_refusals"
            " FROM sync_device_reports r WHERE r.school_id=:sid"
            " ORDER BY r.pending DESC, r.reported_at DESC LIMIT :lim"), params).all()

    def open_refusals(self, params):
        return self.connection.execute(text(
            "SELECT f.installation_id,f.user_id,f.operation_key,f.label,f.reason,f.made_at,f.first_seen_at,r.label AS device"
            " FROM sync_device_refusals f JOIN sync_device_reports r ON r.school_id=f.school_id AND r.installation_id=f.installation_id"
            "  AND r.user_id=f.user_id"
            " WHERE f.school_id=:sid AND f.settled_at IS NULL ORDER BY f.first_seen_at DESC LIMIT :lim"), params).all()

    def device_totals(self, params):
        return self.connection.execute(text(
            "SELECT coalesce(sum(pending),0) AS pending, min(oldest_pending_at) AS oldest,"
            " (SELECT count(*) FROM sync_device_refusals f WHERE f.school_id=:sid AND f.settled_at IS NULL) AS refused"
            " FROM sync_device_reports WHERE school_id=:sid"), params).one()

    def linked_device(self, params):
        return self.connection.execute(text("SELECT device_id FROM sync_device_reports WHERE school_id=:sid AND installation_id=:inst AND user_id=:uid"), params).first()

    def installation_report(self, params):
        return self.connection.execute(text(
            "SELECT r.installation_id,r.user_id,r.label,r.device_id,(d.id IS NOT NULL AND d.revoked_at IS NULL) AS authorized"
            " FROM sync_device_reports r LEFT JOIN devices d ON d.id=r.device_id"
            " WHERE r.school_id=:sid AND r.installation_id=:inst AND r.user_id=:uid FOR UPDATE OF r"), params).first()

    def link_device(self, params):
        return self.connection.execute(text("UPDATE sync_device_reports SET device_id=:dev WHERE school_id=:sid AND installation_id=:inst AND user_id=:uid"), params)

    def unlink_device(self, params):
        return self.connection.execute(text("UPDATE sync_device_reports SET device_id=NULL WHERE school_id=:sid AND device_id=:id"), params)


class PlatformMemberNames:
    """Names of THIS school's members: the tenant role reads only its own users row (RLS users_tenant_self), so they come
    from the platform connection, through the journal's reader, for the ids asked only."""
    def __init__(self, platform_db):
        self.platform_db = platform_db

    def names(self, school_id, user_ids):
        if not user_ids:
            return {}
        from edusync.adapters.postgres_audit_reads import PostgresJournalReader
        with self.platform_db.platform_transaction() as connection:
            return PostgresJournalReader(connection).names(school_id, sorted({str(u) for u in user_ids}))


class SchoolDeviceAlerts:
    """The school's alerts for devices to authorize, inside the caller's transaction (member name from the platform side)."""
    def __init__(self, connection, services):
        self.connection, self.services = connection, services

    def device_to_authorize(self, school_id, *, installation_id, user_id, label, by):
        from edusync.adapters.postgres_school_alerts import school_alerts
        from edusync.modules.alerts.domain.alerts import device_to_authorize
        member = PlatformMemberNames(self.services.platform_db).names(school_id, [user_id]).get(str(user_id))
        return school_alerts(self.connection, self.services).tell(school_id, device_to_authorize(
            installation_id=installation_id, user_id=user_id, label=label, member=member, by=by))

    def authorization_asked(self, school_id, *, installation_id, user_id, label, day, by):
        from edusync.adapters.postgres_school_alerts import school_alerts
        from edusync.modules.alerts.domain.alerts import device_authorization_asked
        member = PlatformMemberNames(self.services.platform_db).names(school_id, [user_id]).get(str(user_id))
        return school_alerts(self.connection, self.services).tell(school_id, device_authorization_asked(
            installation_id=installation_id, user_id=user_id, label=label, member=member, day=day, by=by))
