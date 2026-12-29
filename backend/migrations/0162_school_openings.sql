-- A school asks to open its space (owner, 2026-12-28). Additive only. Nothing is created before the platform accepts.
-- Read and written by the platform's role only: a school never sees the requests of others.
CREATE SEQUENCE IF NOT EXISTS school_opening_seq;
CREATE TABLE IF NOT EXISTS school_opening_requests (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  reference varchar(16) NOT NULL UNIQUE,
  school_name varchar(160) NOT NULL,
  province varchar(120) NOT NULL,
  city varchar(120) NOT NULL,
  person_name varchar(160) NOT NULL,
  person_function varchar(120),
  phone varchar(20) NOT NULL,
  email varchar(320) NOT NULL,
  finance boolean NOT NULL,
  pedagogy boolean NOT NULL,
  parents boolean NOT NULL,
  status varchar(16) NOT NULL DEFAULT 'WAITING' CHECK (status IN ('WAITING','ACCEPTED','REFUSED')),
  refused_reason varchar(500),
  school_id uuid REFERENCES schools(id) ON DELETE SET NULL,
  decided_by uuid REFERENCES users(id),
  decided_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (finance OR pedagogy),
  CHECK ((status = 'WAITING') = (decided_at IS NULL)),
  CHECK (status <> 'REFUSED' OR refused_reason IS NOT NULL)
);
-- The same person asking twice for the same school is one request.
CREATE UNIQUE INDEX IF NOT EXISTS ux_school_opening_waiting ON school_opening_requests(lower(email), lower(school_name)) WHERE status = 'WAITING';
CREATE INDEX IF NOT EXISTS idx_school_opening_status ON school_opening_requests(status, created_at DESC);

ALTER TABLE school_opening_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE school_opening_requests FORCE ROW LEVEL SECURITY;
REVOKE ALL ON school_opening_requests FROM PUBLIC;
DROP POLICY IF EXISTS platform_access ON school_opening_requests;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_tenant') THEN
    REVOKE ALL ON school_opening_requests FROM edusync_tenant;
    REVOKE ALL ON SEQUENCE school_opening_seq FROM edusync_tenant;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_platform') THEN
    CREATE POLICY platform_access ON school_opening_requests TO edusync_platform USING (true) WITH CHECK (true);
    REVOKE ALL ON school_opening_requests FROM edusync_platform;
    GRANT SELECT, INSERT, UPDATE ON school_opening_requests TO edusync_platform;
    GRANT USAGE ON SEQUENCE school_opening_seq TO edusync_platform;
  END IF;
END $$;
