-- Rollback of 0156 (manual, owner decision only: the reminders and the late notices are LOST; the code must be rolled back too).
DELETE FROM parent_notices WHERE kind IN ('FEES','LATE');
DROP INDEX IF EXISTS idx_parent_notices_fees;
ALTER TABLE parent_notices DROP CONSTRAINT IF EXISTS parent_notices_kind_check;
ALTER TABLE parent_notices ADD CONSTRAINT parent_notices_kind_check CHECK (kind IN ('PAYMENT','PAYMENT_CANCELLED','ABSENCE','RESULTS','MESSAGE','SUMMONS'));
DROP TABLE IF EXISTS parent_reminder_runs;
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['finance_charges','finance_decisions','finance_decision_applications','finance_charge_regularizations','finance_advance_targets',
                           'finance_charge_deferrals','finance_charge_responsibilities','finance_family_contacts','finance_payment_rhythms',
                           'staff_student_links','staff_student_finance_preferences','academic_years','attendance_settings','attendance_closures'] LOOP
    EXECUTE format('DROP POLICY IF EXISTS worker_parent_reminders ON %I', t);
  END LOOP;
END $$;
ALTER TABLE parent_portal_settings DROP COLUMN IF EXISTS fee_reminders, DROP COLUMN IF EXISTS reminder_day, DROP COLUMN IF EXISTS stop_day, DROP COLUMN IF EXISTS turns_away;
DELETE FROM schema_migrations WHERE version='0156_parent_reminders';
