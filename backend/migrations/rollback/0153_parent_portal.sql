-- Rollback of 0153 (manual, owner decision only: every parent account is LOST; the code must be rolled back too).
DELETE FROM rbac_school_role_policies WHERE capability_code IN ('parents.access.manage','parents.settings.configure');
DELETE FROM rbac_role_capabilities WHERE capability_code IN ('parents.access.manage','parents.settings.configure');
DELETE FROM capability_catalog WHERE code IN ('parents.access.manage','parents.settings.configure');
DROP TABLE IF EXISTS parent_portal_settings;
DROP TABLE IF EXISTS parent_codes;
DROP TABLE IF EXISTS parent_links;
DROP TABLE IF EXISTS parent_sessions;
DROP TABLE IF EXISTS parent_accounts;
UPDATE saas_modules SET label='Portail parent', status='DRAFT' WHERE code='PARENT_PORTAL';
DELETE FROM schema_migrations WHERE version='0153_parent_portal';
