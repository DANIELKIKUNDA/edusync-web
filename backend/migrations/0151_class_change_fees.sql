-- Changement de classe en cours d'année (propriétaire, 24 et 25/12/2026) : les mois passés gardent le prix de l'ancienne classe ;
-- dès le mois du changement, l'élève paie le prix de la nouvelle. La ligne du mois est gardée (paiements et reçus y restent
-- attachés) ; elle suit seulement l'échéance de la nouvelle classe. Additive only.
GRANT UPDATE (schedule_id) ON finance_charges TO edusync_tenant;
