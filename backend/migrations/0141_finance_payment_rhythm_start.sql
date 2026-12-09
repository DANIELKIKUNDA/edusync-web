-- Plan de paiement d'un élève : mois de départ (propriétaire, 07/12/2026). Additive only.
-- Une famille de la reprise paie déjà 69 000 FC depuis septembre (ancien système) : le plan doit montrer ces versements
-- passés comme « payés » et partir de là, pas du mois où la direction l'enregistre.
ALTER TABLE finance_payment_rhythms ADD COLUMN IF NOT EXISTS start_month date
  CHECK (start_month IS NULL OR extract(day FROM start_month) = 1);
