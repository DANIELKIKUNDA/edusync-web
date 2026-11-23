-- Rollback of 0129 (manual, owner decision only): the official identity numbers entered by the schools are lost.
ALTER TABLE students DROP COLUMN IF EXISTS permanent_number;
ALTER TABLE students DROP COLUMN IF EXISTS mineduc_id;
ALTER TABLE schools DROP COLUMN IF EXISTS educational_province;
ALTER TABLE schools DROP COLUMN IF EXISTS commune;
ALTER TABLE schools DROP COLUMN IF EXISTS mineduc_code;
DELETE FROM schema_migrations WHERE version='0129_bulletin_identity_fields';
