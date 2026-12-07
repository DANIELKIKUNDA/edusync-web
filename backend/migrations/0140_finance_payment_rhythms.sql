-- Plan de paiement d'un élève (propriétaire, 07/12/2026, cas réel d'une famille qui paie 69 000 FC par versement
-- jusqu'en avril). Additive only. La direction fixe le montant que la famille apporte à chaque passage et, si elle le
-- veut, le mois où tout doit être soldé. La caisse pré-remplit ce montant et le répartit seule dans l'ordre des mois ;
-- à partir du mois de fin, elle propose tout le reste dû. Rien n'est effacé : un plan se termine (qui, quand, pourquoi).
CREATE TABLE IF NOT EXISTS finance_payment_rhythms (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  enrollment_id uuid NOT NULL REFERENCES enrollments(id),
  amount numeric(14,2) NOT NULL CHECK (amount > 0),
  currency varchar(3) NOT NULL CHECK (currency IN ('CDF','USD')),
  until_month date CHECK (until_month IS NULL OR extract(day FROM until_month) = 1),
  reason varchar(700) NOT NULL CHECK (btrim(reason) <> ''),
  created_by uuid NOT NULL REFERENCES users(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  ended_at timestamptz,
  ended_by uuid REFERENCES users(id),
  end_reason varchar(700),
  CHECK ((ended_at IS NULL AND ended_by IS NULL) OR (ended_at IS NOT NULL AND ended_by IS NOT NULL))
);
-- un seul plan en cours par élève inscrit
CREATE UNIQUE INDEX IF NOT EXISTS uq_finance_payment_rhythm_open ON finance_payment_rhythms(school_id, enrollment_id) WHERE ended_at IS NULL;
ALTER TABLE finance_payment_rhythms ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance_payment_rhythms FORCE ROW LEVEL SECURITY;
DO $$ BEGIN CREATE POLICY finance_payment_rhythms_tenant ON finance_payment_rhythms
  USING (school_id = current_setting('app.school_id', true)::uuid)
  WITH CHECK (school_id = current_setting('app.school_id', true)::uuid);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
GRANT SELECT, INSERT ON finance_payment_rhythms TO edusync_tenant;
GRANT UPDATE (ended_at, ended_by, end_reason) ON finance_payment_rhythms TO edusync_tenant;
