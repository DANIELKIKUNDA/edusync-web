-- Rollback of 0136 (manual, owner decision only): the financial rule of each school is forgotten.
ALTER TABLE pedagogy_deliberation_criteria DROP CONSTRAINT IF EXISTS deliberation_financial_courses;
ALTER TABLE pedagogy_deliberation_criteria DROP COLUMN IF EXISTS financial_courses;
DELETE FROM schema_migrations WHERE version='0136_pedagogy_financial_rule';
