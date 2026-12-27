-- Rollback of 0159 (manual, owner decision only: the deaths recorded become plain dropouts again; the code must be rolled back too).
ALTER TABLE students DROP CONSTRAINT IF EXISTS students_deceased_check;
ALTER TABLE students DROP COLUMN IF EXISTS deceased;
ALTER TABLE student_status_events DROP CONSTRAINT IF EXISTS student_status_events_cause_check;
ALTER TABLE student_status_events DROP COLUMN IF EXISTS cause;
DELETE FROM schema_migrations WHERE version='0159_pupil_deaths';
