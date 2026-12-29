-- The 30 free days of a school that opens its space by itself (owner, 2026-12-28). Additive only.
-- It counts days: nothing here closes a module. The schools opened before have no row, so nothing changes for them.
CREATE TABLE IF NOT EXISTS saas_trials (
  school_id uuid PRIMARY KEY REFERENCES schools(id) ON DELETE CASCADE,
  starts_on date NOT NULL,
  ends_on date NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (ends_on > starts_on)
);
ALTER TABLE saas_trials ENABLE ROW LEVEL SECURITY;
ALTER TABLE saas_trials FORCE ROW LEVEL SECURITY;
REVOKE ALL ON saas_trials FROM PUBLIC;
DROP POLICY IF EXISTS platform_access ON saas_trials;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_tenant') THEN
    REVOKE ALL ON saas_trials FROM edusync_tenant;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_platform') THEN
    CREATE POLICY platform_access ON saas_trials TO edusync_platform USING (true) WITH CHECK (true);
    REVOKE ALL ON saas_trials FROM edusync_platform;
    GRANT SELECT, INSERT ON saas_trials TO edusync_platform;
  END IF;
END $$;
