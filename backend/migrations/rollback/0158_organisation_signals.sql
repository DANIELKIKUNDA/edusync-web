-- Rollback of 0158 (manual, owner decision only: the alerts of the organisations and their history are LOST; no school loses
-- anything; the code must be rolled back too).
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['user_device_sessions','users','organisations','organisation_members'] LOOP
    EXECUTE format('DROP POLICY IF EXISTS worker_organisation_rings ON %I', t);
  END LOOP;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_worker') THEN
    REVOKE SELECT (id,user_id,organisation_id,user_version,revoked_at,expires_at) ON user_device_sessions FROM edusync_worker;
    REVOKE SELECT (id,active,version) ON users FROM edusync_worker;
    REVOKE SELECT (id,name,status) ON organisations FROM edusync_worker;
    REVOKE SELECT (organisation_id,user_id,withdrawn_at) ON organisation_members FROM edusync_worker;
  END IF;
END $$;
DROP TABLE IF EXISTS organisation_rings, organisation_devices, organisation_signal_reads, organisation_signals, organisation_measures, organisation_watch_days;
DELETE FROM schema_migrations WHERE version='0158_organisation_signals';
