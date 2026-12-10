-- Rollback of 0131 (manual, owner decision only): the dashes are removed from the codes already entered first.
UPDATE schools SET mineduc_code = replace(mineduc_code, '-', '') WHERE mineduc_code LIKE '%-%';
ALTER TABLE schools DROP CONSTRAINT IF EXISTS schools_mineduc_code_digits;
ALTER TABLE schools ADD CONSTRAINT schools_mineduc_code_digits CHECK (mineduc_code IS NULL OR mineduc_code ~ '^[0-9A-Z]{1,16}$');
DELETE FROM schema_migrations WHERE version='0131_school_code_dash';
