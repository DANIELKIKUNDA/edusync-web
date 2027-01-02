-- Owner, 2027-01-02: the same person rings on the same phone in each of their spaces (the platform, then a school). The former
-- index allowed one registration per person and phone, all spaces together: the second space was refused.
CREATE UNIQUE INDEX IF NOT EXISTS uq_push_subscription_space
  ON push_subscriptions(user_id, coalesce(school_id, '00000000-0000-0000-0000-000000000000'::uuid), endpoint_hash) WHERE revoked_at IS NULL;
DROP INDEX IF EXISTS uq_push_subscription_active;
