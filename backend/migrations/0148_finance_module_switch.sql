-- Modules à la carte (owner, 2026-12-23): the finance becomes a module the platform gives or withdraws, school by school,
-- like the pedagogy. Nothing changes for a school in service:
--   * the finance is OFF only after an explicit withdrawal from the platform console (a REVOKED row without subscription
--     and no ACTIVE row). No row at all, an expired date or a suspended subscription never closes the finance.
--   * no table, column or row is changed: only two functions.
-- Safe to run twice.

-- The tenant role cannot read the commercial tables: this function answers one boolean, never a row.
CREATE OR REPLACE FUNCTION school_finance_active(p_school uuid) RETURNS boolean
  LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
  AS $$ SELECT EXISTS (SELECT 1 FROM saas_entitlements WHERE school_id = p_school AND module_code = 'FINANCE' AND status = 'ACTIVE')
            OR NOT EXISTS (SELECT 1 FROM saas_entitlements WHERE school_id = p_school AND module_code = 'FINANCE'
                              AND status = 'REVOKED' AND subscription_id IS NULL) $$;
REVOKE ALL ON FUNCTION school_finance_active(uuid) FROM PUBLIC;
DO $$
DECLARE r text;
BEGIN
  FOREACH r IN ARRAY ARRAY['edusync_tenant','edusync_platform','edusync_worker'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('GRANT EXECUTE ON FUNCTION school_finance_active(uuid) TO %I', r);
    END IF;
  END LOOP;
END $$;

-- The school sheet of the platform: the fee catalogue is not a missing step for a school without the finance.
CREATE OR REPLACE FUNCTION platform_school_setup(p_school uuid)
  RETURNS TABLE(has_year boolean, has_classes boolean, has_fees boolean)
  LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
  AS $$ SELECT EXISTS (SELECT 1 FROM academic_years WHERE school_id = p_school),
               EXISTS (SELECT 1 FROM school_classes WHERE school_id = p_school AND enabled),
               EXISTS (SELECT 1 FROM fee_types WHERE school_id = p_school AND enabled) OR NOT school_finance_active(p_school) $$;
