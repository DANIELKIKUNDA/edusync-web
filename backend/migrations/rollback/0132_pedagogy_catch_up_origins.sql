-- Rollback of 0132 (manual, owner decision only): the new origins are written back as WEB first; CONVERSION (0130) stays.
UPDATE pedagogy_grade_history SET source='WEB' WHERE source IN ('RATTRAPAGE','CHGT_CLASSE');
ALTER TABLE pedagogy_grade_history DROP CONSTRAINT IF EXISTS pedagogy_grade_history_source_check;
ALTER TABLE pedagogy_grade_history ADD CONSTRAINT pedagogy_grade_history_source_check CHECK (source IN ('WEB','OFFLINE','PASTE','CONVERSION'));
DELETE FROM schema_migrations WHERE version='0132_pedagogy_catch_up_origins';
