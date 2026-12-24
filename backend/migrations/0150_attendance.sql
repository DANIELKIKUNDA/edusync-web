-- Présences, étape 1 : l'appel (owner, 2026-12-24). Additive only.
-- The titular of the class (or who replaces him), the discipline director, the directeur des études or the section
-- director calls the roll; never a pupil. Each school
-- chooses Monday-Friday or Monday-Saturday, one or two calls a day for maternelle and primaire, and its days off.
CREATE TABLE IF NOT EXISTS attendance_settings (
  school_id uuid PRIMARY KEY REFERENCES schools(id) ON DELETE CASCADE,
  saturday boolean NOT NULL DEFAULT false,
  twice_sections text[] NOT NULL DEFAULT '{}' CHECK (twice_sections <@ ARRAY['MATERNELLE','PRIMAIRE']),
  updated_by uuid REFERENCES users(id),
  updated_at timestamptz NOT NULL DEFAULT now()
);

-- A day off is never erased: it is withdrawn, with who and when.
CREATE TABLE IF NOT EXISTS attendance_closures (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  academic_year_id uuid NOT NULL REFERENCES academic_years(id) ON DELETE CASCADE,
  label varchar(80) NOT NULL CHECK (length(btrim(label)) >= 3),
  starts_on date NOT NULL,
  ends_on date NOT NULL,
  created_by uuid REFERENCES users(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  removed_by uuid REFERENCES users(id),
  removed_at timestamptz,
  CHECK (ends_on >= starts_on)
);
CREATE INDEX IF NOT EXISTS idx_attendance_closures ON attendance_closures(school_id, academic_year_id) WHERE removed_at IS NULL;

-- One call per class, day and moment (entry; exit when the school calls twice).
CREATE TABLE IF NOT EXISTS attendance_rolls (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  academic_year_id uuid NOT NULL REFERENCES academic_years(id) ON DELETE CASCADE,
  class_id uuid NOT NULL REFERENCES school_classes(id) ON DELETE CASCADE,
  day date NOT NULL,
  moment varchar(5) NOT NULL CHECK (moment IN ('ENTRY','EXIT')),
  taken_by uuid NOT NULL REFERENCES users(id),
  taken_at timestamptz NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (class_id, day, moment)
);
CREATE INDEX IF NOT EXISTS idx_attendance_rolls_day ON attendance_rolls(school_id, academic_year_id, day);

-- Every pupil called has his line, present ones too: a later transfer never changes the averages of the past.
CREATE TABLE IF NOT EXISTS attendance_marks (
  roll_id uuid NOT NULL REFERENCES attendance_rolls(id) ON DELETE CASCADE,
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  student_id uuid NOT NULL REFERENCES students(id),
  status varchar(7) NOT NULL CHECK (status IN ('PRESENT','ABSENT','LATE')),
  PRIMARY KEY (roll_id, student_id)
);
CREATE INDEX IF NOT EXISTS idx_attendance_marks_pupil ON attendance_marks(school_id, student_id) WHERE status <> 'PRESENT';

-- A correction keeps what was there before, the reason and who.
CREATE TABLE IF NOT EXISTS attendance_corrections (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  roll_id uuid NOT NULL REFERENCES attendance_rolls(id) ON DELETE CASCADE,
  student_id uuid NOT NULL REFERENCES students(id),
  old_status varchar(7) NOT NULL,
  new_status varchar(7) NOT NULL,
  reason varchar(200) NOT NULL CHECK (length(btrim(reason)) >= 3),
  corrected_by uuid NOT NULL REFERENCES users(id),
  corrected_at timestamptz NOT NULL DEFAULT now(),
  CHECK (old_status <> new_status)
);
CREATE INDEX IF NOT EXISTS idx_attendance_corrections ON attendance_corrections(roll_id, student_id);

-- Why a pupil is absent, for one or several days: noted by the titular or the direction, withdrawn but never erased.
CREATE TABLE IF NOT EXISTS attendance_excuses (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  student_id uuid NOT NULL REFERENCES students(id),
  starts_on date NOT NULL,
  ends_on date NOT NULL,
  reason varchar(12) NOT NULL CHECK (reason IN ('SICK','BEREAVEMENT','FAMILY','PERMISSION','FEES','OTHER')),
  note varchar(200) NOT NULL DEFAULT '',
  created_by uuid NOT NULL REFERENCES users(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  removed_by uuid REFERENCES users(id),
  removed_at timestamptz,
  CHECK (ends_on >= starts_on)
);
CREATE INDEX IF NOT EXISTS idx_attendance_excuses ON attendance_excuses(school_id, student_id) WHERE removed_at IS NULL;

-- The titular is absent: the direction entrusts the calls of his class to another member for some days.
CREATE TABLE IF NOT EXISTS attendance_covers (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  class_id uuid NOT NULL REFERENCES school_classes(id) ON DELETE CASCADE,
  membership_id uuid NOT NULL REFERENCES school_memberships(id) ON DELETE CASCADE,
  starts_on date NOT NULL,
  ends_on date NOT NULL,
  created_by uuid NOT NULL REFERENCES users(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  removed_by uuid REFERENCES users(id),
  removed_at timestamptz,
  CHECK (ends_on >= starts_on)
);
CREATE INDEX IF NOT EXISTS idx_attendance_covers ON attendance_covers(school_id, class_id) WHERE removed_at IS NULL;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['attendance_settings','attendance_closures','attendance_rolls','attendance_marks','attendance_corrections','attendance_excuses','attendance_covers'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', t);
    EXECUTE format('CREATE POLICY tenant_isolation ON %I USING (school_id = current_setting(''app.school_id'', true)::uuid) '
                   'WITH CHECK (school_id = current_setting(''app.school_id'', true)::uuid)', t);
  END LOOP;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_tenant') THEN
    GRANT SELECT, INSERT, UPDATE ON attendance_settings, attendance_closures, attendance_marks, attendance_excuses, attendance_covers TO edusync_tenant;
    GRANT SELECT, INSERT ON attendance_rolls, attendance_corrections TO edusync_tenant;
  END IF;
END $$;

INSERT INTO capability_catalog(code,domain_name,group_name,label,action_code,risk,offline_policy,audit_required,
  scope_types,source_status,prerequisites,outputs,sensitive,notes,registry_version)
VALUES
 ('pedagogy.attendance.take','Pédagogie','Présences','Faire l''appel de sa classe','take','LOW','LOCAL_WRITE_SYNC',true,
  '["SCHOOL","SECTION"]','OWNER_APPROVED','["pedagogy.referential.read"]','[]',true,'L''enseignant : seulement les classes dont il est titulaire. Jamais un élève.','3.0.0'),
 ('pedagogy.attendance.read','Pédagogie','Présences','Suivre les absences, les retards et les registres d''appel','read','LOW','SERVER_ONLY',false,
  '["SCHOOL","SECTION"]','OWNER_APPROVED','["pedagogy.referential.read"]','[]',true,'Lecture : direction, préfet, promoteur','3.0.0'),
 ('pedagogy.attendance.configure','Pédagogie','Présences','Régler les jours d''école, les congés et le nombre d''appels','configure','MEDIUM','SERVER_ONLY',true,
  '["SCHOOL"]','OWNER_APPROVED','["pedagogy.attendance.read"]','[]',false,'Chaque école choisit','3.0.0')
ON CONFLICT (code) DO UPDATE SET label=EXCLUDED.label, notes=EXCLUDED.notes, active=true, updated_at=now();
UPDATE capability_catalog SET school_adjustable=true
 WHERE code IN ('pedagogy.attendance.take','pedagogy.attendance.read','pedagogy.attendance.configure');

WITH grants(role_code, capability_code) AS (VALUES
  ('ENSEIGNANT','pedagogy.attendance.take'), ('DIRECTEUR_DISCIPLINE','pedagogy.attendance.take'), ('DIRECTEUR_ETUDES','pedagogy.attendance.take'),
  ('DIRECTION_SECTION','pedagogy.attendance.take'),
  ('ADMIN_SYSTEME_ECOLE','pedagogy.attendance.read'), ('PROMOTEUR','pedagogy.attendance.read'), ('PREFET_ETUDES','pedagogy.attendance.read'),
  ('DIRECTEUR_ETUDES','pedagogy.attendance.read'), ('DIRECTEUR_DISCIPLINE','pedagogy.attendance.read'), ('DIRECTION_SECTION','pedagogy.attendance.read'),
  ('ADMIN_SYSTEME_ECOLE','pedagogy.attendance.configure'), ('PREFET_ETUDES','pedagogy.attendance.configure'),
  ('DIRECTEUR_ETUDES','pedagogy.attendance.configure'), ('DIRECTEUR_DISCIPLINE','pedagogy.attendance.configure')
)
INSERT INTO rbac_role_capabilities(role_id, capability_code)
SELECT r.id, g.capability_code FROM grants g JOIN rbac_roles r ON r.code=g.role_code AND r.kind='SCHOOL_STANDARD'
JOIN capability_catalog c ON c.code=g.capability_code
ON CONFLICT DO NOTHING;
