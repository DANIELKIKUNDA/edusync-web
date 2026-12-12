-- EduSync — « Qui voit quoi dans mon école » (owner, 2026-12-12: « chaque école a sa propre politique » ; « le préfet et le
-- directeur ne doivent pas voir l'argent mais suivre la situation de chaque enfant » ; « tout dépend de l'école »).
-- For each public of the school, the level of what it sees about the pupils' payments:
--   0 nothing · 1 in order (for a fee and a month, no amount) · 2 + months late · 3 + amounts due · 4 full finance.
-- No row for a public = the school has not chosen: NOTHING changes for it (schools already in service stay as they are).
CREATE TABLE IF NOT EXISTS school_visibility_policies (
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  audience varchar(24) NOT NULL CHECK (audience IN ('TITULAIRE','ENSEIGNANT','DIRECTION_SECTION','DIRECTEUR_ETUDES','DIRECTEUR_DISCIPLINE')),
  level smallint NOT NULL CHECK (level BETWEEN 0 AND 4),
  updated_by_user_id uuid REFERENCES users(id),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (school_id, audience),
  CHECK (audience IN ('DIRECTION_SECTION','DIRECTEUR_ETUDES','DIRECTEUR_DISCIPLINE') OR level <= 3)
);
ALTER TABLE school_visibility_policies ENABLE ROW LEVEL SECURITY;
ALTER TABLE school_visibility_policies FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON school_visibility_policies;
CREATE POLICY tenant_isolation ON school_visibility_policies USING (school_id = current_setting('app.school_id', true)::uuid)
  WITH CHECK (school_id = current_setting('app.school_id', true)::uuid);
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_tenant') THEN
    GRANT SELECT, INSERT, UPDATE ON school_visibility_policies TO edusync_tenant;
  END IF;
  -- the sign-in (and the renewal) read it with the platform role, before any school context: read only
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_platform') THEN
    GRANT SELECT ON school_visibility_policies TO edusync_platform;
    DROP POLICY IF EXISTS school_visibility_policies_platform ON school_visibility_policies;
    CREATE POLICY school_visibility_policies_platform ON school_visibility_policies FOR SELECT TO edusync_platform USING (true);
  END IF;
END $$;
