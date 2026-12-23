-- Rollback of 0148 (manual, owner decision only): every school has the finance again. No data is touched.
CREATE OR REPLACE FUNCTION platform_school_setup(p_school uuid)
  RETURNS TABLE(has_year boolean, has_classes boolean, has_fees boolean)
  LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
  AS $$ SELECT EXISTS (SELECT 1 FROM academic_years WHERE school_id = p_school),
               EXISTS (SELECT 1 FROM school_classes WHERE school_id = p_school AND enabled),
               EXISTS (SELECT 1 FROM fee_types WHERE school_id = p_school AND enabled) $$;
DROP FUNCTION IF EXISTS school_finance_active(uuid);
DELETE FROM schema_migrations WHERE version='0148_finance_module_switch';
