-- Rollback of 0144 (manual, owner decision only): the reassignments already made stay in the ledger (counter-entry + new
-- payment); only the right and the link table go.
DELETE FROM rbac_role_capabilities WHERE capability_code='finance.payments.reassign';
DROP TABLE IF EXISTS finance_payment_reassignments;
DELETE FROM schema_migrations WHERE version='0144_finance_payment_reassignment';
