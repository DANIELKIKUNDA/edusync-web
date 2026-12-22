"""SQL of router.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text

_HISTORY = """SELECT p.id, p.title, p.severity, p.target_scope, p.target_json, p.link_path, p.expires_at, p.created_at,
      p.recipient_count, p.people_count, u.full_name AS author, s.code AS target_school_code,
      CASE WHEN p.expires_at IS NOT NULL AND p.expires_at<=now() THEN 'EXPIRED' ELSE 'ACTIVE' END AS status,
      (SELECT count(*) FROM notifications n WHERE n.campaign_id=p.id AND n.read_at IS NOT NULL) AS read_count
    FROM platform_system_notifications p LEFT JOIN users u ON u.id=p.created_by LEFT JOIN schools s ON s.id=p.target_school_id"""


_PLATFORM_BASE = """SELECT DISTINCT a.user_id, NULL::uuid AS school_id FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
    JOIN users u ON u.id=a.user_id LEFT JOIN platform_account_status ps ON ps.user_id=a.user_id
    WHERE a.school_id IS NULL AND a.active AND r.level='PLATFORM' AND r.status='ACTIVE' AND u.active
      AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now()) AND coalesce(ps.status,'ACTIVE')='ACTIVE'"""
_SCHOOL_BASE = """SELECT DISTINCT m.user_id, m.school_id FROM school_memberships m JOIN schools s ON s.id=m.school_id JOIN users u ON u.id=m.user_id
    WHERE m.active AND u.active AND s.status='ACTIVE'"""


class PostgresNotificationsCenterDesk:
    def __init__(self, connection):
        self.connection = connection

    def select_notifications(self, params):
        return self.connection.execute(text("""SELECT id, category, severity, title, body, link_path, created_at, read_at, expires_at
        FROM notifications WHERE user_id=:u AND school_id IS NOT DISTINCT FROM CAST(:s AS uuid)
          AND (expires_at IS NULL OR expires_at>now())
          AND (CAST(:st AS text) IS NULL OR (:st='unread' AND read_at IS NULL) OR (:st='read' AND read_at IS NOT NULL))
          AND (CAST(:sev AS text) IS NULL OR severity=:sev)
          AND (CAST(:ca AS timestamptz) IS NULL OR (created_at,id)<(:ca,:cid))
        ORDER BY created_at DESC, id DESC LIMIT :lim"""), params).mappings().all()

    def count_notifications(self, params):
        return self.connection.execute(text("""SELECT count(*) FROM notifications WHERE user_id=:u AND school_id IS NOT DISTINCT FROM CAST(:s AS uuid)
        AND read_at IS NULL AND (expires_at IS NULL OR expires_at>now())"""), params).scalar_one()

    def select_push_subscriptions(self, params):
        return self.connection.execute(text("""SELECT id FROM push_subscriptions WHERE user_id=:u AND endpoint_hash=:h AND revoked_at IS NULL
        AND school_id IS NOT DISTINCT FROM CAST(:s AS uuid)"""), params).first()

    def update_push_subscriptions(self, params):
        return self.connection.execute(text("UPDATE push_subscriptions SET last_used_at=now() WHERE id=:id"), params)

    def insert_push_subscriptions(self, params):
        return self.connection.execute(text("""INSERT INTO push_subscriptions(id,user_id,school_id,membership_id,provider,endpoint_hash,token_ciphertext,device_label,device_id,platform,browser)
        VALUES(:id,:u,:s,:m,:p,:h,:tok,:l,:d,:pf,:br)"""), params)

    def update_push_subscriptions_2(self, params):
        return self.connection.execute(text("""UPDATE push_subscriptions SET revoked_at=now(), revoked_reason='TOKEN_REASSIGNED'
        WHERE endpoint_hash=:h AND revoked_at IS NULL AND (user_id<>:u OR school_id IS DISTINCT FROM CAST(:s AS uuid))"""), params).rowcount

    def update_notifications(self, params):
        return self.connection.execute(text("""UPDATE notifications SET read_at=coalesce(read_at,now()) WHERE id=:id AND user_id=:u AND school_id IS NULL
            RETURNING id, read_at"""), params).mappings().first()

    def update_notifications_2(self, params):
        return self.connection.execute(text("UPDATE notifications SET read_at=now() WHERE user_id=:u AND school_id IS NULL AND read_at IS NULL"), params).rowcount

    def select_push_subscriptions_2(self, params):
        return self.connection.execute(text("""SELECT id, provider, device_label, created_at, last_used_at FROM push_subscriptions
            WHERE user_id=:u AND school_id IS NULL AND revoked_at IS NULL ORDER BY created_at DESC"""), params).mappings().all()

    def update_push_subscriptions_3(self, params):
        return self.connection.execute(text("""UPDATE push_subscriptions SET revoked_at=now(), revoked_reason='USER_UNSUBSCRIBED'
            WHERE id=:id AND user_id=:u AND revoked_at IS NULL"""), params).rowcount

    def update_notifications_3(self, params):
        return self.connection.execute(text("UPDATE notifications SET read_at=now() WHERE user_id=:u AND school_id=:s AND read_at IS NULL"), params).rowcount

    def select_push_subscriptions_3(self, params):
        return self.connection.execute(text("""SELECT id, provider, device_label, platform, browser, created_at, last_used_at, last_error_code FROM push_subscriptions
            WHERE user_id=:u AND school_id=:s AND revoked_at IS NULL ORDER BY created_at DESC"""), params).mappings().all()

    def count_push_subscriptions(self, params):
        return self.connection.execute(text("SELECT count(*) FROM push_subscriptions WHERE user_id=:u AND school_id=:s AND revoked_at IS NULL"), params).scalar_one()

    def update_push_subscriptions_4(self, params):
        return self.connection.execute(text("""UPDATE push_subscriptions SET revoked_at=now(), revoked_reason='USER_UNSUBSCRIBED'
            WHERE id=:id AND user_id=:u AND school_id=:s AND revoked_at IS NULL"""), params).rowcount

    def run_recipients(self):
        return self.connection.execute(text(_PLATFORM_BASE))

    def select_rbac_roles(self, params):
        return self.connection.execute(text("SELECT 1 FROM rbac_roles WHERE code=:c AND level='PLATFORM' AND status='ACTIVE'"), params).first()

    def run_recipients_2(self, params):
        return self.connection.execute(text(_PLATFORM_BASE + " AND r.code=:c"), params)

    def run_recipients_3(self, params):
        return self.connection.execute(text(_PLATFORM_BASE + " AND a.user_id=:u"), params)

    def run_recipients_4(self):
        return self.connection.execute(text(_SCHOOL_BASE))

    def select_schools(self, params):
        return self.connection.execute(text("SELECT id FROM schools WHERE id = ANY(:ids) AND status='ACTIVE'"), params)

    def run_recipients_5(self, params):
        return self.connection.execute(text(_SCHOOL_BASE + " AND m.school_id = ANY(:ids)"), params)

    def select_rbac_roles_2(self, params):
        return self.connection.execute(text("SELECT 1 FROM rbac_roles WHERE code=:c AND level='SCHOOL' AND status='ACTIVE'"), params).first()

    def select_rbac_assignments(self, params):
        return self.connection.execute(text(_SCHOOL_BASE + """ AND EXISTS (SELECT 1 FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
            WHERE a.membership_id=m.id AND a.active AND r.code=:c AND r.status='ACTIVE')
            AND (cardinality(CAST(:ids AS uuid[]))=0 OR m.school_id = ANY(CAST(:ids AS uuid[])))"""), params)

    def run_recipients_6(self, params):
        return self.connection.execute(text(_SCHOOL_BASE + " AND m.school_id=:s AND m.user_id=:u"), params)

    def insert_platform_system_notifications(self, params):
        return self.connection.execute(text("""INSERT INTO platform_system_notifications(id,title,body,severity,target_scope,target_school_id,created_by,recipient_count,target_json,link_path,expires_at,people_count)
                    VALUES(:id,:t,:b,:sev,:scope,:sid,:u,:n,CAST(:tj AS jsonb),:link,:exp,:people)"""), params)

    def insert_notifications(self, params):
        return self.connection.execute(text("""INSERT INTO notifications(school_id,user_id,category,severity,title,body,campaign_id,link_path,expires_at)
                    SELECT CAST(x->>'school_id' AS uuid), CAST(x->>'user_id' AS uuid), :cat, :sev, :t, :b, :cid, :link, :exp
                    FROM jsonb_array_elements(CAST(:rec AS jsonb)) x ON CONFLICT DO NOTHING"""), params)

    def select_push_subscriptions_4(self, params):
        return self.connection.execute(text("""SELECT DISTINCT p.user_id, p.school_id FROM push_subscriptions p WHERE p.revoked_at IS NULL
                    AND p.token_ciphertext IS NOT NULL
                    AND (p.user_id, coalesce(p.school_id,'00000000-0000-0000-0000-000000000000'::uuid)) IN
                    (SELECT n.user_id, coalesce(n.school_id,'00000000-0000-0000-0000-000000000000'::uuid) FROM notifications n WHERE n.campaign_id=:cid)"""), params).mappings().all()

    def count_platform_system_notifications(self, params, *, where):
        return self.connection.execute(text("SELECT count(*) FROM platform_system_notifications p LEFT JOIN users u ON u.id=p.created_by"
                                   + (" WHERE " + " AND ".join(where) if where else "")), params).scalar_one()

    def run_list_campaigns(self, params, *, key, page_where):
        return self.connection.execute(text(_HISTORY + (" WHERE " + " AND ".join(page_where) if page_where else "")
                              + " ORDER BY p.created_at DESC, p.id DESC LIMIT :lim" + ("" if key else " OFFSET :off")), params).mappings().all()

    def select_platform_system_notifications(self):
        return self.connection.execute(text("""SELECT u.id, u.full_name, count(*) AS sent FROM platform_system_notifications p JOIN users u ON u.id=p.created_by
            GROUP BY u.id, u.full_name ORDER BY lower(u.full_name) LIMIT 200""")).mappings().all()

    def run_campaign_detail(self, params):
        return self.connection.execute(text(_HISTORY.replace("p.link_path, p.expires_at", "p.body, p.link_path, p.expires_at") + " WHERE p.id=:id"), params).mappings().first()

    def select_schools_2(self, params):
        return self.connection.execute(text("SELECT id, code, name FROM schools WHERE id = ANY(CAST(:ids AS uuid[])) ORDER BY lower(name) LIMIT 50"), params).mappings()

    def select_rbac_roles_3(self, params):
        return self.connection.execute(text("SELECT label FROM rbac_roles WHERE code=:c ORDER BY level LIMIT 1"), params).scalar()

    def select_users(self, params):
        return self.connection.execute(text("SELECT full_name FROM users WHERE id=:u"), params).scalar()

    def select_audit_events(self, params):
        return self.connection.execute(text("SELECT id FROM audit_events WHERE action='PLATFORM_NOTIFICATION_CAMPAIGN_SENT' AND entity_id=:id ORDER BY occurred_at LIMIT 1"), params).scalar()
