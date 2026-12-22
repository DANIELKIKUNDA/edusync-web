"""SQL of account_links.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text



class PostgresAccountLinkDesk:
    def __init__(self, connection):
        self.connection = connection

    def revoke_previous_tokens(self, params):
        return self.connection.execute(text("""UPDATE account_tokens SET revoked_at=now(), revoked_reason='SUPERSEDED'
        WHERE user_id=:u AND purpose=:p AND used_at IS NULL AND revoked_at IS NULL"""), params)

    def create_token(self, params):
        return self.connection.execute(text("""INSERT INTO account_tokens(user_id, purpose, token_hash, school_id, membership_id, created_by, expires_at)
        VALUES (:u, :p, :h, :s, :m, :by, :exp)"""), params)

    def token_details(self, params):
        return self.connection.execute(text("""SELECT t.id, t.user_id, t.school_id, t.membership_id, u.full_name, u.email, u.active, s.name AS school_name
        FROM account_tokens t JOIN users u ON u.id=t.user_id LEFT JOIN schools s ON s.id=t.school_id
        WHERE t.token_hash=:h AND t.purpose=:p AND t.used_at IS NULL AND t.revoked_at IS NULL AND t.expires_at>now()"""), params).mappings().first()

    def usable_token(self, params):
        return self.connection.execute(text("""SELECT t.id, t.user_id, t.school_id, t.membership_id FROM account_tokens t JOIN users u ON u.id=t.user_id
        WHERE t.token_hash=:h AND t.purpose=:p AND t.used_at IS NULL AND t.revoked_at IS NULL AND t.expires_at>now() AND u.active
        FOR UPDATE OF t"""), params).mappings().first()

    def use_token(self, params):
        return self.connection.execute(text("UPDATE account_tokens SET used_at=now() WHERE id=:id"), params)

    def revoke_tokens(self, params):
        return self.connection.execute(text("""UPDATE account_tokens SET revoked_at=now(), revoked_reason=:r
        WHERE user_id=:u AND purpose=:p AND used_at IS NULL AND revoked_at IS NULL"""), params).rowcount

    def active_user_identity(self, params):
        return self.connection.execute(text("SELECT email, full_name FROM users WHERE id=:u AND active"), params).mappings().first()
