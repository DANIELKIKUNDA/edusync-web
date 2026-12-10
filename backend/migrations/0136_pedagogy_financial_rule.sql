-- EduSync V2 — the financial rule of the deliberation (owner, 2026-11-28): when the school imposes it, a pupil who succeeded
-- but has fees overdue goes to the repêchage in at most 3 main courses (his repêchage marks do not count: he comes to pay).
-- 0 = the school does not apply it. The bulletins are never blocked for the teachers.
ALTER TABLE pedagogy_deliberation_criteria ADD COLUMN IF NOT EXISTS financial_courses smallint NOT NULL DEFAULT 0;
DO $$ BEGIN
  ALTER TABLE pedagogy_deliberation_criteria ADD CONSTRAINT deliberation_financial_courses CHECK (financial_courses BETWEEN 0 AND 3);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
