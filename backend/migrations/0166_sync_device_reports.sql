-- Synchronisation : ce que chaque appareil garde sans réseau (propriétaire, 31/12/2026, robot hors connexion). Additive only.
-- Each copy of the app (an « installation »: one browser or phone) sends a snapshot of its own queue for one member:
-- how many operations wait, since when, and the refusals still to settle. The school's « Synchronisation » screen reads
-- these rows; nothing else depends on them, and nothing here moves money or changes a right.
CREATE TABLE IF NOT EXISTS sync_device_reports (
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  installation_id uuid NOT NULL,
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  device_id uuid REFERENCES devices(id) ON DELETE SET NULL,        -- the authorized device, when this installation is one
  label varchar(160) NOT NULL,
  pending integer NOT NULL CHECK (pending BETWEEN 0 AND 100000),
  oldest_pending_at timestamptz,
  last_sync_at timestamptz,
  reported_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (school_id, installation_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_sync_device_reports_waiting ON sync_device_reports(school_id) WHERE pending > 0;

CREATE TABLE IF NOT EXISTS sync_device_refusals (
  school_id uuid NOT NULL,
  installation_id uuid NOT NULL,
  user_id uuid NOT NULL,
  operation_key varchar(180) NOT NULL,                              -- the Idempotency-Key of the refused operation
  label varchar(160) NOT NULL,
  reason varchar(300) NOT NULL,
  made_at timestamptz,
  first_seen_at timestamptz NOT NULL DEFAULT now(),
  settled_at timestamptz,                                           -- no longer in the device's snapshot: retried or set aside
  PRIMARY KEY (school_id, installation_id, user_id, operation_key),
  FOREIGN KEY (school_id, installation_id, user_id) REFERENCES sync_device_reports(school_id, installation_id, user_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_sync_device_refusals_open ON sync_device_refusals(school_id, first_seen_at DESC) WHERE settled_at IS NULL;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['sync_device_reports','sync_device_refusals'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format('REVOKE ALL ON %I FROM PUBLIC', t);
    EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', t);
    EXECUTE format($p$CREATE POLICY tenant_isolation ON %I USING (school_id = nullif(current_setting('app.current_school_id', true),'')::uuid)
                     WITH CHECK (school_id = nullif(current_setting('app.current_school_id', true),'')::uuid)$p$, t);
  END LOOP;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_tenant') THEN
    REVOKE ALL ON sync_device_reports, sync_device_refusals FROM edusync_tenant;
    GRANT SELECT, INSERT, UPDATE ON sync_device_reports, sync_device_refusals TO edusync_tenant;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_platform') THEN
    REVOKE ALL ON sync_device_reports, sync_device_refusals FROM edusync_platform;
  END IF;
END $$;
