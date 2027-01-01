-- Owner decision 2026-12-31: the manager (gestionnaire), who is at the school when a cashier changes phone, sees what the
-- devices keep and authorizes or revokes them, like the school's system administrator. Additive only; a school that
-- adjusted its roles in « Accès & rôles » (rbac_school_role_policies) keeps its choices.
INSERT INTO rbac_role_capabilities(role_id, capability_code)
SELECT r.id, c.code FROM rbac_roles r JOIN capability_catalog c
    ON c.code IN ('sync.status.read', 'sync.conflicts.read', 'sync.device.register', 'sync.device.revoke')
 WHERE r.kind = 'SCHOOL_STANDARD' AND r.school_id IS NULL AND r.code = 'GESTIONNAIRE'
ON CONFLICT DO NOTHING;
