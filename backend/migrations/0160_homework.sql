-- 0160 — Homework (owner, 2026-12-28): the teacher notes it, the parents of the class read it. Additive only. A homework is never
-- changed: a mistake is withdrawn, and written again. The school decides whether its parents see this part.
CREATE TABLE IF NOT EXISTS pedagogy_homework (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  class_id uuid NOT NULL REFERENCES school_classes(id) ON DELETE CASCADE,
  course_code varchar(96) NOT NULL REFERENCES ref_courses(code),
  body varchar(500) NOT NULL,
  given_on date NOT NULL,
  due_on date NOT NULL,
  membership_id uuid NOT NULL REFERENCES school_memberships(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  withdrawn_at timestamptz,
  CHECK (due_on > given_on)
);
CREATE INDEX IF NOT EXISTS idx_pedagogy_homework_class ON pedagogy_homework(school_id, class_id, due_on) WHERE withdrawn_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_pedagogy_homework_teacher ON pedagogy_homework(school_id, membership_id, given_on) WHERE withdrawn_at IS NULL;
ALTER TABLE pedagogy_homework ENABLE ROW LEVEL SECURITY;
ALTER TABLE pedagogy_homework FORCE ROW LEVEL SECURITY;
DO $$ BEGIN CREATE POLICY pedagogy_homework_tenant ON pedagogy_homework
  USING (school_id = current_setting('app.school_id', true)::uuid)
  WITH CHECK (school_id = current_setting('app.school_id', true)::uuid);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
GRANT SELECT, INSERT, UPDATE ON pedagogy_homework TO edusync_tenant;
ALTER TABLE parent_portal_settings ADD COLUMN IF NOT EXISTS homework boolean NOT NULL DEFAULT true;
