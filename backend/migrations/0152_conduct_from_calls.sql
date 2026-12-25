-- Présences, étape 2 : la conduite suit l'appel (propriétaire, 24/12/2026). Tant que la période est ouverte, EduSync calcule ;
-- à la clôture, les faits de l'appel sont écrits une fois, pour que le bulletin ne bouge plus. Additive only.
ALTER TABLE pedagogy_conduct_facts ADD COLUMN IF NOT EXISTS origin varchar(10) NOT NULL DEFAULT 'MEMBER' CHECK (origin IN ('MEMBER','ATTENDANCE'));
CREATE UNIQUE INDEX IF NOT EXISTS uq_conduct_fact_from_call ON pedagogy_conduct_facts(school_id, academic_year_id, student_id, occurred_on, rule_code)
  WHERE origin='ATTENDANCE' AND cancelled_at IS NULL;
