-- Rollback of 0152 (the code must be rolled back too). The facts written at a closure stay, so no bulletin changes.
DROP INDEX IF EXISTS uq_conduct_fact_from_call;
ALTER TABLE pedagogy_conduct_facts DROP COLUMN IF EXISTS origin;
DELETE FROM schema_migrations WHERE version='0152_conduct_from_calls';
