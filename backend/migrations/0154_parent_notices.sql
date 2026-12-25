-- Portail parents : les avis (owner, 2026-12-25). Every validated payment, cancelled receipt, absence and proclamation reaches
-- the parent by itself; the school writes to him and invites him. Additive only.
CREATE TABLE IF NOT EXISTS parent_notices (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  guardian_id uuid NOT NULL REFERENCES guardians(id) ON DELETE CASCADE,
  student_id uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
  kind varchar(20) NOT NULL CHECK (kind IN ('PAYMENT','PAYMENT_CANCELLED','ABSENCE','RESULTS','MESSAGE','SUMMONS')),
  title varchar(120) NOT NULL,
  body varchar(1000) NOT NULL,
  source_key varchar(80) NOT NULL,               -- the payment, the day, the period, or the sending: the same fact is never told twice
  sender_id uuid REFERENCES users(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  read_at timestamptz,
  push_state varchar(12) NOT NULL DEFAULT 'WAITING' CHECK (push_state IN ('WAITING','SENT','NO_DEVICE','FAILED')),
  push_attempts smallint NOT NULL DEFAULT 0,
  push_next_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (guardian_id, student_id, kind, source_key)
);
CREATE INDEX IF NOT EXISTS idx_parent_notices_box ON parent_notices(school_id, guardian_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_parent_notices_sent ON parent_notices(school_id, created_at DESC) WHERE sender_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_parent_notices_push ON parent_notices(push_next_at) WHERE push_state='WAITING';

-- How far the worker has read each source.
CREATE TABLE IF NOT EXISTS parent_notice_progress (source varchar(20) PRIMARY KEY, seen_until timestamptz NOT NULL);

-- The phone that accepted the notifications, tied to its session: signed out = silent.
CREATE TABLE IF NOT EXISTS parent_devices (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  session_id uuid NOT NULL REFERENCES parent_sessions(id) ON DELETE CASCADE,
  token_hash char(64) NOT NULL,
  token_ciphertext text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  last_used_at timestamptz,
  revoked_at timestamptz,
  revoked_reason varchar(48)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_parent_devices ON parent_devices(token_hash) WHERE revoked_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_parent_devices_session ON parent_devices(session_id) WHERE revoked_at IS NULL;

-- The worker reads what is new, every few seconds.
CREATE INDEX IF NOT EXISTS idx_finance_payments_created ON finance_payments(created_at);
CREATE INDEX IF NOT EXISTS idx_finance_reversals_created ON finance_payment_reversals(performed_at);
CREATE INDEX IF NOT EXISTS idx_attendance_rolls_created ON attendance_rolls(created_at);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['parent_notices','parent_notice_progress','parent_devices'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format('REVOKE ALL ON %I FROM PUBLIC', t);
    EXECUTE format('DROP POLICY IF EXISTS worker_access ON %I', t);
  END LOOP;
  DROP POLICY IF EXISTS tenant_isolation ON parent_notices;
  CREATE POLICY tenant_isolation ON parent_notices USING (school_id = nullif(current_setting('app.current_school_id', true),'')::uuid)
    WITH CHECK (school_id = nullif(current_setting('app.current_school_id', true),'')::uuid);
  DROP POLICY IF EXISTS platform_access ON parent_devices;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_tenant') THEN
    REVOKE ALL ON parent_notices, parent_notice_progress, parent_devices FROM edusync_tenant;
    GRANT SELECT, INSERT ON parent_notices TO edusync_tenant;
    GRANT UPDATE (read_at) ON parent_notices TO edusync_tenant;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_platform') THEN
    REVOKE ALL ON parent_notices, parent_notice_progress, parent_devices FROM edusync_platform;
    CREATE POLICY platform_access ON parent_devices TO edusync_platform USING (true) WITH CHECK (true);
    GRANT SELECT, INSERT, UPDATE ON parent_devices TO edusync_platform;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_worker') THEN
    FOREACH t IN ARRAY ARRAY['parent_notices','parent_notice_progress','parent_devices'] LOOP
      EXECUTE format('CREATE POLICY worker_access ON %I TO edusync_worker USING (true) WITH CHECK (true)', t);
    END LOOP;
    GRANT SELECT, INSERT, UPDATE ON parent_notices, parent_notice_progress TO edusync_worker;
    GRANT SELECT, UPDATE ON parent_devices TO edusync_worker;
    -- Read only, and only the columns the notices need: never a mark, a note, a phone number or a password.
    FOREACH t IN ARRAY ARRAY['parent_links','parent_portal_settings','parent_sessions','parent_accounts','family_guardians','students','enrollments',
                             'finance_payments','finance_payment_reversals','attendance_rolls','attendance_marks','attendance_excuses','pedagogy_proclamations','saas_entitlements'] LOOP
      EXECUTE format('DROP POLICY IF EXISTS worker_parent_notices ON %I', t);
      EXECUTE format('CREATE POLICY worker_parent_notices ON %I FOR SELECT TO edusync_worker USING (true)', t);
    END LOOP;
    GRANT SELECT (school_id,guardian_id,account_id,withdrawn_at) ON parent_links TO edusync_worker;
    GRANT SELECT (school_id,payments,bulletins,attendance) ON parent_portal_settings TO edusync_worker;
    GRANT SELECT (id,account_id,account_version,revoked_at) ON parent_sessions TO edusync_worker;
    GRANT SELECT (id,version,active) ON parent_accounts TO edusync_worker;
    GRANT SELECT (school_id,family_id,guardian_id,active) ON family_guardians TO edusync_worker;
    GRANT SELECT (id,school_id,family_id,first_name,last_name) ON students TO edusync_worker;
    GRANT SELECT (id,student_id,class_id,academic_year_id,status) ON enrollments TO edusync_worker;
    GRANT SELECT (id,school_id,enrollment_id,amount,currency,receipt_number,idempotency_key,created_at) ON finance_payments TO edusync_worker;
    GRANT SELECT (id,school_id,payment_id,performed_at) ON finance_payment_reversals TO edusync_worker;
    GRANT SELECT (id,school_id,day,moment,created_at) ON attendance_rolls TO edusync_worker;
    GRANT SELECT (roll_id,student_id,status) ON attendance_marks TO edusync_worker;
    GRANT SELECT (school_id,student_id,starts_on,ends_on,removed_at) ON attendance_excuses TO edusync_worker;
    GRANT SELECT (id,school_id,class_id,academic_year_id,column_code,status,proclaimed_at) ON pedagogy_proclamations TO edusync_worker;
    GRANT SELECT (school_id,module_code,status,starts_at,ends_at) ON saas_entitlements TO edusync_worker;
  END IF;
END $$;

INSERT INTO capability_catalog(code,domain_name,group_name,label,action_code,risk,offline_policy,audit_required,
  scope_types,source_status,prerequisites,outputs,sensitive,notes,registry_version)
VALUES ('parents.message.send','Portail parents','Messages','Écrire aux parents et les convoquer','send','MEDIUM','SERVER_ONLY',true,
  '["SCHOOL","SECTION"]','OWNER_APPROVED','["students.read"]','[]',true,'Le parent le reçoit sur son téléphone','3.0.0')
ON CONFLICT (code) DO UPDATE SET label=EXCLUDED.label, notes=EXCLUDED.notes, active=true, updated_at=now();
UPDATE capability_catalog SET school_adjustable=true WHERE code='parents.message.send';
INSERT INTO rbac_role_capabilities(role_id, capability_code)
SELECT r.id,'parents.message.send' FROM rbac_roles r WHERE r.kind='SCHOOL_STANDARD'
  AND r.code IN ('ADMIN_SYSTEME_ECOLE','SECRETARIAT','CAISSIER','PREFET_ETUDES','DIRECTEUR_ETUDES','DIRECTEUR_DISCIPLINE','DIRECTION_SECTION')
ON CONFLICT DO NOTHING;
