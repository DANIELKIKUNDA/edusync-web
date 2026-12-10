-- Rollback of 0130 (manual, owner decision only). The converted marks STAY converted (their old values remain in
-- pedagogy_grade_history, source CONVERSION); only the change records and the shared reports are dropped.
DROP FUNCTION IF EXISTS pedagogy_model_suggestions(text, text, uuid);
DROP TABLE IF EXISTS pedagogy_model_reports;
DROP TABLE IF EXISTS pedagogy_grade_conversions;
DROP TABLE IF EXISTS pedagogy_model_change_lines;
DROP TABLE IF EXISTS pedagogy_model_changes;
ALTER TABLE pedagogy_programme_lines DROP CONSTRAINT IF EXISTS programme_line_not_taught_not_counted;
DELETE FROM schema_migrations WHERE version='0130_pedagogy_model_changes';
