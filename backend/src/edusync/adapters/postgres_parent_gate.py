"""Accounts, sessions, codes and links of the parents (platform connection: a phone may belong to several schools)."""
from __future__ import annotations

from uuid import uuid4

from sqlalchemy import text

from edusync.modules.parents.domain.access import WaitingCode
from edusync.modules.parents.ports.gate import Account, Link, Session

_ACCOUNT = "a.id AS account_id,a.phone,a.full_name,a.password_hash,a.version"
_LIVE = f"""SELECT s.id AS session_id,{_ACCOUNT} FROM parent_sessions s JOIN parent_accounts a ON a.id=s.account_id
            WHERE s.revoked_at IS NULL AND a.active AND s.account_version=a.version"""


def _account(row) -> Account | None:
    return Account(str(row["account_id"]), row["phone"], row["full_name"], row["password_hash"], row["version"]) if row else None


def _session(row) -> Session | None:
    return Session(str(row["session_id"]), _account(row)) if row else None


class PostgresParentGate:
    def __init__(self, conn):
        self.conn = conn

    def _run(self, sql: str, **params):
        return self.conn.execute(text(sql), params)

    def waiting_codes(self, phone):
        return [WaitingCode(str(r["id"]), str(r["school_id"]), str(r["guardian_id"]), r["full_name"], r["code_hash"], r["failures"], r["expires_at"])
                for r in self._run("""SELECT c.* FROM parent_codes c JOIN schools s ON s.id=c.school_id AND s.status='ACTIVE'
                    WHERE c.phone=:p AND c.used_at IS NULL AND c.cancelled_at IS NULL ORDER BY c.created_at DESC""", p=phone).mappings()]

    def count_failure(self, phone):
        self._run("UPDATE parent_codes SET failures=failures+1 WHERE phone=:p AND used_at IS NULL AND cancelled_at IS NULL", p=phone)

    def use_code(self, code_id):
        return self._run("UPDATE parent_codes SET used_at=now() WHERE id=:i AND used_at IS NULL AND cancelled_at IS NULL", i=code_id).rowcount == 1

    def account(self, phone):
        return _account(self._run(f"SELECT {_ACCOUNT} FROM parent_accounts a WHERE a.phone=:p AND a.active", p=phone).mappings().first())

    def create_account(self, phone, full_name, password_hash):
        return _account(self._run("""INSERT INTO parent_accounts(phone,full_name,password_hash) VALUES(:p,:n,:h)
            RETURNING id AS account_id,phone,full_name,password_hash,version""", p=phone, n=full_name, h=password_hash).mappings().one())

    def change_password(self, account_id, password_hash):
        self._run("UPDATE parent_sessions SET revoked_at=now(),revoked_reason='PASSWORD_CHANGED' WHERE account_id=:i AND revoked_at IS NULL", i=account_id)
        return _account(self._run("""UPDATE parent_accounts SET password_hash=:h,version=version+1,updated_at=now() WHERE id=:i
            RETURNING id AS account_id,phone,full_name,password_hash,version""", i=account_id, h=password_hash).mappings().one())

    def link(self, account_id, school_id, guardian_id):
        # one person of the school, one account: whoever holds the newest paper of the school takes the place
        self._run("""UPDATE parent_links SET withdrawn_at=now(),withdrawn_reason='REPLACED' WHERE school_id=:s AND guardian_id=:g AND withdrawn_at IS NULL""",
                  s=school_id, g=guardian_id)
        self._run("INSERT INTO parent_links(account_id,school_id,guardian_id) VALUES(:a,:s,:g)", a=account_id, s=school_id, g=guardian_id)

    def withdraw_links(self, account_id, reason):
        self._run("UPDATE parent_links SET withdrawn_at=now(),withdrawn_reason=:r WHERE account_id=:a AND withdrawn_at IS NULL", a=account_id, r=reason)

    def links(self, account_id):
        rows = self._run("""SELECT l.school_id,s.name,l.guardian_id,school_finance_active(l.school_id) AS finance,
                 EXISTS(SELECT 1 FROM saas_entitlements e WHERE e.school_id=l.school_id AND e.module_code='ACADEMIC' AND e.status='ACTIVE'
                        AND e.starts_at<=now() AND (e.ends_at IS NULL OR e.ends_at>now())) AS pedagogy
            FROM parent_links l JOIN schools s ON s.id=l.school_id AND s.status='ACTIVE'
            WHERE l.account_id=:a AND l.withdrawn_at IS NULL
              AND EXISTS(SELECT 1 FROM saas_entitlements e WHERE e.school_id=l.school_id AND e.module_code='PARENT_PORTAL' AND e.status='ACTIVE'
                         AND e.starts_at<=now() AND (e.ends_at IS NULL OR e.ends_at>now()))
            ORDER BY s.name,l.linked_at""", a=account_id).mappings()
        return [Link(str(r["school_id"]), r["name"], str(r["guardian_id"]), bool(r["finance"]), bool(r["pedagogy"])) for r in rows]

    def open_session(self, account, token_hash, label):
        return str(self._run("INSERT INTO parent_sessions(account_id,token_hash,label,account_version) VALUES(:a,:t,:l,:v) RETURNING id",
                             a=account.id, t=token_hash, l=label[:160], v=account.version).scalar_one())

    def session(self, token_hash):
        found = _session(self._run(_LIVE + " AND s.token_hash=:t", t=token_hash).mappings().first())
        if found:
            self._run("UPDATE parent_sessions SET last_seen_at=now() WHERE id=:i", i=found.id)
        return found

    def session_by_id(self, session_id):
        return _session(self._run(_LIVE + " AND s.id=:i", i=session_id).mappings().first())

    def close_session(self, token_hash):
        self._run("UPDATE parent_sessions SET revoked_at=now(),revoked_reason='LOGOUT' WHERE token_hash=:t AND revoked_at IS NULL", t=token_hash)

    def keep_device(self, session_id, fingerprint, seal):
        self._run("UPDATE parent_devices SET revoked_at=now(),revoked_reason='REPLACED' WHERE (token_hash=:h OR session_id=:s) AND revoked_at IS NULL", h=fingerprint, s=session_id)
        device_id = str(uuid4())
        self._run("INSERT INTO parent_devices(id,session_id,token_hash,token_ciphertext) VALUES(:i,:s,:h,:c)", i=device_id, s=session_id, h=fingerprint, c=seal(device_id))

    def silence_devices(self, session_id):
        self._run("UPDATE parent_devices SET revoked_at=now(),revoked_reason='PARENT' WHERE session_id=:s AND revoked_at IS NULL", s=session_id)
