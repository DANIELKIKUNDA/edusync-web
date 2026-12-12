-- EduSync — « Corriger l'élève d'un paiement » (owner, 2026-12-12: a cashier recorded for one pupil 4 payments of other pupils;
-- the money of that day was already handed over — cancelling and collecting again today would look like an embezzlement).
-- The ledger stays append-only: the wrong payment gets a counter-entry « REAFFECTATION » (no money leaves the cash desk) and
-- the right pupil a NEW payment in the SAME cash session, at the SAME time, for the SAME amount: the day's totals never move.
-- The cashier corrects her own payments (default); with the supervisor right (gestionnaire), any payment.
ALTER TABLE finance_payment_reversals DROP CONSTRAINT IF EXISTS finance_payment_reversals_reversal_type_check;
ALTER TABLE finance_payment_reversals ADD CONSTRAINT finance_payment_reversals_reversal_type_check
  CHECK (reversal_type IN ('ANNULATION','REMBOURSEMENT','REAFFECTATION'));

CREATE TABLE IF NOT EXISTS finance_payment_reassignments (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  old_payment_id uuid NOT NULL UNIQUE REFERENCES finance_payments(id),
  new_payment_id uuid NOT NULL UNIQUE REFERENCES finance_payments(id),
  from_enrollment_id uuid NOT NULL REFERENCES enrollments(id),
  to_enrollment_id uuid NOT NULL REFERENCES enrollments(id),
  reason text NOT NULL CHECK (length(btrim(reason)) >= 5),
  authority varchar(10) NOT NULL CHECK (authority IN ('OWN','SUPERVISOR')),
  performed_by uuid NOT NULL REFERENCES users(id),
  performed_at timestamptz NOT NULL DEFAULT now(),
  CHECK (from_enrollment_id <> to_enrollment_id)
);
ALTER TABLE finance_payment_reassignments ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance_payment_reassignments FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON finance_payment_reassignments;
CREATE POLICY tenant_isolation ON finance_payment_reassignments USING (school_id = current_setting('app.school_id', true)::uuid)
  WITH CHECK (school_id = current_setting('app.school_id', true)::uuid);
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_tenant') THEN
    GRANT SELECT, INSERT ON finance_payment_reassignments TO edusync_tenant;
  END IF;
END $$;

INSERT INTO capability_catalog(code,domain_name,group_name,label,action_code,risk,offline_policy,audit_required,
  scope_types,source_status,prerequisites,outputs,sensitive,notes,registry_version)
VALUES ('finance.payments.reassign','Centre financier','Encaissements & reçus','Corriger l’élève d’un paiement (réaffectation, date et caisse inchangées)',
  'reassign','CRITICAL','SERVER_ONLY',true,'["SCHOOL"]','OWNER_APPROVED','[]','[]',false,
  'Caissière : ses propres paiements ; avec le droit superviseur (gestionnaire) : tout paiement. Motif obligatoire.','2.0.0')
ON CONFLICT (code) DO UPDATE SET label=EXCLUDED.label, notes=EXCLUDED.notes, active=true, updated_at=now();
UPDATE capability_catalog SET school_adjustable=true WHERE code='finance.payments.reassign';
INSERT INTO rbac_role_capabilities(role_id, capability_code)
SELECT r.id, 'finance.payments.reassign' FROM rbac_roles r WHERE r.code='CAISSIER' AND r.kind='SCHOOL_STANDARD'
ON CONFLICT DO NOTHING;
