-- Rollback of 0155 (manual, owner decision only: the contacts noted are LOST; the code must be rolled back too).
DROP TABLE IF EXISTS attendance_family_contacts;
DELETE FROM schema_migrations WHERE version='0155_attendance_family_contacts';
