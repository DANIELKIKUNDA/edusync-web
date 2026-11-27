-- EduSync V2 — the deliberations of the end of the year (owner, 2026-11-27, préfet des études). The conseil de classe fixes
-- its criteria (for the whole school, a level or one class); the first deliberation raises and balances the marks
-- (relèvement, péréquation) and decides who succeeds, who goes to the repêchage (7e EB to 3e) or to a rattrapage; the
-- teachers then give the repêchage marks in %; the second deliberation decides « a réussi / a échoué ». Every decision is
-- kept with who and when, the marks before too: it can be cancelled.
ALTER TABLE pedagogy_grade_history DROP CONSTRAINT IF EXISTS pedagogy_grade_history_source_check;
ALTER TABLE pedagogy_grade_history ADD CONSTRAINT pedagogy_grade_history_source_check
  CHECK (source IN ('WEB','OFFLINE','PASTE','CONVERSION','RATTRAPAGE','CHGT_CLASSE','E13','DELIBERATION'));

CREATE TABLE IF NOT EXISTS pedagogy_deliberation_criteria (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  academic_year_id uuid NOT NULL REFERENCES academic_years(id) ON DELETE CASCADE,
  scope varchar(6) NOT NULL CHECK (scope IN ('SCHOOL','LEVEL','CLASS')),
  scope_key varchar(64) NOT NULL DEFAULT '',          -- '' for the school, « HUMANITE-2 » for a level, the class id for a class
  deliberate_from numeric(5,2) NOT NULL CHECK (deliberate_from BETWEEN 0 AND 100),
  success numeric(5,2) NOT NULL CHECK (success BETWEEN 0 AND 100),
  light_margin numeric(5,2) NOT NULL CHECK (light_margin BETWEEN 0 AND 50),
  max_light smallint CHECK (max_light IS NULL OR max_light >= 0),
  updated_by uuid REFERENCES school_memberships(id),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CHECK (deliberate_from <= success),
  UNIQUE (school_id, academic_year_id, scope, scope_key)
);

CREATE TABLE IF NOT EXISTS pedagogy_deliberations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  academic_year_id uuid NOT NULL REFERENCES academic_years(id) ON DELETE CASCADE,
  class_id uuid NOT NULL REFERENCES school_classes(id) ON DELETE CASCADE,
  round smallint NOT NULL CHECK (round IN (1, 2)),
  status varchar(10) NOT NULL DEFAULT 'APPLIED' CHECK (status IN ('APPLIED','CANCELLED')),
  criteria jsonb NOT NULL,
  proposals jsonb NOT NULL,                 -- per pupil: decision, repêchage / rattrapage courses, moves, motive of a change
  previous jsonb NOT NULL DEFAULT '[]',     -- the marks before (round 1): [{student_id, course_code, period_code, status, value, max_value}]
  applied_by uuid REFERENCES school_memberships(id),
  applied_by_name varchar(180),
  applied_at timestamptz NOT NULL DEFAULT now(),
  cancelled_by uuid REFERENCES school_memberships(id),
  cancelled_at timestamptz,
  CHECK ((status = 'CANCELLED') = (cancelled_at IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_pedagogy_deliberation_active ON pedagogy_deliberations(class_id, round) WHERE status = 'APPLIED';

CREATE TABLE IF NOT EXISTS pedagogy_repechage_marks (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  academic_year_id uuid NOT NULL REFERENCES academic_years(id) ON DELETE CASCADE,
  class_id uuid NOT NULL REFERENCES school_classes(id) ON DELETE CASCADE,
  student_id uuid NOT NULL REFERENCES students(id),
  course_code varchar(96) NOT NULL REFERENCES ref_courses(code),
  percent smallint CHECK (percent IS NULL OR percent BETWEEN 0 AND 100),   -- the teacher gives the repêchage in %
  entered_by uuid REFERENCES school_memberships(id),
  entered_at timestamptz NOT NULL DEFAULT now(),
  version bigint NOT NULL DEFAULT 1,
  UNIQUE (class_id, student_id, course_code)
);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['pedagogy_deliberation_criteria','pedagogy_deliberations','pedagogy_repechage_marks'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', t);
    EXECUTE format('CREATE POLICY tenant_isolation ON %I USING (school_id = current_setting(''app.school_id'', true)::uuid) '
                   'WITH CHECK (school_id = current_setting(''app.school_id'', true)::uuid)', t);
  END LOOP;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_tenant') THEN
    GRANT SELECT, INSERT, UPDATE ON pedagogy_deliberation_criteria, pedagogy_repechage_marks TO edusync_tenant;
    GRANT SELECT, INSERT ON pedagogy_deliberations TO edusync_tenant;
    GRANT UPDATE (status, cancelled_by, cancelled_at) ON pedagogy_deliberations TO edusync_tenant;
  END IF;
END $$;
