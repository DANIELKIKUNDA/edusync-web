-- Owner decision 2026-12-30: buying the pedagogy does not open it to everybody. By default it belongs to the pedagogic
-- roles only (préfet, directeur des études, directeur de discipline, direction de section, enseignant). The Promoteur and
-- the Administrateur système lose it; a school that wants them to see it opens it itself in « Accès & rôles »
-- (school adjustable): the choices already made there (rbac_school_role_policies) are not touched.
-- Reviewed removal migration (tools/ci/rbac_registry.py: removals are migrations of their own).
DELETE FROM rbac_role_capabilities rc USING rbac_roles r
 WHERE rc.role_id = r.id AND r.kind = 'SCHOOL_STANDARD' AND r.school_id IS NULL
   AND r.code IN ('PROMOTEUR', 'ADMIN_SYSTEME_ECOLE') AND rc.capability_code LIKE 'pedagogy.%';

-- A school with only a maternelle or a primaire has neither préfet nor directeur des études: its section director
-- prepares his own classes, his own calendar and the school days (until now only the administrator could).
INSERT INTO rbac_role_capabilities(role_id, capability_code)
SELECT r.id, c.code FROM rbac_roles r JOIN capability_catalog c
    ON c.code IN ('pedagogy.class_links.manage', 'pedagogy.calendar.manage', 'pedagogy.attendance.configure')
 WHERE r.kind = 'SCHOOL_STANDARD' AND r.school_id IS NULL AND r.code = 'DIRECTION_SECTION'
ON CONFLICT DO NOTHING;
