-- EduSync V2 — the « Code du Centre » of the Examen d'État (owner, 2026-12-14). Every pupil of a 4e des humanités sits
-- the Examen d'État in the same centre: the titular of the class (or the direction) types the code once, and it is
-- printed in the boxes of the « EXAMEN D'ETAT » frame on the bulletin of every pupil of the class.
CREATE TABLE IF NOT EXISTS pedagogy_exam_centres (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  academic_year_id uuid NOT NULL REFERENCES academic_years(id) ON DELETE CASCADE,
  class_id uuid NOT NULL REFERENCES school_classes(id) ON DELETE CASCADE,
  code varchar(12) NOT NULL CHECK (code ~ '^[0-9A-Z]{1,12}$'),
  entered_by uuid REFERENCES school_memberships(id),
  entered_at timestamptz NOT NULL DEFAULT now(),
  version integer NOT NULL DEFAULT 1,
  UNIQUE (class_id, academic_year_id)
);
DO $$ BEGIN
  ALTER TABLE pedagogy_exam_centres ENABLE ROW LEVEL SECURITY;
  ALTER TABLE pedagogy_exam_centres FORCE ROW LEVEL SECURITY;
  DROP POLICY IF EXISTS tenant_isolation ON pedagogy_exam_centres;
  CREATE POLICY tenant_isolation ON pedagogy_exam_centres USING (school_id = current_setting('app.school_id', true)::uuid)
    WITH CHECK (school_id = current_setting('app.school_id', true)::uuid);
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_tenant') THEN
    GRANT SELECT, INSERT ON pedagogy_exam_centres TO edusync_tenant;
    GRANT UPDATE (code, entered_by, entered_at, version) ON pedagogy_exam_centres TO edusync_tenant;
  END IF;
END $$;
