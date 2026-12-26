"""The notification centre on PostgreSQL: bells, devices, announcements of the platform and their history."""
from __future__ import annotations

import json
from uuid import uuid4

from sqlalchemy import text

from edusync.adapters.postgres_idempotency import PostgresIdempotencyRepository
from edusync.adapters.postgres_messaging import messages
from edusync.adapters.postgres_repositories import PostgresAuditRepository
from edusync.bootstrap.settings import is_protected_env
from edusync.modules.notifications_center.application.commands import AudienceResolver, DeviceHandler, SendCampaignHandler, TestPushHandler
from edusync.modules.notifications_center.application.queries import CampaignQueries, InboxQueries
from edusync.modules.notifications_center.domain.campaigns import Reader
from edusync.modules.notifications_center.domain.inbox import PushChannel
from edusync.shared.application.idempotency import IdempotentExecutor
from edusync.shared.messaging.sealing import PUSH_TOKEN, cipher, token_hash

_MINE = "user_id=:u AND school_id IS NOT DISTINCT FROM CAST(:s AS uuid)"
_LIVING = "(expires_at IS NULL OR expires_at>now())"

_PLATFORM = """SELECT DISTINCT a.user_id, NULL::uuid AS school_id FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
    JOIN users u ON u.id=a.user_id LEFT JOIN platform_account_status ps ON ps.user_id=a.user_id
    WHERE a.school_id IS NULL AND a.active AND r.level='PLATFORM' AND r.status='ACTIVE' AND u.active
      AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now()) AND coalesce(ps.status,'ACTIVE')='ACTIVE'"""
_SCHOOL = """SELECT DISTINCT m.user_id, m.school_id FROM school_memberships m JOIN schools s ON s.id=m.school_id JOIN users u ON u.id=m.user_id
    WHERE m.active AND u.active AND s.status='ACTIVE'"""
_READERS = {
    "PLATFORM_ALL": _PLATFORM,
    "PLATFORM_ROLE": _PLATFORM + " AND r.code=:role",
    "PLATFORM_USER": _PLATFORM + " AND a.user_id=:user",
    "ALL_ACTIVE_SCHOOLS": _SCHOOL,
    "SCHOOLS": _SCHOOL + " AND m.school_id = ANY(CAST(:schools AS uuid[]))",
    "SCHOOL_ROLE": _SCHOOL + """ AND EXISTS (SELECT 1 FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
            WHERE a.membership_id=m.id AND a.active AND r.code=:role AND r.status='ACTIVE')
            AND (cardinality(CAST(:schools AS uuid[]))=0 OR m.school_id = ANY(CAST(:schools AS uuid[])))""",
    "SCHOOL_USER": _SCHOOL + " AND m.school_id = ANY(CAST(:schools AS uuid[])) AND m.user_id=:user",
}

_HISTORY = """SELECT p.id, p.title, p.severity, p.target_scope, p.target_json, {body}p.link_path, p.expires_at, p.created_at,
      p.recipient_count, p.people_count, u.full_name AS author, s.code AS target_school_code,
      CASE WHEN p.expires_at IS NOT NULL AND p.expires_at<=now() THEN 'EXPIRED' ELSE 'ACTIVE' END AS status,
      (SELECT count(*) FROM notifications n WHERE n.campaign_id=p.id AND n.read_at IS NOT NULL) AS read_count
    FROM platform_system_notifications p LEFT JOIN users u ON u.id=p.created_by LEFT JOIN schools s ON s.id=p.target_school_id"""


def _s(value):
    return str(value) if value else None


class _Desk:
    def __init__(self, connection):
        self.connection = connection

    def _run(self, sql, **params):
        return self.connection.execute(text(sql), params)

    def _rows(self, sql, **params):
        return [dict(r) for r in self._run(sql, **params).mappings().all()]

    def _first(self, sql, **params):
        row = self._run(sql, **params).mappings().first()
        return dict(row) if row else None


class PostgresBell(_Desk):
    def page(self, reader, filters, after, limit):
        return self._rows(f"""SELECT id, category, severity, title, body, link_path, created_at, read_at, expires_at
        FROM notifications WHERE {_MINE} AND {_LIVING}
          AND (CAST(:st AS text) IS NULL OR (:st='unread' AND read_at IS NULL) OR (:st='read' AND read_at IS NOT NULL))
          AND (CAST(:sev AS text) IS NULL OR severity=:sev)
          AND (CAST(:ca AS timestamptz) IS NULL OR (created_at,id)<(:ca,:cid))
        ORDER BY created_at DESC, id DESC LIMIT :lim""", u=str(reader.user_id), s=_s(reader.school_id), st=filters.status, sev=filters.severity,
                          ca=after.at if after else None, cid=after.id if after else None, lim=limit)

    def unread(self, reader):
        return int(self._run(f"SELECT count(*) FROM notifications WHERE {_MINE} AND read_at IS NULL AND {_LIVING}", u=str(reader.user_id), s=_s(reader.school_id)).scalar_one())

    def read_one(self, user_id, notification_id):
        return self._first("""UPDATE notifications SET read_at=coalesce(read_at,now()) WHERE id=:id AND user_id=:u AND school_id IS NULL
            RETURNING id, read_at""", id=str(notification_id), u=str(user_id))

    def read_all(self, reader):
        return self._run(f"UPDATE notifications SET read_at=now() WHERE {_MINE} AND read_at IS NULL", u=str(reader.user_id), s=_s(reader.school_id)).rowcount


class PostgresDeviceBook(_Desk):
    def __init__(self, connection, settings=None):
        super().__init__(connection)
        self.settings = settings

    def seen_again(self, reader, token):
        row = self._first(f"SELECT id FROM push_subscriptions WHERE {_MINE} AND endpoint_hash=:h AND revoked_at IS NULL", u=str(reader.user_id), s=_s(reader.school_id), h=token_hash(token))
        if row is None:
            return None
        self._run("UPDATE push_subscriptions SET last_used_at=now() WHERE id=:id", id=str(row["id"]))
        return row["id"]

    def add(self, reader, membership_id, device):
        new = uuid4()
        self._run("""INSERT INTO push_subscriptions(id,user_id,school_id,membership_id,provider,endpoint_hash,token_ciphertext,device_label,device_id,platform,browser)
        VALUES(:id,:u,:s,:m,:p,:h,:tok,:l,:d,:pf,:br)""", id=str(new), u=str(reader.user_id), s=_s(reader.school_id), m=_s(membership_id), p=device.provider,
                  h=token_hash(device.token), tok=cipher(self.settings, PUSH_TOKEN).encrypt(device.token, owner=str(new)), l=device.label, d=_s(device.device_id),
                  pf=device.platform, br=device.browser)
        return new

    def forget_elsewhere(self, token, keep):
        return self._run("""UPDATE push_subscriptions SET revoked_at=now(), revoked_reason='TOKEN_REASSIGNED'
        WHERE endpoint_hash=:h AND revoked_at IS NULL AND (user_id<>:u OR school_id IS DISTINCT FROM CAST(:s AS uuid))""",
                         h=token_hash(token), u=str(keep.user_id), s=_s(keep.school_id)).rowcount

    def of(self, reader):
        columns = "id, provider, device_label, created_at, last_used_at" if reader.school_id is None else \
            "id, provider, device_label, platform, browser, created_at, last_used_at, last_error_code"
        return self._rows(f"SELECT {columns} FROM push_subscriptions WHERE {_MINE} AND revoked_at IS NULL ORDER BY created_at DESC", u=str(reader.user_id), s=_s(reader.school_id))

    def count(self, reader):
        return self._run(f"SELECT count(*) FROM push_subscriptions WHERE {_MINE} AND revoked_at IS NULL", u=str(reader.user_id), s=_s(reader.school_id)).scalar_one()

    def revoke(self, reader, device_id):
        """From the platform space an account may end any of its own devices."""
        return self._run("""UPDATE push_subscriptions SET revoked_at=now(), revoked_reason='USER_UNSUBSCRIBED'
            WHERE id=:id AND user_id=:u AND (CAST(:s AS uuid) IS NULL OR school_id=:s) AND revoked_at IS NULL""",
                         id=str(device_id), u=str(reader.user_id), s=_s(reader.school_id)).rowcount


class PostgresAudienceDirectory(_Desk):
    def role_exists(self, level, code):
        return self._first("SELECT 1 AS ok FROM rbac_roles WHERE code=:c AND level=:l AND status='ACTIVE'", c=code, l=level) is not None

    def active_schools(self, ids):
        return {r["id"] for r in self._rows("SELECT id FROM schools WHERE id = ANY(CAST(:ids AS uuid[])) AND status='ACTIVE'", ids=[str(x) for x in ids])}

    def readers(self, target):
        sql = _READERS[target.type]
        known = {"role": target.role_code, "user": _s(target.user_id), "schools": [str(x) for x in target.school_ids]}
        return [Reader(r["user_id"], r["school_id"]) for r in self._rows(sql, **{k: v for k, v in known.items() if f":{k}" in sql})]


class PostgresCampaignBook(_Desk):
    def record(self, campaign, audience, author):
        c, figures = campaign, audience.figures
        common = dict(t=c.title, b=c.body, sev=c.severity, link=c.link_path, exp=c.expires_at, cid=c.id)
        self._run("""INSERT INTO platform_system_notifications(id,title,body,severity,target_scope,target_school_id,created_by,recipient_count,target_json,link_path,expires_at,people_count)
                    VALUES(:cid,:t,:b,:sev,:scope,:sid,:u,:n,CAST(:tj AS jsonb),:link,:exp,:people)""", scope=c.target.type, sid=c.target.school, u=str(author),
                  n=figures["deliveries"], tj=json.dumps(c.target.as_json()), people=figures["people"], **common)
        self._run("""INSERT INTO notifications(school_id,user_id,category,severity,title,body,campaign_id,link_path,expires_at)
                    SELECT CAST(x->>'school_id' AS uuid), CAST(x->>'user_id' AS uuid), :cat, :sev, :t, :b, :cid, :link, :exp
                    FROM jsonb_array_elements(CAST(:rec AS jsonb)) x ON CONFLICT DO NOTHING""", cat=f"SYSTEM_{c.severity}",
                  rec=json.dumps([{"user_id": str(r.user_id), "school_id": _s(r.school_id)} for r in audience.readers]), **common)

    def with_devices(self, campaign_id):
        return [Reader(r["user_id"], r["school_id"]) for r in self._rows("""SELECT DISTINCT p.user_id, p.school_id FROM push_subscriptions p WHERE p.revoked_at IS NULL
                    AND p.token_ciphertext IS NOT NULL
                    AND (p.user_id, coalesce(p.school_id,'00000000-0000-0000-0000-000000000000'::uuid)) IN
                    (SELECT n.user_id, coalesce(n.school_id,'00000000-0000-0000-0000-000000000000'::uuid) FROM notifications n WHERE n.campaign_id=:cid)""", cid=campaign_id)]


def _conditions(f):
    """Title or author, accents and case ignored (trigram index on the title)."""
    where, params = [], {}
    for i, word in enumerate(f.words):
        where.append(f"(edusync_search_key(p.title) LIKE '%' || edusync_search_key(CAST(:w{i} AS text)) || '%'"
                     f" OR edusync_search_key(coalesce(u.full_name,'')) LIKE '%' || edusync_search_key(CAST(:w{i} AS text)) || '%')")
        params[f"w{i}"] = word
    for value, name, sql in ((f.severity, "sev", "p.severity=:sev"), (f.target, "scope", "p.target_scope=:scope"), (_s(f.author), "author", "p.created_by=CAST(:author AS uuid)"),
                             (f.date_from, "df", "p.created_at>=CAST(:df AS timestamptz)"), (f.date_to, "dt", "p.created_at<CAST(:dt AS timestamptz)")):
        if value:
            where.append(sql); params[name] = value
    if f.status:
        where.append("(p.expires_at IS NULL OR p.expires_at>now())" if f.status == "ACTIVE" else "p.expires_at IS NOT NULL AND p.expires_at<=now()")
    return where, params


def _where(conditions):
    return " WHERE " + " AND ".join(conditions) if conditions else ""


class PostgresCampaignHistory(_Desk):
    def count(self, filters):
        where, params = _conditions(filters)
        return int(self._run("SELECT count(*) FROM platform_system_notifications p LEFT JOIN users u ON u.id=p.created_by" + _where(where), **params).scalar_one())

    def page(self, filters, after, limit, offset):
        where, params = _conditions(filters)
        if after:
            where.append("(p.created_at, p.id) < (CAST(:ca AS timestamptz), CAST(:cid AS uuid))")
            params |= {"ca": after.at, "cid": str(after.id)}
        else:
            params["off"] = offset
        return self._rows(_HISTORY.format(body="") + _where(where) + " ORDER BY p.created_at DESC, p.id DESC LIMIT :lim" + ("" if after else " OFFSET :off"), lim=limit, **params)

    def authors(self):
        return self._rows("""SELECT u.id, u.full_name, count(*) AS sent FROM platform_system_notifications p JOIN users u ON u.id=p.created_by
            GROUP BY u.id, u.full_name ORDER BY lower(u.full_name) LIMIT 200""")

    def one(self, campaign_id):
        return self._first(_HISTORY.format(body="p.body, ") + " WHERE p.id=:id", id=str(campaign_id))

    def schools(self, ids):
        return self._rows("SELECT id, code, name FROM schools WHERE id = ANY(CAST(:ids AS uuid[])) ORDER BY lower(name) LIMIT 50", ids=list(ids))

    def role_label(self, code):
        return self._run("SELECT label FROM rbac_roles WHERE code=:c ORDER BY level LIMIT 1", c=code).scalar()

    def user_name(self, user_id):
        return self._run("SELECT full_name FROM users WHERE id=:u", u=user_id).scalar()

    def audit_event(self, campaign_id):
        return self._run("SELECT id FROM audit_events WHERE action='PLATFORM_NOTIFICATION_CAMPAIGN_SENT' AND entity_id=:id ORDER BY occurred_at LIMIT 1", id=str(campaign_id)).scalar()


# --- composition ---------------------------------------------------------------------------------------------------
def push_channel(settings) -> PushChannel:
    return PushChannel((settings.push_provider or "disabled").lower(), is_protected_env(settings.env))


def inbox_queries(connection) -> InboxQueries:
    return InboxQueries(PostgresBell(connection))


def device_handler(connection, settings=None) -> DeviceHandler:
    return DeviceHandler(PostgresDeviceBook(connection, settings))


def test_push(connection) -> TestPushHandler:
    return TestPushHandler(PostgresDeviceBook(connection), messages(connection))


test_push.__test__ = False


def audience_resolver(connection) -> AudienceResolver:
    return AudienceResolver(PostgresAudienceDirectory(connection))


def send_campaign(connection, actor) -> SendCampaignHandler:
    return SendCampaignHandler(audience_resolver(connection), PostgresCampaignBook(connection), messages(connection), PostgresAuditRepository(connection),
                               IdempotentExecutor(PostgresIdempotencyRepository(connection)), actor)


def campaign_queries(connection) -> CampaignQueries:
    return CampaignQueries(PostgresCampaignHistory(connection))
