-- Rollback of 0143 (manual, owner decision only): every school goes back to the rights of its roles, unchanged.
DROP TABLE IF EXISTS school_visibility_policies;
DELETE FROM schema_migrations WHERE version='0143_school_visibility_policies';
