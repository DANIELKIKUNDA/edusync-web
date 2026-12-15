-- Rollback of 0145 (manual, owner decision only): the codes of the centres are lost (the bulletins print the boxes empty).
DROP TABLE IF EXISTS pedagogy_exam_centres;
DELETE FROM schema_migrations WHERE version='0145_pedagogy_exam_centre';
