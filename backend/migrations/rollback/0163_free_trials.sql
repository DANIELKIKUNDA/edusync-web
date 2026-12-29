-- Rollback of 0163 (manual, owner decision only: the dates of the trials are LOST, the schools stay; the code must be rolled back too).
DROP TABLE IF EXISTS saas_trials;
DELETE FROM schema_migrations WHERE version='0163_free_trials';
