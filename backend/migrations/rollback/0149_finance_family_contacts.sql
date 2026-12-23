-- Rollback of 0149 (manual, owner decision only: the answers of the families are LOST; the code must be rolled back too).
DELETE FROM rbac_school_role_policies WHERE capability_code='finance.recovery.contacts.record';
DELETE FROM rbac_role_capabilities WHERE capability_code='finance.recovery.contacts.record';
DELETE FROM capability_catalog WHERE code='finance.recovery.contacts.record';
DROP TABLE IF EXISTS finance_family_contacts;
DELETE FROM schema_migrations WHERE version='0149_finance_family_contacts';
