-- EduSync V2, lot 4g — « Proclamer » (owner, 2026-11-26). The titular of the class clicks it (the direction may, for a class of
-- its sections); the list read to the pupils is archived as it was — never redone — with who proclaimed it and when. The
-- bulletins keep being recomputed (end of trimester / semester / year); a cancelled proclamation is kept with its reason.
CREATE TABLE IF NOT EXISTS pedagogy_proclamations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  academic_year_id uuid NOT NULL REFERENCES academic_years(id) ON DELETE CASCADE,
  class_id uuid NOT NULL REFERENCES school_classes(id) ON DELETE CASCADE,
  column_code varchar(8) NOT NULL CHECK (column_code IN ('P1','P2','EX1','TOT_S1','P3','P4','EX2','TOT_S2','P5','P6','EX3','TOT_T1','TOT_T2','TOT_T3','TG')),
  status varchar(10) NOT NULL DEFAULT 'PROCLAIMED' CHECK (status IN ('PROCLAIMED','CANCELLED')),
  snapshot jsonb NOT NULL,                                   -- the list as read: pupils, places, totals, statistics, header
  classified smallint NOT NULL CHECK (classified >= 0),
  non_classified smallint NOT NULL CHECK (non_classified >= 0),
  proclaimed_by uuid REFERENCES school_memberships(id),
  proclaimed_by_name varchar(180),
  proclaimed_at timestamptz NOT NULL DEFAULT now(),
  cancelled_by uuid REFERENCES school_memberships(id),
  cancelled_at timestamptz,
  cancel_reason varchar(500),
  CHECK ((status = 'CANCELLED') = (cancelled_at IS NOT NULL)),
  CHECK (status <> 'CANCELLED' OR length(trim(coalesce(cancel_reason, ''))) >= 5)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_pedagogy_proclamation_active ON pedagogy_proclamations(class_id, column_code) WHERE status = 'PROCLAIMED';
CREATE INDEX IF NOT EXISTS idx_pedagogy_proclamations_year ON pedagogy_proclamations(school_id, academic_year_id, class_id);
DO $$ BEGIN
  ALTER TABLE pedagogy_proclamations ENABLE ROW LEVEL SECURITY;
  ALTER TABLE pedagogy_proclamations FORCE ROW LEVEL SECURITY;
  DROP POLICY IF EXISTS tenant_isolation ON pedagogy_proclamations;
  CREATE POLICY tenant_isolation ON pedagogy_proclamations USING (school_id = current_setting('app.school_id', true)::uuid)
    WITH CHECK (school_id = current_setting('app.school_id', true)::uuid);
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_tenant') THEN
    GRANT SELECT, INSERT ON pedagogy_proclamations TO edusync_tenant;
    GRANT UPDATE (status, cancelled_by, cancelled_at, cancel_reason) ON pedagogy_proclamations TO edusync_tenant;   -- the list itself never changes
  END IF;
END $$;
