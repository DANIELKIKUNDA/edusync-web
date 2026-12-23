-- Agent finance (owner, 2026-12-23): what a family answered when the school contacted it — « a promis de payer le… »,
-- « injoignable », « conteste ». Additive only. An answer is never changed nor erased: the newest one counts.
CREATE TABLE IF NOT EXISTS finance_family_contacts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  academic_year_id uuid NOT NULL REFERENCES academic_years(id),
  family_id uuid NOT NULL REFERENCES families(id),
  outcome varchar(12) NOT NULL CHECK (outcome IN ('PROMISE','UNREACHABLE','DISPUTE')),
  promised_on date,
  note varchar(300),
  answered_at timestamptz NOT NULL DEFAULT now(),
  created_by uuid NOT NULL REFERENCES users(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK ((outcome='PROMISE') = (promised_on IS NOT NULL)),
  CHECK (outcome<>'DISPUTE' OR btrim(coalesce(note,''))<>'')
);
CREATE INDEX IF NOT EXISTS idx_finance_family_contacts_latest ON finance_family_contacts(school_id, academic_year_id, family_id, answered_at DESC);
ALTER TABLE finance_family_contacts ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance_family_contacts FORCE ROW LEVEL SECURITY;
DO $$ BEGIN CREATE POLICY finance_family_contacts_tenant ON finance_family_contacts
  USING (school_id = current_setting('app.school_id', true)::uuid)
  WITH CHECK (school_id = current_setting('app.school_id', true)::uuid);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
GRANT SELECT, INSERT ON finance_family_contacts TO edusync_tenant;

INSERT INTO capability_catalog(code,domain_name,group_name,label,action_code,risk,offline_policy,audit_required,scope_types,source_status,prerequisites,outputs,sensitive,notes,registry_version) VALUES ('finance.recovery.contacts.record','Centre financier','Vues & recouvrement','Noter la réponse d''une famille contactée','create','MEDIUM','LOCAL_WRITE_SYNC',true,'["SCHOOL"]'::jsonb,'OWNER_APPROVED','["finance.recovery.tab.unpaid"]'::jsonb,'[]'::jsonb,false,'Agent finance ; route /finance/agent/contacts. Ne touche jamais à l''argent.','2.0.0') ON CONFLICT (code) DO NOTHING;
UPDATE capability_catalog SET school_adjustable=true WHERE code='finance.recovery.contacts.record';
INSERT INTO rbac_role_capabilities(role_id, capability_code)
SELECT r.id, 'finance.recovery.contacts.record' FROM rbac_roles r
WHERE r.school_id IS NULL AND r.code IN ('CAISSIER','GESTIONNAIRE','PREFET_ETUDES','DIRECTION_SECTION')
ON CONFLICT DO NOTHING;
