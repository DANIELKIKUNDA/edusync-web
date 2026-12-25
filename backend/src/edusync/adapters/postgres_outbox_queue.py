"""The transactional outbox seen by its worker: claim one event, then record what happened to it."""
from __future__ import annotations

from sqlalchemy import text


class PostgresOutboxQueue:
    def __init__(self, connection):
        self.connection = connection

    def next_due(self):
        return self.connection.execute(text("""
          SELECT id,school_id,event_type,aggregate_type,aggregate_id,payload,correlation_id,causation_id,created_at,attempts
          FROM outbox_events
          WHERE published_at IS NULL AND dead_lettered_at IS NULL
            AND (next_attempt_at IS NULL OR next_attempt_at<=now())
            AND (locked_until IS NULL OR locked_until<now())
          ORDER BY created_at,id
          FOR UPDATE SKIP LOCKED LIMIT 1
        """)).mappings().first()

    def lease(self, params):
        return self.connection.execute(text("""UPDATE outbox_events SET processing_token=:t,locked_until=now()+(:lease||' seconds')::interval
                          WHERE id=:id"""), params)

    def mark_failed(self, params):
        return self.connection.execute(text("""UPDATE outbox_events SET attempts=:a,next_attempt_at=now()+(:d||' seconds')::interval,
              locked_until=NULL,processing_token=NULL,last_error_code='REDIS_UNAVAILABLE',
              dead_lettered_at=CASE WHEN :a>=:max THEN now() ELSE dead_lettered_at END
              WHERE id=:id AND processing_token=:t"""), params)

    def mark_published(self, params):
        return self.connection.execute(text("""UPDATE outbox_events SET published_at=now(),attempts=attempts+1,locked_until=NULL,
          processing_token=NULL,next_attempt_at=NULL,last_error_code=NULL
          WHERE id=:id AND processing_token=:t AND published_at IS NULL"""), params)
