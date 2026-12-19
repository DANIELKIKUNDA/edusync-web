-- Owner decision 2026-12-19: the SECRÉTARIAT completes the contact of a family (phone, e-mail, address, responsible), like the
-- CAISSIER already does. Renaming or merging families stays with families.update, which the SECRÉTARIAT does not receive.
-- The right stays school-adjustable (Accès & rôles). Additive only, idempotent.

INSERT INTO rbac_role_capabilities(role_id, capability_code)
SELECT r.id, c FROM rbac_roles r, unnest(ARRAY['families.responsibles.add']::varchar[]) c
 WHERE r.code = 'SECRETARIAT' AND r.kind = 'SCHOOL_STANDARD' AND r.school_id IS NULL
ON CONFLICT DO NOTHING;
