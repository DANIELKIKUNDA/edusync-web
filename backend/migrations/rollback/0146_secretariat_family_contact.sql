-- Rollback of 0146 (manual, owner decision only): the SECRÉTARIAT reads the families again without changing them.
DELETE FROM rbac_role_capabilities WHERE capability_code='families.responsibles.add'
  AND role_id IN (SELECT id FROM rbac_roles WHERE code='SECRETARIAT' AND kind='SCHOOL_STANDARD' AND school_id IS NULL);
DELETE FROM schema_migrations WHERE version='0146_secretariat_family_contact';
