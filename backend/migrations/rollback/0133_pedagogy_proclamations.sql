-- Rollback of 0133 (manual, owner decision only): the archived proclamation lists are lost.
DROP TABLE IF EXISTS pedagogy_proclamations;
DELETE FROM schema_migrations WHERE version='0133_pedagogy_proclamations';
