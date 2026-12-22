"""SQL of webhooks.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text



class PostgresCommunicationsWebhookDesk:
    def __init__(self, connection):
        self.connection = connection

    def insert_provider_receipts(self, params):
        return self.connection.execute(text("""INSERT INTO provider_receipts(provider_code, provider_message_id, provider_status, status)
            VALUES ('sms', :m, :ps, :st) ON CONFLICT (provider_code, provider_message_id, provider_status) DO NOTHING"""), params)
