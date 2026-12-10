-- Rollback of 0134 (manual, owner decision only): the E13 decisions are lost (the marks they wrote stay).
DROP TABLE IF EXISTS pedagogy_e13;
UPDATE pedagogy_grade_history SET source='WEB' WHERE source='E13';
ALTER TABLE pedagogy_grade_history DROP CONSTRAINT IF EXISTS pedagogy_grade_history_source_check;
ALTER TABLE pedagogy_grade_history ADD CONSTRAINT pedagogy_grade_history_source_check
  CHECK (source IN ('WEB','OFFLINE','PASTE','CONVERSION','RATTRAPAGE','CHGT_CLASSE'));
DELETE FROM schema_migrations WHERE version='0134_pedagogy_e13';
