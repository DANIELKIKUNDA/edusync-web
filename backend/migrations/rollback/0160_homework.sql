-- Rollback of 0160 (manual, owner decision only: the homework is LOST; the code must be rolled back too).
ALTER TABLE parent_portal_settings DROP COLUMN IF EXISTS homework;
DROP TABLE IF EXISTS pedagogy_homework;
DELETE FROM schema_migrations WHERE version='0160_homework';
