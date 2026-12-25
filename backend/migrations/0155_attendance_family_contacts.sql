-- Présences, étape 3 (owner, 2026-12-25): « élèves à suivre » — who contacted the family of a pupil who misses school, when and
-- how, so that two members do not call the same family. Additive only. A contact is never changed nor erased.
CREATE TABLE IF NOT EXISTS attendance_family_contacts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  academic_year_id uuid NOT NULL REFERENCES academic_years(id),
  student_id uuid NOT NULL REFERENCES students(id),
  contacted_on date NOT NULL,
  how varchar(12) NOT NULL CHECK (how IN ('CALL','MESSAGE','MEETING','UNREACHABLE')),
  note varchar(200) NOT NULL DEFAULT '',
  created_by uuid NOT NULL REFERENCES users(id),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_attendance_family_contacts_latest ON attendance_family_contacts(school_id, academic_year_id, student_id, created_at DESC);
ALTER TABLE attendance_family_contacts ENABLE ROW LEVEL SECURITY;
ALTER TABLE attendance_family_contacts FORCE ROW LEVEL SECURITY;
DO $$ BEGIN CREATE POLICY attendance_family_contacts_tenant ON attendance_family_contacts
  USING (school_id = current_setting('app.school_id', true)::uuid)
  WITH CHECK (school_id = current_setting('app.school_id', true)::uuid);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
GRANT SELECT, INSERT ON attendance_family_contacts TO edusync_tenant;
