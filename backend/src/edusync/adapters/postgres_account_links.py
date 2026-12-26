"""The account links on PostgreSQL (account_tokens keeps the digest only) and their e-mail through the outbox."""
from __future__ import annotations

from sqlalchemy import text

from edusync.adapters.postgres_messaging import messages
from edusync.modules.iam.application.account_links import AccountLinks
from edusync.modules.iam.domain.account_links import LinkRules
from edusync.shared.messaging.factory import channel_status
from edusync.shared.messaging.sealing import DELIVERY_SECRET, cipher

_OPEN = "t.token_hash=:h AND t.purpose=:p AND t.used_at IS NULL AND t.revoked_at IS NULL AND t.expires_at>now()"


class PostgresTokenBook:
    def __init__(self, connection):
        self.connection = connection

    def _run(self, sql, **params):
        return self.connection.execute(text(sql), {k: str(v) if k in ("u", "s", "m", "by") and v is not None else v for k, v in params.items()})

    def supersede(self, user_id, purpose):
        self.revoke(user_id, purpose, "SUPERSEDED")

    def add(self, *, user_id, purpose, digest, school_id, membership_id, created_by, expires_at):
        self._run("""INSERT INTO account_tokens(user_id, purpose, token_hash, school_id, membership_id, created_by, expires_at)
        VALUES (:u, :p, :h, :s, :m, :by, :exp)""", u=user_id, p=purpose, h=digest, s=school_id, m=membership_id, by=created_by, exp=expires_at)

    def open_one(self, digest, purpose):
        row = self._run(f"""SELECT t.id, t.user_id, t.school_id, t.membership_id, u.full_name, u.email, u.active, s.name AS school_name
        FROM account_tokens t JOIN users u ON u.id=t.user_id LEFT JOIN schools s ON s.id=t.school_id WHERE {_OPEN}""", h=digest, p=purpose).mappings().first()
        return dict(row) if row else None

    def take(self, digest, purpose):
        row = self._run(f"""SELECT t.id, t.user_id, t.school_id, t.membership_id FROM account_tokens t JOIN users u ON u.id=t.user_id
        WHERE {_OPEN} AND u.active FOR UPDATE OF t""", h=digest, p=purpose).mappings().first()
        if row is None:
            return None
        self._run("UPDATE account_tokens SET used_at=now() WHERE id=:id", id=str(row["id"]))
        return dict(row)

    def revoke(self, user_id, purpose, reason):
        return self._run("""UPDATE account_tokens SET revoked_at=now(), revoked_reason=:r
        WHERE user_id=:u AND purpose=:p AND used_at IS NULL AND revoked_at IS NULL""", u=user_id, p=purpose, r=reason).rowcount

    def identity(self, user_id):
        row = self._run("SELECT email, full_name FROM users WHERE id=:u AND active", u=user_id).mappings().first()
        return dict(row) if row else None


def email_available(settings) -> bool:
    return channel_status(settings)["email"]["state"] in ("CONFIGURED", "SIMULATED")


class _Post:
    def __init__(self, connection, settings):
        self.connection, self.settings = connection, settings

    @property
    def available(self):
        return email_available(self.settings)

    def request(self, school_id, message):
        seal = (lambda owner, plain: cipher(self.settings, DELIVERY_SECRET).encrypt(plain, owner=owner)) if message.secrets else None
        return messages(self.connection, seal=seal).request(school_id, message)


def account_links(connection, settings) -> AccountLinks:
    return AccountLinks(PostgresTokenBook(connection), _Post(connection, settings),
                        LinkRules(settings.public_app_url, settings.invitation_ttl_hours, settings.password_reset_ttl_minutes))
