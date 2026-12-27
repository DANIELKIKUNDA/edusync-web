-- The alerts of an organisation (owner, 2026-12-27): what differs between its schools is written once a day, told once, and
-- closed when it is settled. Additive only. No school reads or writes any of it; no pupil is ever named here.
CREATE TABLE IF NOT EXISTS organisation_watch_days (
  organisation_id uuid NOT NULL REFERENCES organisations(id) ON DELETE CASCADE,
  day date NOT NULL,
  ran_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organisation_id, day)
);

-- What each school was that day: « less than a month ago » needs a month ago.
CREATE TABLE IF NOT EXISTS organisation_measures (
  organisation_id uuid NOT NULL REFERENCES organisations(id) ON DELETE CASCADE,
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  day date NOT NULL,
  school_year varchar(40),
  pupils integer NOT NULL,
  unpaid numeric(5,1),
  PRIMARY KEY (organisation_id, school_id, day)
);

CREATE TABLE IF NOT EXISTS organisation_signals (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organisation_id uuid NOT NULL REFERENCES organisations(id) ON DELETE CASCADE,
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  kind varchar(16) NOT NULL,
  level varchar(8) NOT NULL CHECK (level IN ('WATCH','URGENT')),
  measure numeric(9,1) NOT NULL,
  title varchar(120) NOT NULL,
  body varchar(500) NOT NULL,
  first_on date NOT NULL,
  last_on date NOT NULL,
  told_on date NOT NULL,
  told_level varchar(8) NOT NULL CHECK (told_level IN ('WATCH','URGENT')),
  told_measure numeric(9,1) NOT NULL,
  settled_on date
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_organisation_signals_open ON organisation_signals(organisation_id, school_id, kind) WHERE settled_on IS NULL;
CREATE INDEX IF NOT EXISTS idx_organisation_signals_settled ON organisation_signals(organisation_id, settled_on DESC) WHERE settled_on IS NOT NULL;

-- When each person last opened the page.
CREATE TABLE IF NOT EXISTS organisation_signal_reads (
  organisation_id uuid NOT NULL REFERENCES organisations(id) ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  seen_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organisation_id, user_id)
);

-- A phone belongs to its session: signed out, it is silent.
CREATE TABLE IF NOT EXISTS organisation_devices (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  session_id uuid NOT NULL REFERENCES user_device_sessions(id) ON DELETE CASCADE,
  token_hash char(64) NOT NULL,
  token_ciphertext text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  last_used_at timestamptz,
  revoked_at timestamptz,
  revoked_reason varchar(48)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_organisation_devices ON organisation_devices(token_hash) WHERE revoked_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_organisation_devices_session ON organisation_devices(session_id) WHERE revoked_at IS NULL;

CREATE TABLE IF NOT EXISTS organisation_rings (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organisation_id uuid NOT NULL REFERENCES organisations(id) ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  words varchar(120) NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  push_state varchar(12) NOT NULL DEFAULT 'WAITING' CHECK (push_state IN ('WAITING','SENT','NO_DEVICE','FAILED')),
  push_attempts smallint NOT NULL DEFAULT 0,
  push_next_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_organisation_rings ON organisation_rings(push_next_at) WHERE push_state='WAITING';

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['organisation_watch_days','organisation_measures','organisation_signals','organisation_signal_reads','organisation_devices','organisation_rings'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format('REVOKE ALL ON %I FROM PUBLIC', t);
    EXECUTE format('DROP POLICY IF EXISTS platform_access ON %I', t);
    EXECUTE format('DROP POLICY IF EXISTS worker_access ON %I', t);
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_tenant') THEN
      EXECUTE format('REVOKE ALL ON %I FROM edusync_tenant', t);
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_platform') THEN
      EXECUTE format('CREATE POLICY platform_access ON %I TO edusync_platform USING (true) WITH CHECK (true)', t);
      EXECUTE format('REVOKE ALL ON %I FROM edusync_platform', t);
      EXECUTE format('GRANT SELECT, INSERT, UPDATE ON %I TO edusync_platform', t);
    END IF;
  END LOOP;
  FOREACH t IN ARRAY ARRAY['user_device_sessions','users','organisations','organisation_members'] LOOP
    EXECUTE format('DROP POLICY IF EXISTS worker_organisation_rings ON %I', t);
  END LOOP;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_worker') THEN
    REVOKE ALL ON organisation_rings, organisation_devices FROM edusync_worker;
    CREATE POLICY worker_access ON organisation_rings TO edusync_worker USING (true) WITH CHECK (true);
    CREATE POLICY worker_access ON organisation_devices TO edusync_worker USING (true) WITH CHECK (true);
    GRANT SELECT, UPDATE ON organisation_rings, organisation_devices TO edusync_worker;
    -- Read only, and only what says « this phone still belongs to somebody of this organisation ».
    FOREACH t IN ARRAY ARRAY['user_device_sessions','users','organisations','organisation_members'] LOOP
      EXECUTE format('CREATE POLICY worker_organisation_rings ON %I FOR SELECT TO edusync_worker USING (true)', t);
    END LOOP;
    GRANT SELECT (id,user_id,organisation_id,user_version,revoked_at,expires_at) ON user_device_sessions TO edusync_worker;
    GRANT SELECT (id,active,version) ON users TO edusync_worker;
    GRANT SELECT (id,name,status) ON organisations TO edusync_worker;
    GRANT SELECT (organisation_id,user_id,withdrawn_at) ON organisation_members TO edusync_worker;
  END IF;
END $$;
