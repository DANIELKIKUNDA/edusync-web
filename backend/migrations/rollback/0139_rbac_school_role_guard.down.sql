CREATE OR REPLACE FUNCTION rbac_platform_role_capability_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE r record; scopes jsonb;
BEGIN
  SELECT level, kind INTO r FROM rbac_roles WHERE id = NEW.role_id;
  SELECT scope_types INTO scopes FROM capability_catalog WHERE code = NEW.capability_code;
  IF r.level = 'PLATFORM' AND NOT (coalesce(scopes, '[]'::jsonb) ? 'PLATFORM') THEN
    RAISE EXCEPTION 'Un rôle plateforme ne peut contenir que des capacités plateforme (%).', NEW.capability_code
      USING ERRCODE = 'check_violation';
  END IF;
  IF r.level = 'SCHOOL' AND (coalesce(scopes, '[]'::jsonb) ? 'PLATFORM') AND NOT (scopes ? 'SCHOOL') THEN
    RAISE EXCEPTION 'Un rôle école ne peut pas contenir de capacité plateforme (%).', NEW.capability_code
      USING ERRCODE = 'check_violation';
  END IF;
  IF r.kind = 'PLATFORM_CUSTOM' AND EXISTS (SELECT 1 FROM platform_reserved_capabilities WHERE capability_code = NEW.capability_code) THEN
    RAISE EXCEPTION 'Capacité réservée : elle ne peut pas être déléguée dans un rôle personnalisé (%).', NEW.capability_code
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;

