-- Rollback of 0168 (manual, owner decision only): one registration per person and phone again. The latest one is kept.
UPDATE push_subscriptions p SET revoked_at=now(), revoked_reason='TOKEN_REASSIGNED'
 WHERE p.revoked_at IS NULL AND EXISTS (SELECT 1 FROM push_subscriptions q WHERE q.user_id=p.user_id AND q.endpoint_hash=p.endpoint_hash AND q.revoked_at IS NULL
   AND (q.created_at, q.id) > (p.created_at, p.id));
CREATE UNIQUE INDEX IF NOT EXISTS uq_push_subscription_active ON push_subscriptions(user_id, endpoint_hash) WHERE revoked_at IS NULL;
DROP INDEX IF EXISTS uq_push_subscription_space;
DELETE FROM schema_migrations WHERE version = '0168_push_one_phone_several_spaces';
