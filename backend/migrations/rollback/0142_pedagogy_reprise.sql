-- Rollback of 0142 (manual, owner decision only): the marks recopied stay; their origin becomes WEB.
UPDATE pedagogy_grade_history SET source='WEB' WHERE source='REPRISE';
ALTER TABLE pedagogy_grade_history DROP CONSTRAINT IF EXISTS pedagogy_grade_history_source_check;
ALTER TABLE pedagogy_grade_history ADD CONSTRAINT pedagogy_grade_history_source_check
  CHECK (source IN ('WEB','OFFLINE','PASTE','CONVERSION','RATTRAPAGE','CHGT_CLASSE','E13','DELIBERATION'));
DELETE FROM schema_migrations WHERE version='0142_pedagogy_reprise';
