-- EduSync V2, lot 4c — « Le bulletin de cette année est arrivé » (owner, 2026-11-26). Additive.
-- The bulletin is the NATIONAL model, but in the DRC each school buys the State's printed bulletins and discovers the new
-- model (weightings, order, a course added by the State — even one not taught in the class) before the platform does.
-- The school's direction applies it at once for one official class (parent project: version comparison, migration of the
-- local programme, marks converted with round(mark ÷ old max × new max), every conversion traced, cancellable until
-- applied, nothing ever deleted). What a school reports is offered to the other schools (lines only, never who).

-- 1. a programme line may come from the State's new bulletin, and a course of the bulletin may not be taught in the class
ALTER TABLE pedagogy_programme_lines DROP CONSTRAINT IF EXISTS pedagogy_programme_lines_source_check;
ALTER TABLE pedagogy_programme_lines ADD CONSTRAINT pedagogy_programme_lines_source_check CHECK (source IN ('OFFICIEL','ECOLE','AJOUT_ETAT'));
ALTER TABLE pedagogy_programme_lines ADD COLUMN IF NOT EXISTS taught boolean NOT NULL DEFAULT true;
DO $$ BEGIN
  ALTER TABLE pedagogy_programme_lines ADD CONSTRAINT programme_line_not_taught_not_counted CHECK (taught OR NOT calculable);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- 2. a converted mark keeps its history (the old value stays readable)
ALTER TABLE pedagogy_grade_history DROP CONSTRAINT IF EXISTS pedagogy_grade_history_source_check;
ALTER TABLE pedagogy_grade_history ADD CONSTRAINT pedagogy_grade_history_source_check CHECK (source IN ('WEB','OFFLINE','PASTE','CONVERSION'));

-- 3. the change of one official class by one school: draft → applied | cancelled
CREATE TABLE IF NOT EXISTS pedagogy_model_changes (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  academic_year_id uuid NOT NULL REFERENCES academic_years(id) ON DELETE CASCADE,
  ref_class_code varchar(16) NOT NULL REFERENCES ref_classes(code),
  from_programme_id uuid REFERENCES pedagogy_programmes(id),
  to_programme_id uuid REFERENCES pedagogy_programmes(id),
  status varchar(10) NOT NULL DEFAULT 'DRAFT' CHECK (status IN ('DRAFT','APPLIED','CANCELLED')),
  origin varchar(12) NOT NULL DEFAULT 'SCHOOL' CHECK (origin IN ('SCHOOL','SHARED')),     -- typed here, or taken from another school
  note varchar(500),
  opened_by uuid REFERENCES school_memberships(id),
  opened_at timestamptz NOT NULL DEFAULT now(),
  decided_by uuid REFERENCES school_memberships(id),
  decided_at timestamptz,
  summary jsonb NOT NULL DEFAULT '{}'::jsonb,
  version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
  CHECK ((status = 'DRAFT') = (decided_at IS NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_pedagogy_model_change_draft ON pedagogy_model_changes(school_id, academic_year_id, ref_class_code) WHERE status = 'DRAFT';

-- the State's new bulletin for that class, line by line (the target programme)
CREATE TABLE IF NOT EXISTS pedagogy_model_change_lines (
  change_id uuid NOT NULL REFERENCES pedagogy_model_changes(id) ON DELETE CASCADE,
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  course_code varchar(96) NOT NULL REFERENCES ref_courses(code),
  sort_order smallint NOT NULL CHECK (sort_order > 0),
  source varchar(12) NOT NULL CHECK (source IN ('OFFICIEL','AJOUT_ETAT')),
  mandatory boolean NOT NULL DEFAULT true,
  has_exam boolean NOT NULL,
  calculable boolean NOT NULL DEFAULT true,
  taught boolean NOT NULL DEFAULT true,
  max_p1 smallint NOT NULL CHECK (max_p1 >= 0), max_p2 smallint NOT NULL CHECK (max_p2 >= 0), max_ex1 smallint NOT NULL CHECK (max_ex1 >= 0),
  max_p3 smallint NOT NULL CHECK (max_p3 >= 0), max_p4 smallint NOT NULL CHECK (max_p4 >= 0), max_ex2 smallint NOT NULL CHECK (max_ex2 >= 0),
  max_p5 smallint NOT NULL CHECK (max_p5 >= 0), max_p6 smallint NOT NULL CHECK (max_p6 >= 0), max_ex3 smallint NOT NULL CHECK (max_ex3 >= 0),
  PRIMARY KEY (change_id, course_code),
  CONSTRAINT model_line_exam_is_double CHECK (NOT has_exam OR (max_ex1 = 2*max_p1 AND max_ex2 = 2*max_p3 AND max_ex3 = 2*max_p5)),
  CONSTRAINT model_line_no_exam CHECK (has_exam OR (max_ex1 = 0 AND max_ex2 = 0 AND max_ex3 = 0)),
  CONSTRAINT model_line_equal_periods CHECK (max_p1 = max_p2 AND max_p3 = max_p4 AND max_p5 = max_p6),
  CONSTRAINT model_line_not_taught_not_counted CHECK (taught OR NOT calculable)
);

-- every converted mark (parent: TransformationNote — formula locked, traced)
CREATE TABLE IF NOT EXISTS pedagogy_grade_conversions (
  id bigserial PRIMARY KEY,
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  change_id uuid NOT NULL REFERENCES pedagogy_model_changes(id),
  grade_id uuid NOT NULL REFERENCES pedagogy_grades(id) ON DELETE CASCADE,
  old_value smallint NOT NULL, old_max smallint NOT NULL CHECK (old_max > 0),
  new_value smallint NOT NULL, new_max smallint NOT NULL CHECK (new_max > 0),
  converted_at timestamptz NOT NULL DEFAULT now(),
  CHECK (new_value BETWEEN 0 AND new_max)
);

-- what a school reported, for the other schools (structure only: lines; the reporting school is never shown)
CREATE TABLE IF NOT EXISTS pedagogy_model_reports (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  change_id uuid NOT NULL REFERENCES pedagogy_model_changes(id) ON DELETE CASCADE,
  ref_class_code varchar(16) NOT NULL REFERENCES ref_classes(code),
  school_year varchar(12) NOT NULL,                          -- the year label of the reporting school (e.g. 2026-2027)
  signature varchar(64) NOT NULL,                            -- hash of the lines: same bulletin → same signature
  lines jsonb NOT NULL,
  reported_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (change_id)
);
CREATE INDEX IF NOT EXISTS idx_pedagogy_model_reports_class ON pedagogy_model_reports(ref_class_code, school_year, signature);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['pedagogy_model_changes','pedagogy_model_change_lines','pedagogy_grade_conversions','pedagogy_model_reports'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', t);
    EXECUTE format('CREATE POLICY tenant_isolation ON %I USING (school_id = current_setting(''app.school_id'', true)::uuid) '
                   'WITH CHECK (school_id = current_setting(''app.school_id'', true)::uuid)', t);
  END LOOP;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_tenant') THEN
    GRANT SELECT, INSERT, UPDATE ON pedagogy_model_changes TO edusync_tenant;
    GRANT SELECT, INSERT, UPDATE, DELETE ON pedagogy_model_change_lines TO edusync_tenant;   -- a draft is edited freely
    GRANT SELECT, INSERT ON pedagogy_grade_conversions, pedagogy_model_reports TO edusync_tenant;
    GRANT USAGE, SELECT ON SEQUENCE pedagogy_grade_conversions_id_seq TO edusync_tenant;
  END IF;
END $$;

-- The bulletins already reported by OTHER schools for one official class and school year: the lines and how many schools,
-- never which school (the reports table is FORCE RLS: a school sees only its own rows).
CREATE OR REPLACE FUNCTION pedagogy_model_suggestions(p_ref_class text, p_year text, p_school uuid)
  RETURNS TABLE(signature text, lines jsonb, schools bigint, first_reported timestamptz)
  LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
  AS $$ SELECT r.signature::text, (array_agg(r.lines ORDER BY r.reported_at))[1], count(DISTINCT r.school_id), min(r.reported_at)
          FROM pedagogy_model_reports r
         WHERE r.ref_class_code = p_ref_class AND r.school_year = p_year AND r.school_id <> p_school
         GROUP BY r.signature ORDER BY count(DISTINCT r.school_id) DESC, min(r.reported_at) $$;
REVOKE ALL ON FUNCTION pedagogy_model_suggestions(text, text, uuid) FROM PUBLIC;
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_tenant') THEN
    GRANT EXECUTE ON FUNCTION pedagogy_model_suggestions(text, text, uuid) TO edusync_tenant;
  END IF;
END $$;
