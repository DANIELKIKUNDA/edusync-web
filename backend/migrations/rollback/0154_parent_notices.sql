-- Rollback of 0154 (manual, owner decision only: the notices are LOST; the code must be rolled back too).
DELETE FROM rbac_school_role_policies WHERE capability_code='parents.message.send';
DELETE FROM rbac_role_capabilities WHERE capability_code='parents.message.send';
DELETE FROM capability_catalog WHERE code='parents.message.send';
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['parent_links','parent_portal_settings','parent_sessions','parent_accounts','family_guardians','students','enrollments',
                           'finance_payments','finance_payment_reversals','attendance_rolls','attendance_marks','attendance_excuses','pedagogy_proclamations','saas_entitlements'] LOOP
    EXECUTE format('DROP POLICY IF EXISTS worker_parent_notices ON %I', t);
  END LOOP;
END $$;
DROP INDEX IF EXISTS idx_finance_payments_created;
DROP INDEX IF EXISTS idx_finance_reversals_created;
DROP INDEX IF EXISTS idx_attendance_rolls_created;
DROP TABLE IF EXISTS parent_devices;
DROP TABLE IF EXISTS parent_notice_progress;
DROP TABLE IF EXISTS parent_notices;
DELETE FROM schema_migrations WHERE version='0154_parent_notices';
