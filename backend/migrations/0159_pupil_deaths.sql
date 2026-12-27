-- 0159 — A death is not a dropout (owner, 2026-12-27). It leaves the school as a departure does (no call, no later fee, no
-- reminder), so the event stays an ABANDON for every rule of departure; its cause says it is a death, and the pupil carries it.
-- Only the day is kept: never what he died of.
ALTER TABLE student_status_events ADD COLUMN IF NOT EXISTS cause varchar(20);
ALTER TABLE student_status_events DROP CONSTRAINT IF EXISTS student_status_events_cause_check;
ALTER TABLE student_status_events ADD CONSTRAINT student_status_events_cause_check CHECK (cause IS NULL OR (cause='DEATH' AND event_type='ABANDON'));
ALTER TABLE students ADD COLUMN IF NOT EXISTS deceased boolean NOT NULL DEFAULT false;
ALTER TABLE students DROP CONSTRAINT IF EXISTS students_deceased_check;
ALTER TABLE students ADD CONSTRAINT students_deceased_check CHECK (NOT deceased OR status='ABANDON');
