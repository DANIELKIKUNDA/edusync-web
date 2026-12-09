-- Report d'une obligation d'inscription (propriétaire, 29/11/2026, reprise EXCELLENCIA COLLEGE RIZIKI). Additive only.
-- Juin se paie à l'inscription. Une famille qui n'a pas encore payé juin était bloquée : aucun autre mois ne pouvait être
-- encaissé (« Les obligations exigées à l'inscription doivent être soldées avant les autres frais »). La direction peut
-- REPORTER ce frais : il reste dû (jamais effacé), avec un motif et une date limite ; les autres mois s'encaissent ; le
-- report s'arrête seul à la date limite ou quand la direction l'annule. Tout est tracé (qui, quand, pourquoi).
CREATE TABLE IF NOT EXISTS finance_charge_deferrals (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  charge_id uuid NOT NULL REFERENCES finance_charges(id),
  until_date date NOT NULL,
  reason varchar(700) NOT NULL CHECK (btrim(reason) <> ''),
  created_by uuid NOT NULL REFERENCES users(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  ended_at timestamptz,
  ended_by uuid REFERENCES users(id),
  end_reason varchar(700),
  CHECK ((ended_at IS NULL AND ended_by IS NULL) OR (ended_at IS NOT NULL AND ended_by IS NOT NULL))
);
-- un seul report en cours par frais
CREATE UNIQUE INDEX IF NOT EXISTS uq_finance_charge_deferral_open ON finance_charge_deferrals(school_id, charge_id) WHERE ended_at IS NULL;
ALTER TABLE finance_charge_deferrals ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance_charge_deferrals FORCE ROW LEVEL SECURITY;
DO $$ BEGIN CREATE POLICY finance_charge_deferrals_tenant ON finance_charge_deferrals
  USING (school_id = current_setting('app.school_id', true)::uuid)
  WITH CHECK (school_id = current_setting('app.school_id', true)::uuid);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
GRANT SELECT, INSERT ON finance_charge_deferrals TO edusync_tenant;
GRANT UPDATE (ended_at, ended_by, end_reason) ON finance_charge_deferrals TO edusync_tenant;
