-- Portail parents, étape 1 : le compte du parent (owner, 2026-12-25). Additive only.
-- A parent is never a member of the school: separate accounts and sessions, so no staff route can ever accept one.
-- The school hands over a personal code, used once; the parent then sees only the children of the families he answers for.
CREATE TABLE IF NOT EXISTS parent_accounts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  phone varchar(16) NOT NULL UNIQUE CHECK (phone ~ '^\+[0-9]{8,15}$'),
  full_name varchar(200) NOT NULL,
  password_hash text NOT NULL,
  version integer NOT NULL DEFAULT 1,
  active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS parent_sessions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  account_id uuid NOT NULL REFERENCES parent_accounts(id) ON DELETE CASCADE,
  token_hash varchar(64) NOT NULL UNIQUE,
  label varchar(160),
  account_version integer NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  last_seen_at timestamptz NOT NULL DEFAULT now(),
  revoked_at timestamptz,
  revoked_reason varchar(40)
);
CREATE INDEX IF NOT EXISTS idx_parent_sessions ON parent_sessions(account_id) WHERE revoked_at IS NULL;

-- Which person of the school the account is. Withdrawn, never erased.
CREATE TABLE IF NOT EXISTS parent_links (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  account_id uuid NOT NULL REFERENCES parent_accounts(id) ON DELETE CASCADE,
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  guardian_id uuid NOT NULL REFERENCES guardians(id) ON DELETE CASCADE,
  linked_at timestamptz NOT NULL DEFAULT now(),
  withdrawn_at timestamptz,
  withdrawn_by uuid REFERENCES users(id),
  withdrawn_reason varchar(40)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_parent_links_guardian ON parent_links(school_id, guardian_id) WHERE withdrawn_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_parent_links_account ON parent_links(account_id) WHERE withdrawn_at IS NULL;

-- The code itself is never kept: only its keyed fingerprint.
CREATE TABLE IF NOT EXISTS parent_codes (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  guardian_id uuid NOT NULL REFERENCES guardians(id) ON DELETE CASCADE,
  full_name varchar(200) NOT NULL,
  phone varchar(16) NOT NULL,
  code_hash varchar(64) NOT NULL,
  failures integer NOT NULL DEFAULT 0,
  expires_at timestamptz NOT NULL,
  created_by uuid REFERENCES users(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  used_at timestamptz,
  cancelled_at timestamptz
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_parent_codes_waiting ON parent_codes(school_id, guardian_id) WHERE used_at IS NULL AND cancelled_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_parent_codes_phone ON parent_codes(phone) WHERE used_at IS NULL AND cancelled_at IS NULL;

-- What the school lets the parents see. Without a row: everything, the bulletin without condition.
CREATE TABLE IF NOT EXISTS parent_portal_settings (
  school_id uuid PRIMARY KEY REFERENCES schools(id) ON DELETE CASCADE,
  payments boolean NOT NULL DEFAULT true,
  bulletins boolean NOT NULL DEFAULT true,
  attendance boolean NOT NULL DEFAULT true,
  conduct boolean NOT NULL DEFAULT true,
  bulletin_rule varchar(12) NOT NULL DEFAULT 'FREE' CHECK (bulletin_rule IN ('FREE','PAID_MONTHS')),
  updated_by uuid REFERENCES users(id),
  updated_at timestamptz NOT NULL DEFAULT now()
);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['parent_accounts','parent_sessions','parent_links','parent_codes','parent_portal_settings'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format('REVOKE ALL ON %I FROM PUBLIC', t);
    EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', t);
    EXECUTE format('DROP POLICY IF EXISTS platform_access ON %I', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['parent_links','parent_codes','parent_portal_settings'] LOOP
    EXECUTE format('CREATE POLICY tenant_isolation ON %I USING (school_id = nullif(current_setting(''app.current_school_id'', true),'''')::uuid) '
                   'WITH CHECK (school_id = nullif(current_setting(''app.current_school_id'', true),'''')::uuid)', t);
  END LOOP;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_tenant') THEN
    -- The school never reads the accounts nor the sessions: they may belong to a parent of another school too.
    REVOKE ALL ON parent_accounts, parent_sessions FROM edusync_tenant;
    REVOKE ALL ON parent_links, parent_codes, parent_portal_settings FROM edusync_tenant;
    GRANT SELECT, UPDATE ON parent_links TO edusync_tenant;
    GRANT SELECT, INSERT, UPDATE ON parent_codes, parent_portal_settings TO edusync_tenant;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_platform') THEN
    FOREACH t IN ARRAY ARRAY['parent_accounts','parent_sessions','parent_links','parent_codes'] LOOP
      EXECUTE format('CREATE POLICY platform_access ON %I TO edusync_platform USING (true) WITH CHECK (true)', t);
      EXECUTE format('REVOKE ALL ON %I FROM edusync_platform', t);
    END LOOP;
    GRANT SELECT, INSERT, UPDATE ON parent_accounts, parent_sessions, parent_links TO edusync_platform;
    GRANT SELECT, UPDATE ON parent_codes TO edusync_platform;
  END IF;
END $$;

UPDATE saas_modules SET label='Portail parents', status='ACTIVE', description='Les parents suivent leurs enfants depuis leur téléphone'
 WHERE code='PARENT_PORTAL';

INSERT INTO capability_catalog(code,domain_name,group_name,label,action_code,risk,offline_policy,audit_required,
  scope_types,source_status,prerequisites,outputs,sensitive,notes,registry_version)
VALUES
 ('parents.access.manage','Portail parents','Accès des parents','Donner et retirer l''accès des parents (codes imprimés)','manage','HIGH','SERVER_ONLY',true,
  '["SCHOOL","SECTION"]','OWNER_APPROVED','["students.read"]','["PDF"]',true,'Le code est remis en main propre au parent','3.0.0'),
 ('parents.settings.configure','Portail parents','Réglages','Choisir ce que les parents voient','configure','MEDIUM','SERVER_ONLY',true,
  '["SCHOOL"]','OWNER_APPROVED','[]','[]',false,'Chaque école choisit','3.0.0')
ON CONFLICT (code) DO UPDATE SET label=EXCLUDED.label, notes=EXCLUDED.notes, active=true, updated_at=now();
UPDATE capability_catalog SET school_adjustable=true WHERE code IN ('parents.access.manage','parents.settings.configure');

WITH grants(role_code, capability_code) AS (VALUES
  ('ADMIN_SYSTEME_ECOLE','parents.access.manage'), ('SECRETARIAT','parents.access.manage'), ('PREFET_ETUDES','parents.access.manage'),
  ('DIRECTION_SECTION','parents.access.manage'), ('CAISSIER','parents.access.manage'),          -- the cashier is often the secretary (0090)
  ('ADMIN_SYSTEME_ECOLE','parents.settings.configure'), ('PREFET_ETUDES','parents.settings.configure')
)
INSERT INTO rbac_role_capabilities(role_id, capability_code)
SELECT r.id, g.capability_code FROM grants g JOIN rbac_roles r ON r.code=g.role_code AND r.kind='SCHOOL_STANDARD'
JOIN capability_catalog c ON c.code=g.capability_code
ON CONFLICT DO NOTHING;
