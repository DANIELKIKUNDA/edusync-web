-- Rollback of 0145 (manual, owner decision only): the sub-tabs of the Recouvrement are opened again by
-- finance.recovery.monthly.read alone (the code must be rolled back too).
DELETE FROM rbac_role_capabilities WHERE capability_code LIKE 'finance.recovery.tab.%';
DELETE FROM capability_catalog WHERE code LIKE 'finance.recovery.tab.%';
DELETE FROM schema_migrations WHERE version='0145_recovery_tab_capabilities';
