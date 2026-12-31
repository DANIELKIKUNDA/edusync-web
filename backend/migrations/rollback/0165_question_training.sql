-- Rollback of 0165 (manual, owner decision only: what the team taught the engine is LOST; the code must be rolled back too).
DROP TABLE IF EXISTS question_heard, question_sayings;
DELETE FROM rbac_role_capabilities WHERE capability_code='platform.questions.train';
DELETE FROM platform_capability_grants WHERE capability_code='platform.questions.train';
DELETE FROM capability_catalog WHERE code='platform.questions.train';
DELETE FROM schema_migrations WHERE version='0165_question_training';
