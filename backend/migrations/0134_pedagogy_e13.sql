-- EduSync V2 — E13, the « points scolaires » of the 4e des humanités (owner, 2026-11-27). The school (the titular with the
-- préfet) decides the percentage of the year of every pupil; the archive bulletins are redone to give exactly it, the
-- pupil's profile kept. The decision is kept with who and when, the marks before it too: it can be cancelled.
ALTER TABLE pedagogy_grade_history DROP CONSTRAINT IF EXISTS pedagogy_grade_history_source_check;
ALTER TABLE pedagogy_grade_history ADD CONSTRAINT pedagogy_grade_history_source_check
  CHECK (source IN ('WEB','OFFLINE','PASTE','CONVERSION','RATTRAPAGE','CHGT_CLASSE','E13'));
CREATE TABLE IF NOT EXISTS pedagogy_e13 (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  academic_year_id uuid NOT NULL REFERENCES academic_years(id) ON DELETE CASCADE,
  class_id uuid NOT NULL REFERENCES school_classes(id) ON DELETE CASCADE,
  status varchar(10) NOT NULL DEFAULT 'APPLIED' CHECK (status IN ('APPLIED','CANCELLED')),
  maximum integer NOT NULL CHECK (maximum > 0),
  items jsonb NOT NULL,                     -- [{student_id, name, percent, total}] in the order of the fiche
  previous jsonb NOT NULL,                  -- the marks before: [{student_id, course_code, period_code, status, value, max_value}]
  applied_by uuid REFERENCES school_memberships(id),
  applied_by_name varchar(180),
  applied_at timestamptz NOT NULL DEFAULT now(),
  cancelled_by uuid REFERENCES school_memberships(id),
  cancelled_at timestamptz,
  CHECK ((status = 'CANCELLED') = (cancelled_at IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_pedagogy_e13_active ON pedagogy_e13(class_id) WHERE status = 'APPLIED';
DO $$ BEGIN
  ALTER TABLE pedagogy_e13 ENABLE ROW LEVEL SECURITY;
  ALTER TABLE pedagogy_e13 FORCE ROW LEVEL SECURITY;
  DROP POLICY IF EXISTS tenant_isolation ON pedagogy_e13;
  CREATE POLICY tenant_isolation ON pedagogy_e13 USING (school_id = current_setting('app.school_id', true)::uuid)
    WITH CHECK (school_id = current_setting('app.school_id', true)::uuid);
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_tenant') THEN
    GRANT SELECT, INSERT ON pedagogy_e13 TO edusync_tenant;
    GRANT UPDATE (status, cancelled_by, cancelled_at) ON pedagogy_e13 TO edusync_tenant;
  END IF;
END $$;
