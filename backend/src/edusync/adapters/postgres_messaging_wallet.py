"""SMS wallet: the single call to the database function school_sms_wallet_apply (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text

_SQL = text("""SELECT * FROM school_sms_wallet_apply(
    CAST(:school AS uuid), CAST(:movement AS text), CAST(:quantity AS integer), CAST(:key AS text), CAST(:actor AS uuid),
    CAST(:source_type AS text), CAST(:source_id AS uuid), CAST(:reference AS text), CAST(:reason AS text),
    CAST(:provider_message_id AS text), CAST(:direction AS text), CAST(:provider_cost AS numeric), CAST(:provider_cost_currency AS text),
    CAST(:commercial_price AS numeric), CAST(:commercial_currency AS text))""")


class PostgresMessagingWalletDesk:
    def __init__(self, connection):
        self.connection = connection

    def apply(self, params):
        return self.connection.execute(_SQL, params).mappings().one()
