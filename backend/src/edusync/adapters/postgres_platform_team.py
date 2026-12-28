"""The platform team in PostgreSQL: roles, members, individual rights, sessions and journal."""
from __future__ import annotations

import secrets
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from edusync.adapters.postgres_account_links import account_links, email_available
from edusync.adapters.postgres_platform_mfa import platform_mfa
from edusync.adapters.postgres_repositories import PostgresAuditRepository
from edusync.modules.audit.domain.audit import AuditRecord
from edusync.modules.iam.domain.account_links import INVITATION, PASSWORD_RESET
from edusync.modules.platform_team.application.commands import MemberCommands, RescueCommands, RoleCommands
from edusync.modules.platform_team.application.queries import TeamQueries
from edusync.modules.platform_team.domain.team import CODE_TAKEN, EMAIL_TAKEN, MANAGER_ROLE, TeamRole
from edusync.shared.domain.errors import RuleViolation
from edusync.shared.infrastructure.login_guard import LoginAttemptGuard
from edusync.shared.infrastructure.security import hash_password, new_temporary_password

_MEMBER = """EXISTS (SELECT 1 FROM rbac_assignments ma JOIN rbac_roles mr ON mr.id=ma.role_id
                WHERE ma.user_id=u.id AND ma.school_id IS NULL AND ma.active AND mr.level='PLATFORM')"""
_INVITATION_STATE = """(SELECT CASE WHEN bool_or(t.used_at IS NOT NULL) THEN 'ACCEPTED'
           WHEN bool_or(t.used_at IS NULL AND t.revoked_at IS NULL AND t.expires_at>now()) THEN 'PENDING'
           WHEN count(*)>0 THEN 'EXPIRED' END
      FROM account_tokens t WHERE t.user_id={u} AND t.purpose='INVITATION' AND t.school_id IS NULL)"""
_PENDING = """(coalesce(u.must_change_password,false) OR EXISTS (SELECT 1 FROM account_tokens pt WHERE pt.user_id=u.id
               AND pt.purpose='INVITATION' AND pt.school_id IS NULL AND pt.used_at IS NULL AND pt.revoked_at IS NULL AND pt.expires_at>now()))"""
_SUSPENDED = "EXISTS (SELECT 1 FROM platform_account_status ss WHERE ss.user_id=u.id AND ss.status='SUSPENDED')"
_MEMBER_STATUS = {"SUSPENDED": _SUSPENDED, "PENDING": "NOT " + _SUSPENDED + " AND " + _PENDING,
                  "ACTIVE": "u.active AND NOT " + _SUSPENDED + " AND NOT " + _PENDING}
_SEARCH_KEY = "edusync_search_key(u.full_name || ' ' || u.email::text)"
_IN_FORCE = "a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())"
_ROLE = """SELECT r.id, r.code, r.label, r.description, r.kind, r.status, r.version,
          coalesce(array_agg(rc.capability_code ORDER BY rc.capability_code) FILTER (WHERE rc.capability_code IS NOT NULL), '{}') AS capabilities
        FROM rbac_roles r LEFT JOIN rbac_role_capabilities rc ON rc.role_id=r.id WHERE r.level='PLATFORM' AND """

_USERS_PAGE = """
WITH page AS (
  SELECT u.id, u.email::text AS email, u.full_name, u.active AS account_active, u.created_at, u.must_change_password
    FROM users u WHERE {where} ORDER BY lower(u.full_name), u.id LIMIT :lim
)
SELECT u.id, u.email, u.full_name, u.account_active, u.created_at,
       coalesce(ps.status,'ACTIVE') AS platform_status,
       CASE WHEN NOT u.account_active THEN 'DISABLED' WHEN coalesce(ps.status,'ACTIVE')='SUSPENDED' THEN 'SUSPENDED'
            WHEN {pending} THEN 'PENDING' ELSE 'ACTIVE' END AS status,
       rl.roles, rl.role_labels, gr.grants_count,
       (SELECT max(d.last_seen_at) FROM user_device_sessions d WHERE d.user_id=u.id AND d.school_id IS NULL AND d.organisation_id IS NULL) AS last_activity,
       EXISTS (SELECT 1 FROM user_mfa_factors f WHERE f.user_id=u.id AND f.status='ACTIVE') AS mfa_enrolled,
       {invitation} AS invitation_state
  FROM page u
  LEFT JOIN platform_account_status ps ON ps.user_id=u.id
  LEFT JOIN LATERAL (SELECT coalesce(array_agg(r.code ORDER BY lower(r.label)) FILTER (WHERE r.status='ACTIVE'), '{{}}') roles,
                            coalesce(array_agg(r.label ORDER BY lower(r.label)) FILTER (WHERE r.status='ACTIVE'), '{{}}') role_labels
         FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
        WHERE a.user_id=u.id AND a.school_id IS NULL AND a.active AND r.level='PLATFORM') rl ON true
  LEFT JOIN LATERAL (SELECT count(*) grants_count FROM platform_capability_grants g
        WHERE g.user_id=u.id AND g.active AND (g.valid_until IS NULL OR g.valid_until>now())) gr ON true
 ORDER BY lower(u.full_name), u.id
"""


class _Desk:
    def __init__(self, connection):
        self.connection = connection

    def _run(self, sql, **params):
        return self.connection.execute(text(sql), {k: str(v) if isinstance(v, UUID) else v for k, v in params.items()})


class PostgresRoleBook(_Desk):
    def catalog(self):
        rows = self._run("""SELECT cc.code, cc.label, cc.group_name, cc.risk, cc.sensitive, (rc.capability_code IS NOT NULL) AS reserved, rc.reason AS reserved_reason
            FROM capability_catalog cc LEFT JOIN platform_reserved_capabilities rc ON rc.capability_code=cc.code
            WHERE cc.scope_types ? 'PLATFORM' ORDER BY cc.code""").mappings()
        return {r["code"]: dict(r) for r in rows}

    def _role(self, where, value):
        r = self._run(_ROLE + where + " GROUP BY r.id", v=value).mappings().first()
        return TeamRole(r["id"], r["code"], r["label"], r["description"], r["kind"], r["status"], int(r["version"]), tuple(r["capabilities"])) if r else None

    def role(self, role_id, *, lock=False):
        role = self._role("r.id=:v", role_id)
        if role and lock:
            self._run("SELECT 1 FROM rbac_roles WHERE id=:id FOR UPDATE", id=role_id)
        return role

    def role_named(self, code):
        return self._role("r.code=:v", code)

    def overview(self):
        return [dict(r) for r in self._run("""SELECT r.id, r.code, r.label, r.description, r.kind, r.status, r.version, r.updated_at, r.archived_at,
              coalesce(array_agg(DISTINCT rc.capability_code) FILTER (WHERE rc.capability_code IS NOT NULL), '{}') AS capabilities,
              count(DISTINCT a.user_id) FILTER (WHERE a.active AND a.school_id IS NULL) AS active_users
            FROM rbac_roles r LEFT JOIN rbac_role_capabilities rc ON rc.role_id=r.id LEFT JOIN rbac_assignments a ON a.role_id=r.id
            WHERE r.level='PLATFORM' GROUP BY r.id ORDER BY (r.kind='PLATFORM_STANDARD') DESC, r.status, lower(r.label)""").mappings()]

    def holders(self, role_id):
        return list(self._run("SELECT DISTINCT user_id FROM rbac_assignments WHERE role_id=:r AND active AND school_id IS NULL", r=role_id).scalars())

    def _allow(self, role_id, capabilities):
        for code in capabilities:
            self._run("INSERT INTO rbac_role_capabilities(role_id,capability_code) VALUES(:r,:c)", r=role_id, c=code)

    def add_role(self, code, label, description, capabilities, *, by, cloned_from=None):
        try:
            role_id = self._run("""INSERT INTO rbac_roles(code,label,description,level,kind,status,created_by_user_id,cloned_from_role_id)
                VALUES(:c,:l,:d,'PLATFORM','PLATFORM_CUSTOM','DRAFT',:u,:src) RETURNING id""", c=code, l=label, d=description, u=by, src=cloned_from).scalar_one()
        except IntegrityError as exc:      # two creations of the same code at once: the unique index decides
            raise RuleViolation(CODE_TAKEN) from exc
        self._allow(role_id, capabilities)
        return role_id

    def change_role(self, role_id, label, description, capabilities):
        self._run("UPDATE rbac_roles SET label=:l, description=:d, version=version+1, updated_at=now() WHERE id=:id", l=label, d=description, id=role_id)
        self._run("DELETE FROM rbac_role_capabilities WHERE role_id=:id", id=role_id)
        self._allow(role_id, capabilities)

    def set_role_status(self, role_id, status):
        self._run("""UPDATE rbac_roles SET status=CAST(:s AS varchar), version=version+1, updated_at=now(),
            archived_at=CASE WHEN CAST(:s AS varchar)='ARCHIVED' THEN now() ELSE archived_at END WHERE id=:id""", s=status, id=role_id)


class PostgresMemberBook(_Desk):
    # The Manager lock is always taken before any account lock: no deadlock, and two removals never leave zero Manager.
    def lock_managers(self):
        self._run("SELECT pg_advisory_xact_lock(hashtext('edusync:platform:managers'))")

    def lock_account(self, user_id):
        self._run("SELECT 1 FROM users WHERE id=:u FOR UPDATE", u=user_id)

    def account(self, user_id, *, lock=False):
        return self._run("SELECT id, full_name, email::text AS email, active FROM users WHERE id=:u" + (" FOR UPDATE" if lock else ""), u=user_id).mappings().first()

    def email_known(self, email):
        return bool(self._run("SELECT 1 FROM users WHERE lower(email::text)=:e", e=email).first())

    def usable(self, user_id):
        return not self._run("""SELECT 1 FROM users u LEFT JOIN platform_account_status ps ON ps.user_id=u.id
            WHERE u.id=:u AND (NOT u.active OR coalesce(ps.status,'ACTIVE')='SUSPENDED')""", u=user_id).first()

    def create_account(self, email, full_name, password_hash, *, must_change_password):
        try:
            return self._run("""INSERT INTO users(email,full_name,password_hash,active,is_platform_admin,must_change_password,password_set_by)
                VALUES(:e,:n,:p,true,true,:mcp,'PLATFORM') RETURNING id""", e=email, n=full_name, p=password_hash, mcp=must_change_password).scalar_one()
        except IntegrityError as exc:      # two simultaneous creations of the same address: the unique e-mail index decides
            raise RuleViolation(EMAIL_TAKEN) from exc

    def set_password(self, user_id, password_hash):
        self._run("UPDATE users SET password_hash=:p, version=version+1, must_change_password=true, password_set_by='PLATFORM' WHERE id=:u", p=password_hash, u=user_id)

    def set_platform_account(self, user_id, on):
        self._run("UPDATE users SET is_platform_admin=:on WHERE id=:u", on=on, u=user_id)

    def status(self, user_id):
        return self._run("SELECT status FROM platform_account_status WHERE user_id=:u FOR UPDATE", u=user_id).scalar_one_or_none() or "ACTIVE"

    def set_status(self, user_id, status, *, reason, by):
        self._run("""INSERT INTO platform_account_status(user_id,status,reason,changed_by_user_id) VALUES(:u,:s,:r,:by)
            ON CONFLICT (user_id) DO UPDATE SET status=EXCLUDED.status, reason=EXCLUDED.reason, changed_by_user_id=EXCLUDED.changed_by_user_id,
              changed_at=now(), version=platform_account_status.version+1""", u=user_id, s=status, r=reason, by=by)

    def school_memberships(self, user_id):
        return int(self._run("SELECT count(*) FROM school_memberships WHERE user_id=:u AND active", u=user_id).scalar_one())

    def invitation_state(self, user_id):
        return self._run("SELECT " + _INVITATION_STATE.replace("{u}", "CAST(:u AS uuid)"), u=user_id).scalar()

    def end_invitations(self, user_id):
        return self._run("""UPDATE account_tokens SET revoked_at=now(), revoked_reason='PLATFORM_ACCESS_REVOKED'
            WHERE user_id=:u AND purpose='INVITATION' AND school_id IS NULL AND used_at IS NULL AND revoked_at IS NULL""", u=user_id).rowcount

    def permissions_of(self, user_id):
        from edusync.bootstrap.dependencies import platform_permissions
        return platform_permissions(self.connection, user_id)

    def _assigned(self, user_id, more=""):
        return self._run("""SELECT r.code FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
            WHERE a.user_id=:u AND a.school_id IS NULL AND r.level='PLATFORM'""" + more + " ORDER BY r.code", u=user_id).scalars().all()

    def is_member(self, user_id):
        return bool(self._assigned(user_id, " AND a.active"))

    def ever_member(self, user_id):
        return bool(self._assigned(user_id))

    def active_role_codes(self, user_id):
        return list(self._assigned(user_id, " AND a.active AND r.status='ACTIVE' AND " + _IN_FORCE))

    def holds_role(self, user_id, code):
        return code in self._assigned(user_id, " AND a.active")

    def active_managers(self, exclude=None):
        return int(self._run("""SELECT count(DISTINCT a.user_id) FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
            JOIN users u ON u.id=a.user_id LEFT JOIN platform_account_status ps ON ps.user_id=a.user_id
            WHERE r.code=:m AND r.level='PLATFORM' AND r.status='ACTIVE' AND a.school_id IS NULL AND a.active AND """ + _IN_FORCE + """
              AND u.active AND coalesce(ps.status,'ACTIVE')='ACTIVE' AND (CAST(:x AS uuid) IS NULL OR a.user_id<>:x)""", m=MANAGER_ROLE, x=exclude).scalar_one())

    def give_role(self, user_id, role_id, *, by, reason):
        held = self._run("""SELECT id, active FROM rbac_assignments WHERE user_id=:u AND role_id=:r AND school_id IS NULL
            ORDER BY created_at DESC LIMIT 1 FOR UPDATE""", u=user_id, r=role_id).mappings().first()
        if held and held["active"]:
            return False
        if held:
            self._run("""UPDATE rbac_assignments SET active=true, valid_from=now(), valid_until=NULL, granted_by_user_id=:by, reason=:reason,
                version=version+1, updated_at=now() WHERE id=:id""", id=held["id"], by=by, reason=reason)
        else:
            new_id = self._run("INSERT INTO rbac_assignments(user_id,role_id,granted_by_user_id,reason) VALUES(:u,:r,:by,:reason) RETURNING id",
                               u=user_id, r=role_id, by=by, reason=reason).scalar_one()
            self._run("INSERT INTO rbac_assignment_scopes(assignment_id,scope_type,scope_value) VALUES(:id,'PLATFORM',NULL)", id=new_id)
        return True

    def end_role(self, user_id, code, reason):
        held = self._run("""SELECT a.id FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
            WHERE a.user_id=:u AND a.school_id IS NULL AND a.active AND r.code=:c AND r.level='PLATFORM' FOR UPDATE OF a""", u=user_id, c=code).first()
        if held:
            self._run("UPDATE rbac_assignments SET active=false, reason=:r, version=version+1, updated_at=now() WHERE id=:id", id=held[0], r=reason)
        return bool(held)

    def end_all_roles(self, user_id, reason):
        return list(self._run("""UPDATE rbac_assignments a SET active=false, reason=:r, version=a.version+1, updated_at=now()
            FROM rbac_roles r WHERE r.id=a.role_id AND r.level='PLATFORM' AND a.user_id=:u AND a.school_id IS NULL AND a.active RETURNING r.code""", u=user_id, r=reason).scalars())

    def grant(self, user_id, capability, until, *, by, reason):
        self._run("""INSERT INTO platform_capability_grants(user_id, capability_code, valid_until, granted_by_user_id, reason)
            VALUES(:u, :c, :until, :by, :r)""", u=user_id, c=capability, until=until, by=by, r=reason)

    def end_grant(self, user_id, capability, *, by, reason):
        return self._run("""UPDATE platform_capability_grants SET active=false, ended_at=now(), ended_by_user_id=:by, end_kind='REVOKED',
              end_reason=:r, version=version+1 WHERE user_id=:u AND capability_code=:c AND active""", u=user_id, c=capability, by=by, r=reason).rowcount

    def end_grants(self, user_id, *, by, reason):
        return list(self._run("""UPDATE platform_capability_grants SET active=false, ended_at=now(), ended_by_user_id=:by,
          end_kind='ACCESS_REMOVED', end_reason=:r, version=version+1 WHERE user_id=:u AND active RETURNING capability_code""", u=user_id, by=by, r=reason).scalars())

    def expire_grants(self):
        # The UPDATE locks each row: two concurrent sweeps never return the same grant twice.
        return self._run("""UPDATE platform_capability_grants SET active=false, ended_at=now(), end_kind='EXPIRED', end_reason='Échéance atteinte', version=version+1
            WHERE active AND valid_until IS NOT NULL AND valid_until<=now() RETURNING user_id, capability_code, valid_until""").mappings().all()

    def end_session(self, user_id, session_id):
        return bool(self._run("""UPDATE user_device_sessions SET revoked_at=coalesce(revoked_at,now()),revoked_reason='PLATFORM_ADMIN_REVOKED'
            WHERE id=:s AND user_id=:u AND school_id IS NULL AND organisation_id IS NULL AND revoked_at IS NULL""", s=session_id, u=user_id).rowcount)

    def end_sessions(self, user_id, reason, *, every_space=False):
        return self._run("""UPDATE user_device_sessions SET revoked_at=coalesce(revoked_at,now()),revoked_reason=coalesce(revoked_reason,:r)
            WHERE user_id=:u AND revoked_at IS NULL""" + ("" if every_space else " AND school_id IS NULL AND organisation_id IS NULL"), u=user_id, r=reason).rowcount


class PostgresTeamReader(_Desk):
    def _rows(self, sql, **params):
        return [dict(r) for r in self._run(sql, **params).mappings()]

    def identity(self, user_id):
        return self._run("SELECT id, email, full_name FROM users WHERE id=:u", u=user_id).mappings().one()

    def avatar(self, user_id):
        return self._run("SELECT sha256 FROM user_avatars WHERE user_id=:u", u=user_id).scalar()

    def my_roles(self, user_id):
        return self._rows("""SELECT r.code, r.label, r.kind FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
            WHERE a.user_id=:u AND a.school_id IS NULL AND a.active AND r.level='PLATFORM' AND r.status='ACTIVE' AND """ + _IN_FORCE + " ORDER BY r.label", u=user_id)

    @staticmethod
    def _search(words):
        return ([_SEARCH_KEY + f" LIKE '%' || edusync_search_key(CAST(:w{i} AS text)) || '%'" for i in range(len(words))], {f"w{i}": w for i, w in enumerate(words)})

    def _wanted(self, wanted):
        where, params = self._search(wanted.words)
        where.append(_MEMBER)
        if wanted.status:
            where.append(_MEMBER_STATUS[wanted.status])
        if wanted.role:
            where.append("""EXISTS (SELECT 1 FROM rbac_assignments fa JOIN rbac_roles fr ON fr.id=fa.role_id AND fr.code=:role
                             WHERE fa.user_id=u.id AND fa.school_id IS NULL AND fa.active)""")
            params["role"] = wanted.role
        return where, params

    def count(self, wanted):
        where, params = self._wanted(wanted)
        return int(self._run("SELECT count(*) FROM users u WHERE " + " AND ".join(where), **params).scalar_one())

    def page(self, wanted, after, limit):
        where, params = self._wanted(wanted)
        if after:
            where.append("(lower(u.full_name), u.id) > (CAST(:k1 AS text), CAST(:kid AS uuid))")
            params |= {"k1": after[0], "kid": after[1]}
        sql = _USERS_PAGE.format(where=" AND ".join(where), pending=_PENDING, invitation=_INVITATION_STATE.replace("{u}", "u.id"))
        return [{**r, "roles": list(r["roles"]), "role_labels": list(r["role_labels"]), "grants_count": int(r["grants_count"])} for r in self._rows(sql, lim=limit, **params)]

    def candidates(self, words):
        where, params = self._search(words)
        return self._rows("""SELECT u.id, u.full_name, u.email::text AS email, u.active,
              (SELECT count(*) FROM school_memberships m WHERE m.user_id=u.id AND m.active) AS schools_count,
              (SELECT s.name FROM school_memberships m JOIN schools s ON s.id=m.school_id WHERE m.user_id=u.id AND m.active
                ORDER BY lower(s.name) LIMIT 1) AS first_school
            FROM users u WHERE """ + " AND ".join([*where, "NOT " + _MEMBER]) + " ORDER BY lower(u.full_name), u.id LIMIT 10", **params)

    def member(self, user_id):
        return self._run("""SELECT u.id, u.email, u.full_name, u.active AS account_active, u.created_at,
              coalesce(ps.status,'ACTIVE') AS platform_status, ps.reason AS status_reason, ps.changed_at AS status_changed_at
            FROM users u LEFT JOIN platform_account_status ps ON ps.user_id=u.id WHERE u.id=:u""", u=user_id).mappings().first()

    def activity(self, user_id):
        return self._run("SELECT coalesce(u.must_change_password,false) must_change_password, " + _INVITATION_STATE.replace("{u}", "u.id") + """ AS invitation_state,
              (SELECT max(d.last_seen_at) FROM user_device_sessions d WHERE d.user_id=u.id AND d.school_id IS NULL AND d.organisation_id IS NULL) last_activity,
              (SELECT count(*) FROM school_memberships m WHERE m.user_id=u.id AND m.active) school_memberships FROM users u WHERE u.id=:u""", u=user_id).mappings().one()

    def roles_of(self, user_id):
        return self._rows("""SELECT r.code, r.label, r.kind, r.status, a.active, a.created_at, a.reason
            FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
            WHERE a.user_id=:u AND a.school_id IS NULL AND r.level='PLATFORM' ORDER BY a.active DESC, r.label""", u=user_id)

    def role_rights(self, codes):
        rows = self._rows("""SELECT r.code, r.label, coalesce(array_agg(rc.capability_code) FILTER (WHERE rc.capability_code IS NOT NULL), '{}') caps
            FROM rbac_roles r LEFT JOIN rbac_role_capabilities rc ON rc.role_id=r.id
            WHERE r.level='PLATFORM' AND r.code = ANY(:codes) GROUP BY r.code, r.label""", codes=list(codes)) if codes else []
        return {r["code"]: {"label": r["label"], "caps": set(r["caps"])} for r in rows}

    def grants_of(self, user_id):
        return self._rows("""SELECT g.capability_code, g.valid_from, g.valid_until, g.reason, g.created_at,
              u.full_name AS granted_by FROM platform_capability_grants g LEFT JOIN users u ON u.id=g.granted_by_user_id
            WHERE g.user_id=:u AND g.active AND (g.valid_until IS NULL OR g.valid_until>now()) ORDER BY g.capability_code""", u=user_id)

    def last_rights_change(self, user_id):
        return self._run("""SELECT a.occurred_at, a.action, u.full_name AS actor FROM audit_events a LEFT JOIN users u ON u.id=a.actor_user_id
            WHERE a.entity_id=:u AND a.action IN ('PLATFORM_ROLE_ASSIGNED','PLATFORM_ROLE_REVOKED','PLATFORM_CAPABILITY_GRANTED',
              'PLATFORM_CAPABILITY_REVOKED','PLATFORM_CAPABILITY_GRANT_EXPIRED','PLATFORM_USER_CREATED','PLATFORM_MEMBER_ADDED','PLATFORM_ACCESS_REVOKED')
            ORDER BY a.occurred_at DESC LIMIT 1""", u=user_id).mappings().first()

    def sessions(self, user_id):
        return self._rows("""SELECT id, label, created_at, last_seen_at FROM user_device_sessions
            WHERE user_id=:u AND school_id IS NULL AND organisation_id IS NULL AND revoked_at IS NULL ORDER BY last_seen_at DESC LIMIT 50""", u=user_id)

    def history(self, user_id):
        return self._rows("""SELECT a.occurred_at, a.action, a.reason, u.full_name AS actor FROM audit_events a
            LEFT JOIN users u ON u.id=a.actor_user_id WHERE a.entity_id=:u OR (a.actor_user_id=:u AND a.entity_type='UserSecurity')
            ORDER BY a.occurred_at DESC LIMIT 30""", u=user_id)


class PostgresTeamJournal(_Desk):
    def first_result(self, actor, key, action):
        return self._run("""SELECT new_json FROM audit_events WHERE idempotency_key=:k AND action=:a AND actor_user_id=:u
            ORDER BY occurred_at LIMIT 1""", k=key, a=action, u=actor.user_id).scalar()

    def record(self, actor, action, entity_type, entity_id, *, reason=None, old=None, new=None, key=None):
        PostgresAuditRepository(self.connection).append(AuditRecord(
            action=action, entity_type=entity_type, entity_id=entity_id, actor_user_id=actor.user_id, school_id=None, source=actor.source, reason=reason,
            old_data=old, new_data=new, correlation_id=actor.correlation_id, idempotency_key=key))

    def record_expiry(self, user_id, old):
        PostgresAuditRepository(self.connection).append(AuditRecord(action="PLATFORM_CAPABILITY_GRANT_EXPIRED", entity_type="User", entity_id=user_id,
                                                                    actor_user_id=None, school_id=None, source="SYSTEM", old_data=old))


class SystemPasswords:
    def temporary(self):
        return new_temporary_password()

    def unusable(self):
        return secrets.token_urlsafe(32)

    def hash(self, password):
        return hash_password(password)


class EmailInvitations:
    def __init__(self, connection, settings):
        self.connection, self.settings = connection, settings

    @property
    def available(self):
        return email_available(self.settings)

    def send(self, *, user_id, email, full_name, created_by):
        account_links(self.connection, self.settings).send(INVITATION, user_id=user_id, email=email, full_name=full_name, created_by=created_by)


class EmailPasswordLinks(EmailInvitations):
    def send(self, *, user_id, email, full_name, created_by):
        account_links(self.connection, self.settings).send(PASSWORD_RESET, user_id=user_id, email=email, full_name=full_name, created_by=created_by)


class PasswordAttempts:
    def __init__(self, settings):
        self.settings = settings

    def lift(self, email):
        LoginAttemptGuard(self.settings.redis_url).success(email, "")


def role_commands(connection) -> RoleCommands:
    return RoleCommands(PostgresRoleBook(connection), PostgresMemberBook(connection), PostgresTeamJournal(connection))


def member_commands(connection, settings) -> MemberCommands:
    return MemberCommands(PostgresRoleBook(connection), PostgresMemberBook(connection), PostgresTeamJournal(connection), SystemPasswords(),
                          EmailInvitations(connection, settings))


def rescue_commands(connection, settings) -> RescueCommands:
    return RescueCommands(PostgresMemberBook(connection), PostgresTeamJournal(connection), SystemPasswords(), platform_mfa(connection, settings),
                          lambda user_id: PostgresTeamReader(connection).identity(user_id)["full_name"], EmailPasswordLinks(connection, settings), PasswordAttempts(settings))


def team_queries(connection, settings) -> TeamQueries:
    return TeamQueries(PostgresTeamReader(connection), PostgresRoleBook(connection), PostgresMemberBook(connection), PostgresTeamJournal(connection),
                       platform_mfa(connection, settings))
