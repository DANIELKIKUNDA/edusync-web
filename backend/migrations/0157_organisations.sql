-- Organisations (owner, 2026-12-26): several schools followed together. Additive only.
-- A school is created alone and stays whole: nothing in its own tables changes when it is attached or detached.
-- Nobody but the platform writes here; a school may only read who follows it now and what is seen of it.
CREATE SEQUENCE IF NOT EXISTS organisation_code_seq;

CREATE TABLE IF NOT EXISTS organisations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  code varchar(16) NOT NULL UNIQUE,
  name varchar(160) NOT NULL,
  kind varchar(16) NOT NULL CHECK (kind IN ('PRIVATE','COORDINATION','PUBLIC')),
  contact_name varchar(180),
  contact_phone varchar(20),
  contact_email varchar(320),
  status varchar(16) NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','SUSPENDED')),
  version integer NOT NULL DEFAULT 1,
  created_by uuid REFERENCES users(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS organisation_policies (
  organisation_id uuid PRIMARY KEY REFERENCES organisations(id) ON DELETE CASCADE,
  subjects text[] NOT NULL,
  dropout_alert smallint NOT NULL CHECK (dropout_alert BETWEEN 1 AND 100),
  payment_alert smallint NOT NULL CHECK (payment_alert BETWEEN 1 AND 100),
  version integer NOT NULL DEFAULT 1,
  updated_by uuid REFERENCES users(id),
  updated_at timestamptz NOT NULL DEFAULT now()
);

-- Dated on both sides, never erased. A school has at most one organisation at a time.
CREATE TABLE IF NOT EXISTS organisation_schools (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organisation_id uuid NOT NULL REFERENCES organisations(id) ON DELETE CASCADE,
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  attached_at timestamptz NOT NULL DEFAULT now(),
  attached_by uuid REFERENCES users(id),
  detached_at timestamptz,
  detached_by uuid REFERENCES users(id),
  detached_reason varchar(500)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_organisation_schools_now ON organisation_schools(school_id) WHERE detached_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_organisation_schools ON organisation_schools(organisation_id) WHERE detached_at IS NULL;

CREATE TABLE IF NOT EXISTS organisation_members (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organisation_id uuid NOT NULL REFERENCES organisations(id) ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  role varchar(16) NOT NULL CHECK (role IN ('RESPONSIBLE','OBSERVER')),
  added_at timestamptz NOT NULL DEFAULT now(),
  added_by uuid REFERENCES users(id),
  withdrawn_at timestamptz,
  withdrawn_by uuid REFERENCES users(id)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_organisation_members_now ON organisation_members(organisation_id, user_id) WHERE withdrawn_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_organisation_members_user ON organisation_members(user_id) WHERE withdrawn_at IS NULL;

-- A session is bound to ONE space: the platform, a school, or an organisation.
ALTER TABLE user_device_sessions ADD COLUMN IF NOT EXISTS organisation_id uuid REFERENCES organisations(id) ON DELETE CASCADE;
ALTER TABLE mfa_challenges ADD COLUMN IF NOT EXISTS organisation_id uuid REFERENCES organisations(id) ON DELETE CASCADE;
ALTER TABLE user_device_sessions DROP CONSTRAINT IF EXISTS user_device_sessions_one_space_ck;
ALTER TABLE user_device_sessions ADD CONSTRAINT user_device_sessions_one_space_ck CHECK (organisation_id IS NULL OR school_id IS NULL);
ALTER TABLE mfa_challenges DROP CONSTRAINT IF EXISTS mfa_challenge_scope_ck;
ALTER TABLE mfa_challenges ADD CONSTRAINT mfa_challenge_scope_ck CHECK (
  (scope = 'PLATFORM' AND school_id IS NULL AND membership_id IS NULL AND organisation_id IS NULL)
  OR (scope = 'SCHOOL' AND school_id IS NOT NULL AND membership_id IS NOT NULL AND organisation_id IS NULL)
  OR (scope = 'ORGANISATION' AND organisation_id IS NOT NULL AND school_id IS NULL AND membership_id IS NULL));

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['organisations','organisation_policies','organisation_schools','organisation_members'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format('REVOKE ALL ON %I FROM PUBLIC', t);
    EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', t);
    EXECUTE format('DROP POLICY IF EXISTS platform_access ON %I', t);
  END LOOP;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_tenant') THEN
    REVOKE ALL ON organisations, organisation_policies, organisation_schools, organisation_members FROM edusync_tenant;
    REVOKE ALL ON SEQUENCE organisation_code_seq FROM edusync_tenant;
    -- Its own attachment of today; the other two follow from it. Never the members, never the other schools.
    CREATE POLICY tenant_isolation ON organisation_schools FOR SELECT TO edusync_tenant
      USING (detached_at IS NULL AND school_id = nullif(current_setting('app.current_school_id', true),'')::uuid);
    CREATE POLICY tenant_isolation ON organisations FOR SELECT TO edusync_tenant
      USING (EXISTS (SELECT 1 FROM organisation_schools s WHERE s.organisation_id = organisations.id AND s.detached_at IS NULL
                       AND s.school_id = nullif(current_setting('app.current_school_id', true),'')::uuid));
    CREATE POLICY tenant_isolation ON organisation_policies FOR SELECT TO edusync_tenant
      USING (EXISTS (SELECT 1 FROM organisation_schools s WHERE s.organisation_id = organisation_policies.organisation_id AND s.detached_at IS NULL
                       AND s.school_id = nullif(current_setting('app.current_school_id', true),'')::uuid));
    GRANT SELECT (organisation_id,school_id,attached_at,detached_at) ON organisation_schools TO edusync_tenant;
    GRANT SELECT (id,name,kind,status) ON organisations TO edusync_tenant;
    GRANT SELECT (organisation_id,subjects,dropout_alert,payment_alert,version) ON organisation_policies TO edusync_tenant;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_platform') THEN
    FOREACH t IN ARRAY ARRAY['organisations','organisation_policies','organisation_schools','organisation_members'] LOOP
      EXECUTE format('CREATE POLICY platform_access ON %I TO edusync_platform USING (true) WITH CHECK (true)', t);
      EXECUTE format('REVOKE ALL ON %I FROM edusync_platform', t);
      EXECUTE format('GRANT SELECT, INSERT, UPDATE ON %I TO edusync_platform', t);
    END LOOP;
    GRANT USAGE ON SEQUENCE organisation_code_seq TO edusync_platform;
  END IF;
END $$;

INSERT INTO capability_catalog(code,domain_name,group_name,label,action_code,risk,offline_policy,audit_required,scope_types,source_status,prerequisites,outputs,sensitive,notes,registry_version)
VALUES
 ('platform.organisations.read','Atelier Pro','Organisations','Voir les organisations et leurs écoles','read','MEDIUM','SERVER_ONLY',false,'["PLATFORM"]','OWNER_APPROVED','[]','[]',false,'Organisations, écoles rattachées, réglages et membres','3.0.0'),
 ('platform.organisations.manage','Atelier Pro','Organisations','Créer une organisation, y rattacher des écoles et régler ce qu’elle voit','manage','CRITICAL','SERVER_ONLY',true,'["PLATFORM"]','OWNER_APPROVED','[]','[]',true,'Code de confirmation obligatoire ; la direction de l’école est prévenue','3.0.0')
ON CONFLICT (code) DO UPDATE SET label=EXCLUDED.label, risk=EXCLUDED.risk, audit_required=EXCLUDED.audit_required,
  notes=EXCLUDED.notes, registry_version=EXCLUDED.registry_version, active=true, updated_at=now();
INSERT INTO rbac_role_capabilities(role_id,capability_code)
SELECT r.id,c.code FROM rbac_roles r CROSS JOIN capability_catalog c
 WHERE r.level='PLATFORM' AND r.school_id IS NULL
   AND ((r.code='MANAGER_SYSTEME' AND c.code IN ('platform.organisations.read','platform.organisations.manage'))
     OR (r.code='COLLABORATEUR_PLATEFORME' AND c.code='platform.organisations.read'))
ON CONFLICT DO NOTHING;
