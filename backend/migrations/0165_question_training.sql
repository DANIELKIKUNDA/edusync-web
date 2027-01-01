-- The team trains the question engine (owner, 2026-12-31). Additive only.
-- question_heard says neither the school nor the person, and the names are taken out before it is written: there is nothing here to
-- join to a pupil. What nobody has asked for 90 days is erased.
CREATE TABLE IF NOT EXISTS question_heard (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  kind varchar(12) NOT NULL CHECK (kind IN ('UNCLEAR','WRONG')),
  words varchar(400) NOT NULL,
  unknown text[] NOT NULL DEFAULT '{}',
  times integer NOT NULL DEFAULT 1 CHECK (times > 0),
  first_on date NOT NULL DEFAULT CURRENT_DATE,
  last_on date NOT NULL DEFAULT CURRENT_DATE,
  state varchar(12) NOT NULL DEFAULT 'WAITING' CHECK (state IN ('WAITING','TAUGHT','SET_ASIDE')),
  UNIQUE (kind, words)
);
CREATE INDEX IF NOT EXISTS idx_question_heard_last ON question_heard(last_on);

-- Never erased: a lesson taken back keeps who gave it and who took it back.
CREATE TABLE IF NOT EXISTS question_sayings (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  said varchar(200) NOT NULL CHECK (btrim(said) <> ''),
  means varchar(200) NOT NULL DEFAULT '',
  whole boolean NOT NULL DEFAULT false,
  taught_by uuid REFERENCES users(id),
  taught_at timestamptz NOT NULL DEFAULT now(),
  withdrawn_by uuid REFERENCES users(id),
  withdrawn_at timestamptz,
  CHECK (NOT whole OR means <> '')
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_question_sayings_now ON question_sayings(said) WHERE withdrawn_at IS NULL;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['question_heard','question_sayings'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format('REVOKE ALL ON %I FROM PUBLIC', t);
    EXECUTE format('DROP POLICY IF EXISTS platform_access ON %I', t);
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_tenant') THEN
      EXECUTE format('REVOKE ALL ON %I FROM edusync_tenant', t);
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_platform') THEN
      EXECUTE format('CREATE POLICY platform_access ON %I TO edusync_platform USING (true) WITH CHECK (true)', t);
      EXECUTE format('REVOKE ALL ON %I FROM edusync_platform', t);
      EXECUTE format('GRANT SELECT, INSERT, UPDATE ON %I TO edusync_platform', t);
    END IF;
  END LOOP;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_platform') THEN
    GRANT DELETE ON question_heard TO edusync_platform;
  END IF;
END $$;

INSERT INTO capability_catalog(code,domain_name,group_name,label,action_code,risk,offline_policy,audit_required,scope_types,source_status,prerequisites,outputs,sensitive,notes,registry_version)
VALUES ('platform.questions.train','Atelier Pro','Moteur de questions','Entraîner le moteur de questions','train','HIGH','SERVER_ONLY',true,'["PLATFORM"]','OWNER_APPROVED','[]','[]',false,'Mots et phrases appris pour toutes les écoles ; code de confirmation obligatoire','3.0.0')
ON CONFLICT (code) DO UPDATE SET label=EXCLUDED.label, risk=EXCLUDED.risk, audit_required=EXCLUDED.audit_required,
  notes=EXCLUDED.notes, registry_version=EXCLUDED.registry_version, active=true, updated_at=now();
INSERT INTO rbac_role_capabilities(role_id,capability_code)
SELECT id,'platform.questions.train' FROM rbac_roles WHERE level='PLATFORM' AND school_id IS NULL AND code='MANAGER_SYSTEME'
ON CONFLICT DO NOTHING;
