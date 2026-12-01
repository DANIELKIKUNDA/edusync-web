-- Refusé s'il existe déjà des annulations (les contre-écritures négatives violeraient l'ancienne contrainte).
DROP TABLE IF EXISTS financial_history_cancellations;
DROP INDEX IF EXISTS uq_finance_regularization_reversal;
ALTER TABLE finance_charge_regularizations DROP CONSTRAINT IF EXISTS finance_charge_regularizations_amount_sign;
ALTER TABLE finance_charge_regularizations ADD CONSTRAINT finance_charge_regularizations_amount_check CHECK (amount > 0);
ALTER TABLE finance_charge_regularizations DROP COLUMN IF EXISTS reverses_id;
