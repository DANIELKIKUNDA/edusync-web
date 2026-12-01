-- Annuler une ligne de reprise (propriétaire, 01/12/2026, EXCELLENCIA COLLEGE RIZIKI). Additive only.
-- Un paiement repris de l'ancien système a été inscrit sur le mauvais enfant (un enfant au lieu de son frère).
-- Un lot de reprise exécuté ne s'annule pas en entier ; une seule ligne peut maintenant être annulée, comme une
-- contre-opération de caisse : rien n'est effacé. On ajoute une contre-écriture NÉGATIVE dans les règlements hors caisse
-- (toutes les sommes « payé hors caisse » de la base et des écrans s'annulent d'elles-mêmes) et une trace d'annulation
-- (qui, quand, pourquoi) ; la ligne reste visible, marquée annulée. Une ligne ne s'annule qu'une fois.
ALTER TABLE finance_charge_regularizations ADD COLUMN IF NOT EXISTS reverses_id uuid REFERENCES finance_charge_regularizations(id);
ALTER TABLE finance_charge_regularizations DROP CONSTRAINT IF EXISTS finance_charge_regularizations_amount_check;
DO $$ BEGIN ALTER TABLE finance_charge_regularizations ADD CONSTRAINT finance_charge_regularizations_amount_sign
  CHECK ((reverses_id IS NULL AND amount > 0) OR (reverses_id IS NOT NULL AND amount < 0));
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
CREATE UNIQUE INDEX IF NOT EXISTS uq_finance_regularization_reversal ON finance_charge_regularizations(reverses_id) WHERE reverses_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS financial_history_cancellations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  ledger_id uuid NOT NULL UNIQUE REFERENCES financial_history_import_ledger(id),
  reversal_regularization_id uuid NOT NULL UNIQUE REFERENCES finance_charge_regularizations(id),
  reason varchar(500) NOT NULL CHECK (btrim(reason) <> ''),
  cancelled_by uuid NOT NULL REFERENCES users(id),
  cancelled_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE financial_history_cancellations ENABLE ROW LEVEL SECURITY;
ALTER TABLE financial_history_cancellations FORCE ROW LEVEL SECURITY;
DO $$ BEGIN CREATE POLICY financial_history_cancellations_tenant ON financial_history_cancellations
  USING (school_id = current_setting('app.school_id', true)::uuid)
  WITH CHECK (school_id = current_setting('app.school_id', true)::uuid);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
GRANT SELECT, INSERT ON financial_history_cancellations TO edusync_tenant;
REVOKE UPDATE, DELETE ON financial_history_cancellations FROM edusync_tenant;
