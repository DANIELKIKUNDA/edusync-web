-- Rollback of 0162 (manual, owner decision only: the requests are LOST, the schools already opened stay; the code must be rolled back too).
DROP TABLE IF EXISTS school_opening_requests;
DROP SEQUENCE IF EXISTS school_opening_seq;
DELETE FROM schema_migrations WHERE version='0162_school_openings';
