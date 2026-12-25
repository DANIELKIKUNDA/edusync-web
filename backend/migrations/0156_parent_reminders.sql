-- Rappels automatiques aux parents (owner, 2026-12-25: « c'est le système lui-même qui signale »): the lates, and the fees
-- of the month at the dates the school chose. Additive only; nothing leaves before the school switches the reminders on.
ALTER TABLE parent_portal_settings ADD COLUMN IF NOT EXISTS fee_reminders boolean NOT NULL DEFAULT false;
ALTER TABLE parent_portal_settings ADD COLUMN IF NOT EXISTS reminder_day smallint NOT NULL DEFAULT 25 CHECK (reminder_day BETWEEN 10 AND 28);
ALTER TABLE parent_portal_settings ADD COLUMN IF NOT EXISTS stop_day smallint NOT NULL DEFAULT 5 CHECK (stop_day BETWEEN 1 AND 20);
ALTER TABLE parent_portal_settings ADD COLUMN IF NOT EXISTS turns_away boolean NOT NULL DEFAULT true;

ALTER TABLE parent_notices DROP CONSTRAINT IF EXISTS parent_notices_kind_check;
ALTER TABLE parent_notices ADD CONSTRAINT parent_notices_kind_check
  CHECK (kind IN ('PAYMENT','PAYMENT_CANCELLED','ABSENCE','LATE','RESULTS','MESSAGE','SUMMONS','FEES'));
CREATE INDEX IF NOT EXISTS idx_parent_notices_fees ON parent_notices(school_id, source_key) WHERE kind='FEES';

-- The evening already looked at, once per school and per day.
CREATE TABLE IF NOT EXISTS parent_reminder_runs (
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  day date NOT NULL,
  step varchar(8),                                -- NULL: nothing to say that evening
  told integer NOT NULL DEFAULT 0,
  ran_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (school_id, day)
);
ALTER TABLE parent_reminder_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE parent_reminder_runs FORCE ROW LEVEL SECURITY;
REVOKE ALL ON parent_reminder_runs FROM PUBLIC;

DO $$
DECLARE t text;
BEGIN
  DROP POLICY IF EXISTS worker_access ON parent_reminder_runs;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_tenant') THEN
    REVOKE ALL ON parent_reminder_runs FROM edusync_tenant;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_worker') THEN
    CREATE POLICY worker_access ON parent_reminder_runs TO edusync_worker USING (true) WITH CHECK (true);
    GRANT SELECT, INSERT, UPDATE ON parent_reminder_runs TO edusync_worker;
    -- Read only, and only what says « how much is left »: never who paid, who decided, nor why.
    FOREACH t IN ARRAY ARRAY['finance_charges','finance_decisions','finance_decision_applications','finance_charge_regularizations','finance_advance_targets',
                             'finance_charge_deferrals','finance_charge_responsibilities','finance_family_contacts','finance_payment_rhythms',
                             'staff_student_links','staff_student_finance_preferences','academic_years','attendance_settings','attendance_closures'] LOOP
      EXECUTE format('DROP POLICY IF EXISTS worker_parent_reminders ON %I', t);
      EXECUTE format('CREATE POLICY worker_parent_reminders ON %I FOR SELECT TO edusync_worker USING (true)', t);
    END LOOP;
    GRANT SELECT (fee_reminders,reminder_day,stop_day,turns_away) ON parent_portal_settings TO edusync_worker;
    GRANT SELECT (status) ON students TO edusync_worker;
    GRANT SELECT (school_id) ON enrollments TO edusync_worker;
    GRANT SELECT (id,school_id,enrollment_id,label,period_label,currency,due_date,net_amount,paid_amount,status,created_at) ON finance_charges TO edusync_worker;
    GRANT SELECT (id,status) ON finance_decisions TO edusync_worker;
    GRANT SELECT (charge_id,decision_id,applied_amount) ON finance_decision_applications TO edusync_worker;
    GRANT SELECT (school_id,charge_id,amount) ON finance_charge_regularizations TO edusync_worker;
    GRANT SELECT (school_id,charge_id,amount) ON finance_advance_targets TO edusync_worker;
    GRANT SELECT (school_id,charge_id,until_date,ended_at) ON finance_charge_deferrals TO edusync_worker;
    GRANT SELECT (school_id,charge_id,status,responsibility_type,planned_amount) ON finance_charge_responsibilities TO edusync_worker;
    GRANT SELECT (school_id,academic_year_id,family_id,outcome,promised_on,answered_at,created_at) ON finance_family_contacts TO edusync_worker;
    GRANT SELECT (school_id,enrollment_id,until_month,ended_at) ON finance_payment_rhythms TO edusync_worker;
    GRANT SELECT (id,school_id,student_id,active) ON staff_student_links TO edusync_worker;
    GRANT SELECT (school_id,staff_student_link_id,responsibility_mode,effective_from,effective_until) ON staff_student_finance_preferences TO edusync_worker;
    GRANT SELECT (id,school_id,status,start_date,end_date) ON academic_years TO edusync_worker;
    GRANT SELECT (school_id,saturday) ON attendance_settings TO edusync_worker;
    GRANT SELECT (school_id,academic_year_id,label,starts_on,ends_on,removed_at) ON attendance_closures TO edusync_worker;
    GRANT EXECUTE ON FUNCTION finance_charge_decision_amount(uuid) TO edusync_worker;
    GRANT EXECUTE ON FUNCTION school_finance_active(uuid) TO edusync_worker;
  END IF;
END $$;
