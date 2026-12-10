-- EduSync V2, lot 4b — the identity printed on the OFFICIAL MINEDUC bulletin (owner, 2026-11-23). Additive, all optional:
-- an empty field leaves its official cell empty (the teacher fills it by hand, as today).
--   school : CODE (9 boxes), COMMUNE / TERRITOIRE, PROVINCE EDUCATIONNELLE (e.g. « HAUT-KATANGA 1 », not the administrative
--            province already stored);
--   pupil  : N° ID (23 boxes) and N° PERM (13 boxes) given by the State.
ALTER TABLE schools ADD COLUMN IF NOT EXISTS mineduc_code varchar(16);
ALTER TABLE schools ADD COLUMN IF NOT EXISTS commune varchar(120);
ALTER TABLE schools ADD COLUMN IF NOT EXISTS educational_province varchar(120);
ALTER TABLE students ADD COLUMN IF NOT EXISTS mineduc_id varchar(32);
ALTER TABLE students ADD COLUMN IF NOT EXISTS permanent_number varchar(20);
DO $$ BEGIN
  ALTER TABLE schools ADD CONSTRAINT schools_mineduc_code_digits CHECK (mineduc_code IS NULL OR mineduc_code ~ '^[0-9A-Z]{1,16}$');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN
  ALTER TABLE students ADD CONSTRAINT students_mineduc_id_chars CHECK (mineduc_id IS NULL OR mineduc_id ~ '^[0-9A-Z]{1,32}$');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN
  ALTER TABLE students ADD CONSTRAINT students_permanent_number_chars CHECK (permanent_number IS NULL OR permanent_number ~ '^[0-9A-Z]{1,20}$');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
-- the school saves its own identity (0086: column-level grant), the new identity columns included
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_tenant') THEN
    GRANT UPDATE (mineduc_code, commune, educational_province) ON schools TO edusync_tenant;
  END IF;
END $$;
