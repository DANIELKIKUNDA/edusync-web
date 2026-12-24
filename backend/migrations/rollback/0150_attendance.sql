-- Rollback of 0150 (manual, owner decision only: every roll call is LOST; the code must be rolled back too).
DELETE FROM rbac_school_role_policies WHERE capability_code IN ('pedagogy.attendance.take','pedagogy.attendance.read','pedagogy.attendance.configure');
DELETE FROM rbac_role_capabilities WHERE capability_code IN ('pedagogy.attendance.take','pedagogy.attendance.read','pedagogy.attendance.configure');
DELETE FROM capability_catalog WHERE code IN ('pedagogy.attendance.take','pedagogy.attendance.read','pedagogy.attendance.configure');
DROP TABLE IF EXISTS attendance_covers;
DROP TABLE IF EXISTS attendance_excuses;
DROP TABLE IF EXISTS attendance_corrections;
DROP TABLE IF EXISTS attendance_marks;
DROP TABLE IF EXISTS attendance_rolls;
DROP TABLE IF EXISTS attendance_closures;
DROP TABLE IF EXISTS attendance_settings;
DELETE FROM schema_migrations WHERE version='0150_attendance';
