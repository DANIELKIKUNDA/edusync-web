-- Rollback of 0135 (manual, owner decision only): the deliberations, criteria and repêchage marks are lost (the marks the
-- first deliberation wrote stay).
DROP TABLE IF EXISTS pedagogy_repechage_marks;
DROP TABLE IF EXISTS pedagogy_deliberations;
DROP TABLE IF EXISTS pedagogy_deliberation_criteria;
UPDATE pedagogy_grade_history SET source='WEB' WHERE source='DELIBERATION';
ALTER TABLE pedagogy_grade_history DROP CONSTRAINT IF EXISTS pedagogy_grade_history_source_check;
ALTER TABLE pedagogy_grade_history ADD CONSTRAINT pedagogy_grade_history_source_check
  CHECK (source IN ('WEB','OFFLINE','PASTE','CONVERSION','RATTRAPAGE','CHGT_CLASSE','E13'));
DELETE FROM schema_migrations WHERE version='0135_pedagogy_deliberations';
